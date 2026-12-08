#!/usr/bin/python3 -EsB
"""Ubuntu V4 package policy and user-local artifacts; Python standard library only."""
import argparse
import ast
import configparser
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

BUNDLE = Path(__file__).resolve().parent


def helper(name):
    spec = importlib.util.spec_from_file_location('science_' + name, BUNDLE / ('science_' + name + '.py'))
    value = importlib.util.module_from_spec(spec); spec.loader.exec_module(value)
    return value


# File-loaded managers do not inherit this directory in sys.path. Resolve
# project dependencies explicitly; never depend on the caller's working directory.
science_integrity = helper('integrity')
try:
    science_integrity.verify(BUNDLE)
except (ValueError, OSError) as exc:
    raise SystemExit('ERROR: ' + str(exc)) from None
science_config = helper('config')
_record_spec = importlib.util.spec_from_file_location('science_records', science_config.shared(BUNDLE) / 'science_records.py')
record_check = importlib.util.module_from_spec(_record_spec)
_record_spec.loader.exec_module(record_check)
MARKER = 'managed_by=scientific-python-ubuntu'
PATH_BEGIN = b'# >>> scientific-python command PATH >>>'
PATH_END = b'# <<< scientific-python command PATH <<<'


_safety_spec = importlib.util.spec_from_file_location('science_safety', BUNDLE / 'science_safety.py')
safety = importlib.util.module_from_spec(_safety_spec)
_safety_spec.loader.exec_module(safety)
InstallError = safety.SafetyError

processes = helper('processes')
desktop_tools = helper('desktop')
lifecycle = helper('lifecycle')
cuda_solver = helper('cuda_solver')
_bridge_spec = importlib.util.spec_from_file_location(
    'science_conda_bridge', science_config.shared(BUNDLE) / 'science_conda_bridge.py')
conda_bridge = importlib.util.module_from_spec(_bridge_spec)
_bridge_spec.loader.exec_module(conda_bridge)
_validation_spec = importlib.util.spec_from_file_location(
    'science_validation', science_config.shared(BUNDLE) / 'science_validation.py')
validation = importlib.util.module_from_spec(_validation_spec)
_validation_spec.loader.exec_module(validation)
conda_torch_names = frozenset({'pytorch', 'pytorch-cpu', 'pytorch-gpu'})


class OperationBlocked(InstallError):
    pass


class ActiveInstallerLock(OperationBlocked, safety.PreflightBlocked):
    pass


class OperationDeclined(InstallError):
    pass


_HELD_LOCKS = {}


class UsageBlocked(InstallError):
    def __init__(self, report, operation='modified'):
        self.report = report
        super().__init__(processes.guidance(report, operation))


def raise_busy(prefix, operation='modified'):
    report = processes.inspect(prefix)
    if report['status'] != 'BLOCKED':
        report['status'] = 'BLOCKED'
        report['uncertainties'].append('A usage guard reported a concurrent science process; recheck before continuing.')
    raise UsageBlocked(report, operation)


def release(directory=BUNDLE):
    try: return science_config.effective(directory)
    except science_config.ConfigError as exc: raise InstallError(str(exc)) from exc


def version(text):
    if not re.fullmatch(r'\d+(?:\.\d+){0,3}', str(text)):
        raise InstallError('Unreviewed non-stable package version.')
    return tuple(int(p) for p in str(text).split('.')) + (0,) * (4 - len(str(text).split('.')))


def specs(config):
    science_config.require_workflow(config)
    return list(config['ScientificPackages'])


def spec_name(value):
    return science_config.spec_name(value)


def records(prefix, *, names=()):
    """Read package identities and history without scanning the payload or rewriting records."""
    meta = Path(prefix) / 'conda-meta'
    safety.plain_path(meta)
    history = meta / 'history'
    safety.plain_path(history)
    if not history.is_file() or not meta.is_dir():
        raise InstallError('Missing Conda package database or history.')
    result = {}
    requested = tuple(name + '-' for name in names)
    for file in meta.glob('*.json'):
        if requested and not file.name.startswith(requested):
            continue
        record = record_check.read_object(file)
        fields = [record.get(key) for key in ('name', 'version', 'build')]
        if (not all(isinstance(value, str) and record_check.TOKEN.fullmatch(value) for value in fields)
                or record.get('subdir') not in ('linux-64', 'noarch')
                or file.name != '-'.join(fields) + '.json' or fields[0] in result):
            raise InstallError('Invalid or duplicate installed package record: ' + file.name)
        if not names or fields[0] in names:
            result[fields[0]] = record
    return result


def disabled_spyder_menu(prefix, spyder):
    name = 'Menu/spyder-menu.json'
    if os.path.lexists(prefix / name):
        return False
    paths = spyder.get('paths_data')
    if not isinstance(paths, dict) or not isinstance(paths.get('paths'), list):
        return False
    try:
        entry = next(item for item in paths['paths'] if isinstance(item, dict) and item.get('_path') == name)
        return record_check.inspect_entry(prefix, entry, {}, False, 'spyder-base') is None
    except (OSError, ValueError, KeyError, StopIteration):
        return False


def history_specs(prefix):
    history = Path(prefix) / 'conda-meta' / 'history'
    if not history.is_file():
        return None
    requested = set()
    seen = False
    try:
        for line in history.read_text(encoding='utf-8').splitlines():
            if line.startswith(('# update specs:', '# install specs:', '# remove specs:', '# scientific-python requested specs:')):
                values = ast.literal_eval(line.split(':', 1)[1].strip())
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    return None
                names = {spec_name(v) for v in values}
                if line.startswith('# scientific-python requested specs:'):
                    requested = names
                elif line.startswith('# remove specs:'):
                    requested -= names
                else:
                    requested |= names
                seen = True
    except (OSError, ValueError, SyntaxError, InstallError):
        return None
    return requested if seen else None


def require_installed_requests(installed, config):
    """Report missing direct requests from actual installed records."""
    missing = {spec_name(spec) for spec in specs(config)} - installed.keys()
    if missing:
        raise InstallError('Requested packages missing: ' + ', '.join(sorted(missing)))


def atomic_bytes(path, content, mode=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.science-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if mode is not None:
            os.chmod(temporary, mode)
        elif path.exists():
            os.chmod(temporary, path.stat().st_mode & 0o777)
        os.replace(temporary, path)
        with safety.directory_fd(path.parent) as parent:
            os.fsync(parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_json(path, value):
    atomic_bytes(path, (json.dumps(value, indent=2, ensure_ascii=True) + '\n').encode(), 0o600)


STATE_NAME = '.scientific-python-installer-state'
LOCK_NAME = '.science-installer.lock'
RECEIPT_NAME = '.science-env-owner.json'
STATE_PURPOSE = 'Scientific Python installer state'
LOCK_PURPOSE = 'Scientific Python installer lock'
RECEIPT_PURPOSE = 'Science environment ownership receipt'
RECOVERY_ACTION = 'Use menu R to review recognition or recovery for this root. Keep the existing files.'
MANAGED_PATHS = {
    'bin': 'Micromamba executables', 'pkgs': 'Micromamba package cache',
    'envs': 'Micromamba environments directory', 'tmp': 'Micromamba temporary directory',
    'share': 'Micromamba support directory', 'envs/science': 'Science environment',
    'envs/science/conda-meta': 'Science package database', STATE_NAME: STATE_PURPOSE,
    LOCK_NAME: LOCK_PURPOSE, RECEIPT_NAME: RECEIPT_PURPOSE,
    '.science-root-owner.json': 'Micromamba executable ownership receipt',
    '.science-launchers.json': 'Science launcher receipt',
    '.science-launch': 'Private launcher data', '.science-startup': 'Spyder startup data',
    '.science-shells': 'Science shell usage records', 'science-runtime.json': 'Runtime report',
    'science-diagnostics.json': 'Diagnostics report', 'science-removal.json': 'Removal report',
    'science-spyder-startup.json': 'Spyder startup report',
    'science-fontconfig-repair.json': 'Fontconfig repair report',
    'science-launch-context.json': 'Spyder launch diagnostics',
}
DIRECTORY_PATHS = {'bin', 'pkgs', 'envs', 'tmp', 'share', 'envs/science',
                   'envs/science/conda-meta', '.science-launch', '.science-startup', '.science-shells'}


def metadata_error(path, purpose, code, problem, *, info=None):
    return safety.PreflightBlocked(safety.preflight_issue(
        path, purpose, code, problem, RECOVERY_ACTION, info=info))


def read_state(root):
    path = Path(root) / STATE_NAME
    if not os.path.lexists(path):
        return {}
    try:
        # Legacy writers also used this key=value format. Allow extension
        # fields and ignore comments or blank lines as earlier readers did.
        pairs = [line.split('=', 1) for line in ownership_file(path, package_metadata=True, purpose=STATE_PURPOSE).decode().splitlines()
                 if '=' in line]
    except UnicodeError as error:
        raise metadata_error(path, STATE_PURPOSE, 'invalid_state', 'Installer state is not valid UTF-8.') from error
    state = dict(pairs)
    if len(state) != len(pairs):
        raise metadata_error(path, STATE_PURPOSE, 'invalid_state', 'Installer state has duplicate keys.')
    return state


def root_issues(root, home=None, allow_new=False, existing=False, *, writable=True):
    home = Path(home) if home is not None else Path.home()
    purpose = 'Selected Micromamba root'
    safe_root = 'Select a dedicated Micromamba directory or use Existing mode to select your previous root.'
    if root in (Path('/'), home, Path('/home'), Path('/usr'), Path('/tmp'), Path('/var'), Path('/opt')):
        return [safety.preflight_issue(root, purpose, 'shared_root', 'This path is a system or shared directory.', safe_root)]
    if not root.is_absolute() or '=' in str(root) or 'envs' in root.parts:
        return [safety.preflight_issue(root, purpose, 'invalid_root', 'Use an absolute root outside any envs directory, without =.', safe_root)]
    try:
        info = safety.checked_stat(root, purpose, missing=allow_new, kind='directory')
    except safety.PreflightBlocked as error:
        return error.issues
    issues = []
    if info is not None:
        for relative, role in MANAGED_PATHS.items():
            try:
                # The kernel lock separately verifies its regular file, ownership
                # and identity. Root inspection only rejects redirected paths.
                kind = 'directory' if relative in DIRECTORY_PATHS else 'file' if relative in (STATE_NAME, RECEIPT_NAME) else None
                safety.checked_stat(root / relative, role, missing=True, kind=kind)
            except safety.PreflightBlocked as error:
                issues.extend(error.issues)
        state_path = root / STATE_NAME
        if not any(item['path'] == str(state_path) for item in issues):
            try:
                state = read_state(root)
                if os.path.lexists(state_path) and state.get('managed_by') != safety.PRODUCT:
                    raise metadata_error(state_path, STATE_PURPOSE, 'foreign_state',
                                         'A foreign installer state file will not be overwritten.')
                if not existing and (state.get('mode') == 'existing' or state.get('root_owned') == 'false'):
                    raise metadata_error(state_path, STATE_PURPOSE, 'existing_layout',
                                         'This root belongs to an Existing installation; use Existing mode.')
                if not existing and not state:
                    issues.append(safety.preflight_issue(root, purpose, 'unmanaged_root',
                                                        'Existing unmanaged root: select Existing mode.', safe_root))
            except safety.PreflightBlocked as error:
                issues.extend(error.issues)
    parent = root if info is not None else next(part for part in root.parents if part.exists())
    if writable and not os.access(parent, os.W_OK | os.X_OK):
        issues.append(safety.preflight_issue(parent, purpose, 'root_not_writable',
                      'Selected root or its parent is not writable/searchable.', safe_root, info=parent.lstat(),
                      permissions='Write and search access for the current user'))
    return issues


def guard_root(root, home=None, allow_new=False, existing=False, *, writable=True):
    root = Path(root)
    if issues := root_issues(root, home, allow_new, existing, writable=writable):
        raise safety.PreflightBlocked(*issues)
    return root


def ownership_file(path, *, package_metadata=False, purpose='Installer ownership evidence'):
    """Read user-owned evidence and ensure the file identity remains stable."""
    info = safety.checked_stat(path, purpose, kind='file')
    writable_mask = 0o002 if package_metadata else 0o022
    problem = None
    if info.st_uid != os.getuid():
        problem = 'Ownership evidence belongs to another user.'
    elif info.st_nlink != 1:
        problem = 'Ownership evidence has more than one hard link.'
    elif info.st_mode & writable_mask:
        problem = 'Unsafe permissions for ownership evidence: other accounts can write to it.'
    if problem:
        raise safety.PreflightBlocked(safety.preflight_issue(
            path, purpose, 'unsafe_ownership_evidence', problem, RECOVERY_ACTION, info=info,
            owner=f'Current user (UID {os.getuid()})',
            permissions='No write access for other users' if package_metadata else 'No group or other write access'))
    try:
        content, identity, mode = safety.read_regular(path)
    except OSError as error:
        raise metadata_error(path, purpose, 'unreadable_evidence', f'Cannot read ownership evidence: {error.strerror}.', info=info) from error
    if identity != (info.st_dev, info.st_ino) or mode != stat.S_IMODE(info.st_mode):
        raise metadata_error(path, purpose, 'changed_evidence', 'Ownership evidence changed while being read.', info=info)
    return content


def ownership_json(path, *, purpose='Installer ownership evidence'):
    content = ownership_file(path, purpose=purpose)
    try:
        value = json.loads(content, object_pairs_hook=record_check.unique_keys)
    except (ValueError, RecursionError) as error:
        raise metadata_error(path, purpose, 'invalid_ownership_evidence', 'Invalid or ambiguous ownership JSON.') from error
    if not isinstance(value, dict):
        raise metadata_error(path, purpose, 'invalid_ownership_evidence', 'Expected an ownership object.')
    return value


def verify_legacy_science(root, prefix, receipt):
    state_path = root / '.scientific-python-installer-state'
    if not os.path.lexists(state_path):
        raise InstallError('Legacy environment ownership requires the completed installer state.')
    pairs = [line.split('=', 1) for line in ownership_file(state_path).decode().splitlines() if '=' in line]
    state = dict(pairs)
    expected = {'managed_by': safety.PRODUCT, 'root': str(root), 'science': str(prefix),
                'status': 'complete', 'micromamba_exe': receipt['micromamba_exe']}
    if len(state) != len(pairs) or any(state.get(key) != value for key, value in expected.items()):
        raise InstallError('Legacy installer state disagrees with the environment ownership receipt.')
    if not re.fullmatch(r'[0-9a-f]{64}', state.get('release_fingerprint', '')):
        raise InstallError('Legacy installer state lacks its release fingerprint.')
    safety.plain_path(prefix / 'conda-meta')
    if not ownership_file(prefix / 'conda-meta/history', package_metadata=True).strip():
        raise InstallError('Legacy environment lacks a populated Conda history.')
    installed = {}
    for file in (prefix / 'conda-meta').glob('*.json'):
        record = json.loads(ownership_file(file, package_metadata=True))
        name = record.get('name') if isinstance(record, dict) else None
        if not isinstance(name, str) or not name or name in installed:
            raise InstallError('Legacy environment contains ambiguous Conda package records.')
        installed[name] = record
    if not installed or state.get('package_fingerprint') != package_fingerprint(installed):
        raise InstallError('Legacy installed packages disagree with the completed installer state.')


LEGACY_V3_LAUNCHER = 'f39fd7cfbfaedde52a725eb883983ac99e091c94d77da89e8a9e63ea40884ba7'
LEGACY_V3_BINARY_HASHES = frozenset({
    '9689782d863c05a1bf5d2d371ba527104e7a4eb4310c1637d8653b751aed9c82',
    '77b7790ec97f64581118f103585b175df4306f95829b0fa6bfe4a19cc88a1182',
})
LEGACY_V3_SPECS = tuple('''python=3.14 apache-arrow-proc=*=cpu numpy scipy pandas matplotlib seaborn
    sympy statsmodels scikit-learn scikit-image opencv pillow imageio xarray h5py netcdf4 pyarrow
    openpyxl xlsxwriter jupyterlab ipykernel ipython spyder=6.1.7 numba tqdm pint uncertainties pyserial pip'''.split())


def check_legacy_directory(directory):
    safety.plain_path(directory)
    st = directory.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o022:
        raise InstallError('Legacy directory ownership or permissions are ambiguous: ' + str(directory))


def migration_evidence(root, home):
    """Read evidence only. Missing or inconsistent evidence never implies ownership."""
    root, home = Path(root), Path(home)
    prefix = root / 'envs/science'
    for directory in (root, root / 'envs', prefix, prefix / 'conda-meta'):
        check_legacy_directory(directory)
    state_bytes = ownership_file(root / '.scientific-python-installer-state')
    pairs = [line.split('=', 1) for line in state_bytes.decode().splitlines()]
    if any(len(pair) != 2 for pair in pairs) or len({pair[0] for pair in pairs}) != len(pairs):
        raise InstallError('Legacy installer state contains invalid or repeated keys.')
    state = dict(pairs)
    marker = prefix / '.science-owner.json'
    marker_exists = os.path.lexists(marker)
    if marker_exists and ownership_json(marker) != {'managed_by': safety.PRODUCT, 'root': str(root)}:
        raise InstallError('The Science prefix has a conflicting ownership marker.')
    history = ownership_file(prefix / 'conda-meta/history', package_metadata=True)
    if not history.strip():
        raise InstallError('Legacy environment lacks a populated Conda history.')
    if state.get('status') == 'complete':
        # A current-style state requires both the recorded package fingerprint
        # and the independent prefix marker. The root receipt is out of scope.
        executable = state.get('micromamba_exe', '')
        if not marker_exists or not Path(executable).is_absolute():
            raise InstallError('Completed installer state also requires its matching prefix marker and executable path.')
        verify_legacy_science(root, prefix, {'micromamba_exe': executable})
        provenance = 'completed-installer-state'
        recorded = state['package_fingerprint']
    else:
        expected = dict(managed_by=safety.PRODUCT, installer_version='ubuntu-lts-v3', micromamba_version='2.8.1',
                        python_spec='3.14', spyder_spec='6.1.7', layout='home', root=str(root), science=str(prefix))
        if state != expected or root != home / 'micromamba':
            raise InstallError('Legacy installer state is not a supported completed format for this root.')
        launcher = ownership_file(root / 'bin/science-spyder')
        if hashlib.sha256(launcher).hexdigest() != LEGACY_V3_LAUNCHER:
            raise InstallError('The V3 home launcher differs from the archived installer launcher.')
        tail = ['-y', '-n', 'science', '--override-channels', '-c', 'conda-forge', *LEGACY_V3_SPECS]
        commands = [shlex.split(line[7:]) for line in history.decode().splitlines() if line.startswith('# cmd: ')]
        if not any(args in ([str(root / 'bin/micromamba'), verb, *tail] for verb in ('create', 'install')) for args in commands):
            raise InstallError('Conda history does not record the archived V3 create/install command and package requests.')
        installed = {}
        for path in (prefix / 'conda-meta').glob('*.json'):
            item = json.loads(ownership_file(path, package_metadata=True))
            if not isinstance(item, dict):
                raise InstallError('Invalid installed package record: ' + path.name)
            name, version_, build = (item.get(key) for key in ('name', 'version', 'build'))
            if (not all(isinstance(value, str) and value for value in (name, version_, build)) or name in installed
                    or path.name != '{}-{}-{}.json'.format(name, version_, build)):
                raise InstallError('Ambiguous installed package identity: ' + path.name)
            installed[name] = item
        for spec in LEGACY_V3_SPECS:
            name = spec.split('=', 1)[0]
            item = installed.get(name, {})
            if not re.fullmatch(r'https://conda\.anaconda\.org/conda-forge/(?:linux-64|noarch)/[^/?#]+', item.get('url') or ''):
                raise InstallError('V3 package is missing or its conda-forge provenance cannot be verified: ' + name)
        if not (installed['python']['version'].startswith('3.14.') and installed['spyder']['version'] == '6.1.7'
                and installed['apache-arrow-proc']['build'] == 'cpu'):
            raise InstallError('Installed Python, Spyder or Arrow build differs from the archived V3 configuration.')
        provenance = 'ubuntu-lts-v3'
        recorded = package_fingerprint(installed)
    identity = prefix.lstat()
    return {'format': provenance, 'prefix_identity': [identity.st_dev, identity.st_ino],
            'state_sha256': hashlib.sha256(state_bytes).hexdigest(), 'history_sha256': hashlib.sha256(history).hexdigest(),
            'package_fingerprint': recorded}


def adoption_evidence(root, home, mm):
    """Check a selected legacy prefix without inferring package requests or root ownership."""
    root = guard_root(root, home, existing=True)
    mm = Path(mm)
    prefix = root / 'envs/science'
    for directory in (root, root / 'envs', prefix, prefix / 'conda-meta'):
        check_legacy_directory(directory)
    binary = hashlib.sha256(ownership_file(mm)).hexdigest()
    if binary not in {release()['MicromambaExeSha256'], *LEGACY_V3_BINARY_HASHES} or not os.access(mm, os.X_OK):
        raise InstallError('Select a recognized Micromamba executable for this root.')
    state_path = root / '.scientific-python-installer-state'
    state_bytes = ownership_file(state_path) if state_path.exists() else b''
    pairs = [line.split('=', 1) for line in state_bytes.decode().splitlines()]
    if any(len(pair) != 2 for pair in pairs) or len({pair[0] for pair in pairs}) != len(pairs):
        raise InstallError('The saved installer state is ambiguous.')
    state = dict(pairs)
    for key, expected in {'root': str(root), 'science': str(prefix)}.items():
        if state.get(key) and state[key] != expected:
            raise InstallError('The saved installer state identifies a different ' + key + '.')
    recorded_binary = state.get('micromamba_exe')
    if recorded_binary and Path(recorded_binary) not in (mm, root / 'bin/micromamba', home / '.local/bin/micromamba'):
        raise InstallError('The saved installer state identifies a different Micromamba executable.')
    marker = prefix / '.science-owner.json'
    if os.path.lexists(marker) and ownership_json(marker) != {'managed_by': safety.PRODUCT, 'root': str(root)}:
        raise InstallError('The Science prefix has a conflicting ownership marker.')
    history = prefix / 'conda-meta/history'
    if history.stat().st_size > 16 * 1024 * 1024 or not ownership_file(history, package_metadata=True).strip():
        raise InstallError('A populated, readable Conda history is required for adoption.')
    metadata = []
    names = set()
    for path in sorted(history.parent.glob('*.json')):
        if len(metadata) >= 5000 or path.stat().st_size > 20 * 1024 * 1024:
            raise InstallError('Conda package metadata exceeds the review limit.')
        raw = ownership_file(path, package_metadata=True)
        record = json.loads(raw)
        identity = [record.get(key) for key in ('name', 'version', 'build')] if isinstance(record, dict) else []
        if (len(identity) != 3 or not all(isinstance(item, str) and item for item in identity)
                or path.name != '-'.join(identity) + '.json' or identity[0] in names):
            raise InstallError('Ambiguous Conda package record: ' + path.name)
        names.add(identity[0])
        metadata.append((path.name, hashlib.sha256(raw).hexdigest()))
    python = prefix / 'bin/python'
    if (not {'python', 'spyder'} <= names or not python.resolve().is_relative_to(prefix)
            or not python.is_file() or not os.access(python, os.X_OK)):
        raise InstallError('The selected prefix lacks verifiable Python and Spyder installation evidence.')
    info = prefix.stat()
    return {'format': 'approved-existing-science', 'prefix_identity': [info.st_dev, info.st_ino],
            'executable_sha256': binary, 'state_sha256': hashlib.sha256(state_bytes).hexdigest(),
            'history_sha256': hashlib.sha256(ownership_file(history, package_metadata=True)).hexdigest(),
            'package_fingerprint': fingerprint(metadata)}


def checked_migration_evidence(root, home, mm, format_name):
    if format_name == 'approved-existing-science':
        return adoption_evidence(root, home, mm)
    return migration_evidence(root, home)


def write_migration_receipt(root, home, mm, approved_evidence):
    """Publish a complete, environment-only receipt without replacing anything."""
    root, mm = Path(root), Path(mm)
    prefix = root / 'envs/science'
    with locked(root, reuse=True):
        if using_science(prefix):
            raise_busy(prefix, 'migrated')
        if checked_migration_evidence(root, home, mm, approved_evidence['format']) != approved_evidence:
            raise InstallError('Legacy evidence changed after review; retry the migration.')
        receipt = {'managed_by': safety.PRODUCT, 'scope': 'science-environment', 'root': str(root),
                   'prefix': str(prefix), 'micromamba_exe': str(mm), 'phase': 'migration', **approved_evidence}
        with safety.directory_fd(root) as anchor, tempfile.NamedTemporaryFile(dir=root) as temp:
            temp.write((json.dumps(receipt, indent=2) + '\n').encode()); temp.flush(); os.fsync(temp.fileno())
            info = os.fstat(anchor)
            if (info.st_dev, info.st_ino) != (root.stat().st_dev, root.stat().st_ino):
                raise InstallError('Legacy root changed after review.')
            os.link(Path(temp.name).name, '.science-env-owner.json', src_dir_fd=anchor, dst_dir_fd=anchor, follow_symlinks=False)


class OwnershipReceiptError(safety.PreflightBlocked):
    def __init__(self, path, code, message):
        super().__init__(safety.preflight_issue(path, RECEIPT_PURPOSE, code, message, RECOVERY_ACTION))


def receipt_executable(path):
    return isinstance(path, str) and Path(path).is_absolute() and '..' not in Path(path).parts


def owned_science(root):
    root = Path(root)
    prefix = root / 'envs/science'
    receipt_path = root / RECEIPT_NAME
    owner_path = prefix / '.science-owner.json'
    safety.checked_stat(prefix, 'Science environment', missing=True, kind='directory')
    if not os.path.lexists(receipt_path):
        return False
    receipt = ownership_json(receipt_path, purpose=RECEIPT_PURPOSE)
    expected = {'managed_by': safety.PRODUCT, 'scope': 'science-environment',
                'root': str(root), 'prefix': str(prefix)}
    if any(receipt.get(key) != value for key, value in expected.items()):
        raise OwnershipReceiptError(receipt_path, 'receipt_scope', 'Environment ownership receipt has a different root, prefix or scope.')
    phase = receipt.get('phase')
    executable = receipt.get('micromamba_exe')
    if phase not in ('download', 'transaction', 'installed', 'migration', 'creating', 'updating'):
        raise OwnershipReceiptError(receipt_path, 'invalid_phase', 'Environment ownership receipt has an invalid phase.')
    if not receipt_executable(executable):
        raise OwnershipReceiptError(receipt_path, 'invalid_executable', 'Environment ownership receipt has an invalid executable path.')
    if not prefix.exists():
        return phase != 'migration'  # Migration never authorizes a different/absent prefix.
    info = prefix.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o002:
        raise safety.PreflightBlocked(safety.preflight_issue(
            prefix, 'Science environment', 'unsafe_prefix', 'Science directory ownership or permissions are ambiguous.',
            RECOVERY_ACTION, info=info, owner=f'Current user (UID {os.getuid()})',
            permissions='A directory without write access for other users'))
    identity = receipt.get('prefix_identity')
    if not (phase == 'download' and identity is None) and identity != [info.st_dev, info.st_ino]:
        raise metadata_error(prefix, 'Science environment', 'prefix_changed', 'Science directory identity differs from the ownership receipt.')
    if phase == 'migration':
        home = root.parent if receipt.get('format') == 'ubuntu-lts-v3' else Path.home()
        evidence = checked_migration_evidence(root, home, executable, receipt.get('format'))
        if any(receipt.get(key) != value for key, value in evidence.items()):
            raise InstallError('Legacy evidence changed since migration. The environment is preserved.')
        return True
    has_marker = os.path.lexists(owner_path)
    if has_marker and ownership_json(owner_path, purpose='Science environment ownership marker') != {'managed_by': safety.PRODUCT, 'root': str(root)}:
        raise metadata_error(owner_path, 'Science environment ownership marker', 'marker_mismatch',
                             'Science directory marker disagrees with the environment ownership receipt.')
    if phase == 'download':
        # The downloader reservation authorizes only an empty environment skeleton.
        allowed = {'conda-meta', 'conda-meta/history', '.science-owner.json'}
        paths = set()
        for item in prefix.rglob('*'):
            safety.plain_path(item)
            paths.add(str(item.relative_to(prefix)))
        history = prefix / 'conda-meta/history'
        return paths <= allowed and (not history.exists() or ownership_file(history, package_metadata=True) == b'')
    if has_marker or receipt.get('native_schema') == 1:
        return True
    if phase != 'installed':
        raise metadata_error(owner_path, 'Science environment ownership marker', 'missing_ownership_marker',
                             'Interrupted Science transaction lacks its directory ownership marker.')
    verify_legacy_science(root, prefix, receipt)
    return True


def guard_science(root):
    prefix = Path(root) / 'envs/science'
    if prefix.exists() and not owned_science(root):
        raise OwnershipReceiptError(Path(root) / RECEIPT_NAME, 'ownership_unverified',
                                    'Science ownership is unverified. A matching .science-env-owner.json receipt is required.')


def lock_key(root):
    return os.getpid(), threading.get_ident(), str(Path(root).absolute())


def lock_issue(path, code, problem, *, info=None, action=RECOVERY_ACTION, reason=None, modified=False):
    return safety.preflight_issue(
        path, LOCK_PURPOSE, code, problem, action, info=info, owner=f'Current user (UID {os.getuid()})',
        permissions='0600 (regular, empty, single-link file)', repair_reason=reason, modified=modified)


def lock_directory_snapshot(root):
    purpose = 'Directory protecting the Scientific Python installer lock'
    safety.checked_stat(root, purpose, kind='directory')
    private_parent = False
    chain = []
    uid = os.getuid()
    for part in (*reversed(root.parents), root):
        info = part.lstat()
        mode = stat.S_IMODE(info.st_mode)
        # A sticky /tmp protects entries owned by the directory owner or
        # the selected user. A user-only ancestor also shields a 0775 root
        # in the user's own group, as in the supported XDG layout.
        protected = (part != root and mode & stat.S_ISVTX
                     or private_parent and not mode & 0o002 and info.st_gid == os.getgid())
        if (not stat.S_ISDIR(info.st_mode) or (part == root and info.st_uid != uid)
                or (mode & 0o022 and not protected)):
            raise safety.PreflightBlocked(safety.preflight_issue(
                part, purpose, 'unsafe_lock_directory',
                'The directory permits untrusted replacement of the installer lock or its path.',
                'Select the original user-controlled root or ask the directory owner to review access.',
                info=info, owner=f'Current user (UID {uid}) for the root; trusted owner for its ancestors',
                permissions='No untrusted write access to path entries',
                repair_reason='The installer does not change directory ownership or permissions.'))
        chain.append((info.st_dev, info.st_ino, info.st_uid, info.st_gid, mode))
        private_parent |= info.st_uid == uid and not (mode & 0o011)
    return chain


def check_lock_file(path, info):
    mode = stat.S_IMODE(info.st_mode)
    problem = None
    if not stat.S_ISREG(info.st_mode):
        problem = 'The lock is not a regular file. Links and special files are refused.'
    elif info.st_uid != os.getuid():
        problem = 'The lock is owned by another user.'
    elif info.st_nlink != 1:
        problem = 'The lock has more than one hard link.'
    elif info.st_size:
        problem = 'The lock contains data; the historical Ubuntu lock is empty.'
    elif mode & 0o7022 and (mode != 0o664 or info.st_gid != os.getgid()):
        problem = 'The lock has write or special permissions outside the recognized legacy pattern.'
    if problem:
        raise safety.PreflightBlocked(lock_issue(path, 'unsafe_lock', problem, info=info,
            reason='Only a recognized legacy lock from this installer can be normalized.'))
    return mode == 0o664


def legacy_lock_provenance(root):
    # Reuse the same ownership proof as Update and the archived Ubuntu
    # migration. A matching filename alone never establishes provenance.
    if owned_science(root):
        return True
    if os.path.lexists(root / RECEIPT_NAME):
        return False
    try:
        migration_evidence(root, Path.home())
    except (OSError, ValueError, InstallError):
        return False
    return True


@contextlib.contextmanager
def locked(root, reuse=False):
    import fcntl
    root = Path(root)
    key = lock_key(root)
    if reuse and key in _HELD_LOCKS:
        yield False
        return
    path = root / LOCK_NAME
    chain = lock_directory_snapshot(root)
    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK

    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_uid, info.st_gid,
                info.st_mode, info.st_nlink, info.st_size)

    def verify_entry(directory, expected, *, modified=False):
        try:
            actual = os.stat(LOCK_NAME, dir_fd=directory, follow_symlinks=False)
            unchanged = (stamp(actual) == expected == stamp(os.fstat(fd))
                         and lock_directory_snapshot(root) == chain)
        except (OSError, InstallError):
            unchanged = False
        if not unchanged:
            raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_changed',
                'The lock or its directory changed identity or metadata during inspection.',
                reason='The opened descriptor no longer agrees with the current path.',
                action='Wait for other installer activity to finish. Review the selected root through Diagnostics.',
                modified=modified))

    with safety.directory_fd(root) as directory:
        opened = os.fstat(directory)
        if (opened.st_dev, opened.st_ino) != chain[-1][:2]:
            raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_changed', 'The lock directory was replaced.'))
        info = None
        created = False
        try:
            try:
                fd = os.open(LOCK_NAME, flags | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=directory)
                created = True
            except FileExistsError:
                info = os.stat(LOCK_NAME, dir_fd=directory, follow_symlinks=False)
                check_lock_file(path, info)
                fd = os.open(LOCK_NAME, flags, dir_fd=directory)
        except OSError as error:
            raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_open_failed',
                f'Cannot open the lock: {error.strerror}.', info=info)) from error
        try:
            if info is None:
                info = os.fstat(fd)
            expected = stamp(info)
            verify_entry(directory, expected)
            legacy = check_lock_file(path, info)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ActiveInstallerLock(lock_issue(path, 'installer_lock_active',
                    'Another installer operation holds the lock.', info=info,
                    reason='The live kernel lock could not be acquired.',
                    action='Wait for the other installer to finish and retry. Leave its lock file in place.')) from error
            except OSError as error:
                raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_failed',
                    f'Cannot acquire the kernel lock: {error.strerror}.', info=info)) from error
            if legacy or (created and stat.S_IMODE(info.st_mode) != 0o600):
                if legacy and not legacy_lock_provenance(root):
                    raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_unverified',
                        'The 0664 file could not be linked to a verified Scientific Python installation.', info=info,
                        reason='The installer cannot establish the provenance of this legacy lock.'))
                verify_entry(directory, expected)
                try:
                    os.fchmod(fd, 0o600)
                except OSError as error:
                    raise safety.PreflightBlocked(lock_issue(path, 'installer_lock_migration_failed',
                        f'Could not set lock permissions to 0600: {error.strerror}.', info=info,
                        action='Verify write access to the selected root and retry the installer. If the error persists, use Diagnostics.',
                        modified=created)) from error
                expected = (*expected[:4], stat.S_IFREG | 0o600, *expected[5:])
                verify_entry(directory, expected, modified=True)
                if legacy:
                    print('Legacy installer lock: normalized 0664 to 0600 under the exclusive lock.', flush=True)
            else:
                verify_entry(directory, expected)
            _HELD_LOCKS[key] = fd
            try:
                yield legacy
            finally:
                _HELD_LOCKS.pop(key)
        finally:
            os.close(fd)


def guard_update(root, home=None, allow_new=False, existing=False):
    root = Path(root)
    issues = root_issues(root, home, allow_new, existing)
    # Check only independent resources. Do not follow a refused ancestor or
    # interpret metadata below a directory already known to be unsafe.
    def inspect(path, purpose, check, *, missing=True, kind='file'):
        if any(Path(item['path']) == path or Path(item['path']) in path.parents for item in issues):
            return
        try:
            if (info := safety.checked_stat(path, purpose, missing=missing, kind=kind)) is not None:
                check(info)
        except safety.PreflightBlocked as error:
            issues.extend(error.issues)
        except (OSError, ValueError, RecursionError) as error:
            issues.append(safety.preflight_issue(path, purpose, 'invalid_metadata', str(error), RECOVERY_ACTION))

    if not any(Path(item['path']) == root or Path(item['path']) in root.parents for item in issues):
        try:
            if root.exists():
                lock_directory_snapshot(root)
                inspect(root / LOCK_NAME, LOCK_PURPOSE, lambda info: check_lock_file(root / LOCK_NAME, info), kind=None)
        except safety.PreflightBlocked as error:
            issues.extend(error.issues)
        inspect(root / RECEIPT_NAME, RECEIPT_PURPOSE, lambda _: guard_science(root))

    config = science_config.active_path().absolute()
    inspect(config, 'Installer package settings', lambda _: science_config.migrate(science_config.read_json(config), BUNDLE))
    listing = science_config.package_list(config)
    if any(item['path'] == str(config) for item in issues):
        inspect(listing, 'Editable package list', lambda _: None)
    else:
        inspect(listing, 'Editable package list',
                lambda _: science_config.require_workflow(science_config.effective(BUNDLE, config)))
    inspect(config.with_name('science-config-origins.json'), 'Package configuration origin record',
            lambda _: science_config._origin_known(config, root))
    if issues:
        raise safety.PreflightBlocked(*issues)
    return root


def platform_guard():
    if sys.platform != 'linux' or os.uname().machine != 'x86_64':
        raise InstallError('Ubuntu x86-64 is required for installation.')
    import platform
    os_release = platform.freedesktop_os_release()
    if os_release.get('ID') != 'ubuntu' or os_release.get('VERSION_ID') not in ['24.04', '26.04']:
        raise InstallError('Only Ubuntu 24.04/26.04 LTS is supported.')


def bootstrap(root, config, home=None, fetch=None):
    root = guard_root(root, home, allow_new=True)
    if root.exists() and using_science(root / 'envs/science'):
        raise InstallError('Close/deactivate science before installation/update.')
    created_root = not root.exists()
    if created_root:
        root.mkdir(parents=True)
        atomic_bytes(root / '.scientific-python-installer-state',
                     (MARKER + '\ninstaller_version=' + config['InstallerVersion'] + '\nstatus=prepared\nlayout=home\nroot_owned=true\n').encode(), 0o600)
    if created_root:
        write_json(root / '.science-root-owner.json', {'managed_by': 'scientific-python-ubuntu', 'scope': 'micromamba-binary',
            'root': str(root), 'executable': str(root / 'bin/micromamba'), 'sha256': config['MicromambaExeSha256'],
            'created_root_identity': [root.stat().st_dev, root.stat().st_ino]})
    (root / 'tmp').mkdir(exist_ok=True)
    (root / 'bin').mkdir(exist_ok=True)
    mm = root / 'bin/micromamba'
    if mm.is_symlink():
        raise InstallError('Refusing to replace a symlinked executable.')
    if mm.is_file() and hashlib.sha256(mm.read_bytes()).hexdigest() == config['MicromambaExeSha256']:
        return False
    url = 'https://github.com/mamba-org/micromamba-releases/releases/download/' + config['MicromambaRelease'] + '/' + config['MicromambaArchive']
    with tempfile.TemporaryDirectory(prefix='bootstrap-', dir=root / 'tmp') as tmp:
        archive = Path(tmp) / 'micromamba.tar.bz2'
        if fetch:
            fetch(url, archive)
        else:
            with urllib.request.urlopen(url, timeout=120) as response, archive.open('wb') as out:
                shutil.copyfileobj(response, out)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != config['MicromambaArchiveSha256']:
            raise InstallError('Micromamba archive SHA256 mismatch.')
        with tarfile.open(archive, 'r:bz2') as tar:
            member = tar.getmember('bin/micromamba')
            if not member.isfile():
                raise InstallError('Unexpected Micromamba archive member.')
            content = tar.extractfile(member).read()
        if hashlib.sha256(content).hexdigest() != config['MicromambaExeSha256']:
            raise InstallError('Micromamba executable SHA256 mismatch.')
        if mm.exists():
            raise InstallError('Existing Micromamba executable differs; it will not be replaced automatically.')
        atomic_bytes(mm, content, 0o755)
    return True


def run_process(argv, env=None, timeout=None):
    return subprocess.run([str(a) for a in argv], env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', timeout=timeout)


def parse_plan(output):
    for i, char in enumerate(output):
        if char == '{':
            try:
                value, _ = json.JSONDecoder().raw_decode(output[i:])
                if isinstance(value, dict) and 'success' in value:
                    return value
            except ValueError:
                pass
    raise InstallError('Micromamba did not return transaction JSON.')


def proposed_cuda_versions(output, installed):
    plan = parse_plan(output)
    if plan['success'] is not True:
        raise InstallError('The native package manager did not report a successful CUDA solve.')
    actions = plan.get('actions') or {}
    names = ('cuda-version', 'cuda-arch')
    removed = {row['name'] for row in actions.get('UNLINK', ()) if row['name'] in names}
    selected = {name: installed[name] for name in names if name in installed and name not in removed}
    selected.update((row['name'], row) for row in actions.get('LINK', ()) if row['name'] in names)
    return selected


def public_record(record):
    return {key: record.get(key) for key in ['name', 'version', 'build', 'build_string', 'subdir', 'sha256']}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def package_fingerprint(installed):
    return fingerprint([public_record(r) for r in sorted(installed.values(), key=lambda r: r['name'])])


def isolated_env(root, mm, home=None):
    env = os.environ.copy()
    for key in list(env):
        if key.startswith(('CONDA_', 'MAMBA_', 'SPYDER_')) or key in ('CONDARC', 'MAMBARC', 'PYTHONHOME', 'PYTHONPATH', 'PYTHONUSERBASE'):
            env.pop(key, None)
    # Micromamba invokes target Python's pip inspect when classifying UNLINKs.
    # A same-name distribution from the user site must never shadow a Conda record.
    env.update(PYTHONNOUSERSITE='1', MAMBA_ROOT_PREFIX=str(root), MAMBA_EXE=str(mm), CONDA_EXE=str(mm),
               CONDA_PKGS_DIRS=str(Path(root) / 'pkgs'), TMPDIR=str(Path(root) / 'tmp'))
    if home is not None: env['HOME'] = str(home)
    return env


def has_nvidia_device(runner=None, env=None):
    nvidia_smi = shutil.which('nvidia-smi')
    if not nvidia_smi:
        return False
    try:
        devices = (runner or run_process)([nvidia_smi, '-L'], env=env, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return False
    return devices.returncode == 0 and bool(re.search(r'^GPU \d+:', devices.stdout, re.MULTILINE))


def cuda_solver_settings(mm, root, runner, env):
    nvidia_smi = shutil.which('nvidia-smi')
    if not nvidia_smi:
        raise InstallError('PyTorch CUDA requires nvidia-smi and a working NVIDIA driver.')
    driver = runner([nvidia_smi, '--query', '-u', '-x'], env=env, timeout=15)
    devices = runner([nvidia_smi, '--query-gpu=compute_cap', '--format=csv,noheader'], env=env, timeout=15)
    versions = re.findall(r'<cuda_version>\s*([1-9]\d*\.\d+)\s*</cuda_version>', driver.stdout)
    releases = re.findall(r'<driver_version>\s*([1-9]\d*(?:\.\d+){1,3})\s*</driver_version>', driver.stdout)
    capabilities = devices.stdout.strip().splitlines()
    if (driver.returncode or devices.returncode or len(versions) != 1 or len(releases) != 1 or not capabilities or
            any(not re.fullmatch(r'[1-9]\d*\.\d+', item.strip()) for item in capabilities)):
        raise InstallError('The NVIDIA driver capability and GPU compute capability could not be verified.')
    driver_version = versions[0]
    gpu_arch = min((item.strip() for item in capabilities), key=version)

    def virtual_packages(overrides):
        info = runner([mm, 'info', '--no-rc', '-r', root, '--json'], env=env | overrides, timeout=30)
        if info.returncode:
            raise InstallError('Could not verify CUDA compatibility in Micromamba.')
        rows = json.loads(info.stdout).get('virtual packages', [])
        result = {}
        for row in rows:
            match = re.fullmatch(r'(__cuda|__cuda_arch)=([1-9]\d*\.\d+)=0', row)
            if match:
                if match[1] in result:
                    raise InstallError('Micromamba reported ambiguous CUDA virtual packages.')
                result[match[1]] = match[2]
        return result

    native = virtual_packages({})
    overrides = {}
    if native.get('__cuda') != driver_version:
        overrides['CONDA_OVERRIDE_CUDA'] = driver_version
    if '__cuda_arch' in native and native['__cuda_arch'] != gpu_arch:
        raise InstallError('Micromamba GPU architecture disagrees with the detected hardware.')
    if overrides:
        verified = virtual_packages(overrides)
        if verified.get('__cuda') != driver_version:
            raise InstallError('Micromamba could not verify the NVIDIA driver CUDA capability.')
        if verified.get('__cuda_arch') != native.get('__cuda_arch'):
            raise InstallError('Micromamba returned a CUDA architecture different from the verified hardware.')
    major, minor = map(int, driver_version.split('.'))
    print(f'NVIDIA driver {releases[0]} reports CUDA {driver_version}; GPU compute capabilities: '
          f'{", ".join(item.strip() for item in capabilities)} (minimum {gpu_arch}).', flush=True)
    if overrides:
        print('Using verified hardware values in Micromamba subprocesses: ' +
              ', '.join(f'{key}={value}' for key, value in overrides.items()), flush=True)
    # NVIDIA documents CUDA 13 minor compatibility for R580 and newer.
    minor_limit = '14' if major == 13 and version(releases[0])[0] >= 580 else None
    return {'driver': driver_version, 'architecture': gpu_arch, 'runtime_limit': f'{major}.{minor + 1}',
            'minor_limit': minor_limit, 'overrides': overrides, 'native_arch': '__cuda_arch' in native}


def assert_cuda_solution(after, settings):
    runtime = after.get('cuda-version', {})
    toolkit = runtime.get('version')
    minimum = after.get('cuda-arch', {}).get('version')
    if not minimum or version(minimum) > version(settings['architecture']):
        raise InstallError('The planned CUDA packages lack a verified compatible GPU compute capability.')
    if not toolkit:
        raise InstallError('The planned CUDA packages lack a runtime version record.')
    if version(toolkit) < version(settings['runtime_limit']):
        return False
    if (not settings['minor_limit'] or version(toolkit)[0] != version(settings['driver'])[0]
            or version(toolkit) >= version(settings['minor_limit'])):
        raise InstallError('The planned CUDA runtime exceeds the verified driver capability.')
    return True


def solver_conflict(result, pattern):
    try:
        problems = json.loads(result.stdout).get('solver_problems', [])
    except (ValueError, AttributeError):
        return False
    return any(re.search(pattern, str(problem)) for problem in problems)


def cuda_runtime_conflict(result):
    return solver_conflict(result, r'\bcuda-version\b')


def transaction_state(root, *, inventory=None):
    """Classify an owned prefix using its early receipt and readable package metadata."""
    root = Path(root)
    prefix = root / 'envs/science'
    if not os.path.lexists(prefix):
        return {'environment_state': 'absent', 'repair_required': False}
    try:
        if not owned_science(root):
            return {'environment_state': 'unmanaged', 'repair_required': True}
        receipt = ownership_json(root / '.science-env-owner.json')
        safety.plain_path(root / '.scientific-python-installer-state', missing=True)
        installer_state = read_state(root)
    except (OSError, ValueError, InstallError) as error:
        return {'environment_state': 'unmanaged', 'repair_required': True,
                'ownership_issue': getattr(error, 'code', 'unverified_receipt')}
    phase = receipt['phase']
    if phase in ('download', 'creating'):
        state = 'create_interrupted'
    else:
        try:
            current = records(prefix) if inventory is None else inventory
        except (OSError, ValueError, InstallError):
            current = None
        if not current:
            state = 'invalid_package_database'
        elif phase in ('transaction', 'updating'):
            state = 'update_interrupted'
        elif installer_state.get('status') == 'packages_ready':
            state = 'finalization_pending'
        else:
            state = 'ready'
            if not receipt.get('native_schema') and (root / '.science-attempt.json').is_file():
                with contextlib.suppress(OSError, ValueError, InstallError):
                    old = safety.json_regular(root / '.science-attempt.json')
                    if old.get('status') == 'repair_started' or (old.get('package_changes_started') is True
                            and old.get('transaction_state') != 'completed' and old.get('status') != 'packages_updated'):
                        state = 'update_interrupted'
    return {'environment_state': state, 'repair_required': state != 'ready'}


def legacy_inventory(root):
    root = Path(root)
    evidence = []
    for pattern in ('.science-attempt.json', '.science-update-plan.json', '.science-transactions',
                    '.science-*-backup*', '.science-record-repair*', 'science-transaction-*'):
        evidence.extend(str(path.relative_to(root)) for path in root.glob(pattern))
    return sorted(set(evidence))


def legacy_disposable(root):
    """Only a verified old installer work directory is eligible for cleanup."""
    base = root / '.science-transactions'
    if not base.is_dir() or base.is_symlink():
        return []
    ownership = {'managed_by': safety.PRODUCT, 'root': str(root), 'scope': 'locked-transactions'}
    if not (base / '.owner.json').is_file() or ownership_json(base / '.owner.json') != ownership:
        return []
    targets = []
    for entry in sorted(base.iterdir()):
        work = entry / 'work'
        if (not re.fullmatch('[a-f0-9]{64}', entry.name) or entry.is_symlink()
                or not work.is_dir() or work.is_symlink()):
            continue
        with contextlib.suppress(OSError, ValueError, InstallError):
            evidence = ownership_json(entry / 'approved-lock.json')
            if fingerprint(evidence) == entry.name and evidence.get('prefix') == str(root / 'envs/science'):
                targets.append(work)
    return targets


def cleanup_legacy(root, targets, home=None):
    with locked(root, reuse=True):
        guard_root(root, home, existing=True)
        prefix = root / 'envs/science'
        if using_science(prefix):
            raise_busy(prefix)
        if transaction_state(root)['environment_state'] not in ('ready', 'absent') or legacy_disposable(root) != targets:
            raise InstallError('Legacy work still needs review or cleanup targets changed. Evidence was preserved.')
        plans = [safety.tree_plan(path) for path in targets]
        for plan in plans:
            safety.remove_tree(plan)


# PyTorch brings some compiler executables transitively. The target headers,
# device runtime and linker inputs are separate conda-forge Linux packages.
CUDA_DEVELOPMENT = ('cuda-nvcc-tools', 'cuda-nvcc-dev_linux-64',
                    'cuda-cudart-dev_linux-64', 'cuda-cudart-static_linux-64')
# NVCC 12.9 accepts GCC 6 through 14. The sysroot must fit Ubuntu 24.04.
CUDA_129_HOST = ('gxx_linux-64>=6,<15', 'sysroot_linux-64<2.40')


def native_command(mm, root, prefix, operation, channels, freeze=False, repair=False):
    command = [mm, operation, '--no-rc', '-r', root, '-p', prefix]
    if operation == 'remove':
        return [*command, '--no-prune-deps']
    command += ['--override-channels', '--strict-channel-priority', '--no-pyc', '--no-allow-uninstall', '--no-shortcuts']
    if operation == 'update':
        command.append('--no-prune-deps')
    if freeze:
        command.append('--freeze-installed')
    if repair:
        command.append('--force-reinstall')
    for channel in channels:
        command.extend(('-c', channel))
    return command


def native_matchspecs(command, requested):
    if command[1] != 'update':
        return requested
    # In Micromamba a bare name creates an Update job only. An explicit
    # MatchSpec also creates an Install job. A nonnegative build number
    # matches every valid Conda build without constraining versions or builds.
    return [spec + "[build_number='>=0']" if spec.lower() == spec_name(spec) else spec
            for spec in requested]


def native_run(command, env, lock_fd):
    # These are the active terminal streams, including the native approval prompt.
    # The child retains the installer lock if the frontend is abruptly killed.
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise InstallError('Open an interactive terminal to review the package manager plan.')
    return subprocess.run([str(value) for value in command], env=env, pass_fds=(lock_fd,)).returncode


def claim_prefix(root, prefix, mm, fresh):
    receipt_path = root / '.science-env-owner.json'
    marker = prefix / '.science-owner.json'
    if not receipt_executable(str(mm)):
        raise InstallError('Select an absolute Micromamba executable path before changing package state.')
    receipt = {'managed_by': safety.PRODUCT, 'scope': 'science-environment', 'root': str(root),
               'prefix': str(prefix), 'micromamba_exe': str(mm), 'native_schema': 1}
    if fresh:
        # Reserve only an empty skeleton initially. Native install leaves the
        # bound inode in place, including after a cancelled or interrupted run.
        previous = ownership_json(receipt_path) if receipt_path.is_file() else None
        write_json(receipt_path, {**receipt, 'phase': 'download', 'prefix_identity': None})
        try:
            prefix.mkdir(parents=True)
        except FileExistsError as error:
            if previous is None:
                safety.unlink_file(safety.file_plan(receipt_path))
            else:
                write_json(receipt_path, previous)
            raise InstallError('Another process created the selected Science path. Review its ownership.') from error
        (prefix / 'conda-meta').mkdir()
        (prefix / 'conda-meta/history').touch(exist_ok=False)
    info = prefix.stat()
    receipt.update(phase='creating' if fresh else 'updating', prefix_identity=[info.st_dev, info.st_ino])
    write_json(receipt_path, receipt)
    if not marker.exists():
        write_json(marker, {'managed_by': safety.PRODUCT, 'root': str(root)})
    return receipt


def solve_cuda(root, prefix, mm, config, before, command, requested, runner, env, stack, *, repair, freeze):
    with validation.waiting('Checking GPU, driver and Micromamba CUDA virtual packages'):
        settings = cuda_solver_settings(mm, root, runner, env)
    env.update(settings['overrides'])
    direct = {spec_name(request) for request in requested}
    requested.extend(name for name in CUDA_DEVELOPMENT if name not in direct)
    requested.append('cuda-arch<=' + settings['architecture'])
    runtime_bound = len(requested)
    requested.append('cuda-version<' + settings['runtime_limit'])
    fallback = None

    def dry_run():
        nonlocal fallback
        if fallback is None:
            with validation.waiting('Micromamba CUDA compatibility dry-run'):
                result = runner([*command, '--dry-run', '--json', *native_matchspecs(command, requested)], env=env)
            if result.returncode and not settings['native_arch'] and solver_conflict(result, r'\b__cuda_arch\b'):
                print('Checking compatible CUDA packages using the isolated Conda CEP 46 fallback.', flush=True)
                fallback = cuda_solver.Solver(root, mm, settings, conda_bridge, safety, write_json, runner, env, stack)
            else:
                return result
        with validation.waiting('Checking Conda NVIDIA virtual packages and solving CUDA dependencies'):
            return fallback.probe(prefix, config['Channels'], requested, freeze=freeze, repair=repair)

    result = dry_run()
    if result.returncode and settings['minor_limit'] and cuda_runtime_conflict(result):
        print('Checking CUDA 13 minor compatibility for the detected driver.', flush=True)
        requested[runtime_bound] = 'cuda-version<' + settings['minor_limit']
        result = dry_run()
    if result.returncode:
        raise InstallError('CUDA dependency solve failed. Review the detected driver, GPU and package constraints.\n'
                           + (result.stderr or result.stdout).strip())
    selected = proposed_cuda_versions(result.stdout, before)
    minor_compatibility = assert_cuda_solution(selected, settings)
    series = '.'.join(selected['cuda-version']['version'].split('.')[:2])
    requested[runtime_bound] = 'cuda-version=' + series
    if series == '12.9':
        requested.extend(spec for spec in CUDA_129_HOST if spec not in requested)
    print(f"Selected CUDA {series}; minimum GPU compute capability {settings['architecture']}.", flush=True)
    if minor_compatibility:
        print('This CUDA version uses NVIDIA minor compatibility. New driver features and PTX JIT may require a newer driver.', flush=True)
    return fallback, settings


def native_requests(config):
    requested = specs(config)
    foundations = {'python', 'python_abi', 'spyder', 'apache-arrow-proc', 'opencv', 'ffmpeg'}
    # The native solver intersects a user's more-specific MatchSpecs with the
    # compatibility requirements. The saved requests and channels stay intact.
    return requested + [spec for spec in science_config.defaults(BUNDLE)['ScientificPackages']
                        if spec_name(spec) in foundations and spec not in requested]


def sync(root, config, runner=run_process, home=None, mm=None, existing=False, *, execute=native_run, repair=False):
    root = guard_root(root, home, existing=existing)
    prefix = root / 'envs/science'
    mm = Path(mm) if mm else root / 'bin/micromamba'
    with locked(root, reuse=True), contextlib.ExitStack() as stack:
        guard_science(root)
        if execute is native_run and (not sys.stdin.isatty() or not sys.stdout.isatty()):
            raise InstallError('Open an interactive terminal to review the package manager plan.')
        if using_science(prefix):
            raise_busy(prefix, 'updated')
        metadata = prefix / 'conda-meta'
        before = {}
        boundary = None
        if prefix.exists():
            python_isolation_files(prefix)
            boundary = lifecycle.directory_boundary(metadata, {'history'})
            with contextlib.suppress(OSError, ValueError, InstallError):
                before = records(prefix)
        state = transaction_state(root, inventory=before)['environment_state']
        if state not in ('absent', 'ready', 'finalization_pending') and not (repair and state == 'update_interrupted'):
            raise InstallError('Science state is ' + state + '. Use menu R for recovery options.')
        fresh = state == 'absent'
        requested = native_requests(config)
        backend = science_config.pytorch_backend(requested)
        if backend == 'conflicting':
            raise InstallError('The configuration requests conflicting PyTorch backends.')
        missing = {spec_name(spec) for spec in requested} - before.keys()
        if missing and not fresh:
            print('Requested packages to restore or add: ' + ', '.join(sorted(missing)), flush=True)
        freeze = (backend == 'cuda' and not repair and before.get('pytorch', {}).get('build', '').startswith('cuda')
                  and not set(CUDA_DEVELOPMENT).issubset(before))
        freeze = freeze or bool(before and missing and not repair and missing <= {'h5py', 'structlog'})
        cuda_missing = backend == 'cuda' and not {*CUDA_DEVELOPMENT, 'cuda-version', 'cuda-arch'} <= before.keys()
        operation = 'install' if fresh or missing or repair or cuda_missing else 'update'
        env = isolated_env(root, mm, home)
        (root / 'tmp').mkdir(exist_ok=True)
        command = native_command(mm, root, prefix, operation, config['Channels'], freeze=freeze, repair=repair)
        if fresh:
            probe = native_command(mm, root, prefix, 'create', config['Channels'])
        else:
            probe = command
        fallback = None
        cuda = None
        if backend == 'cuda':
            fallback, cuda = solve_cuda(root, prefix, mm, config, before, probe, requested, runner, env, stack,
                                        repair=repair, freeze=freeze)
        if using_science(prefix):
            raise_busy(prefix, 'updated')
        # Reject redirected or replaced prefixes after CUDA and before native launch.
        guard_root(root, home, existing=existing)
        guard_science(root)
        if fresh != (not prefix.exists()):
            raise InstallError('Science prefix changed while preparing the native command.')
        if not fresh and lifecycle.directory_boundary(metadata, {'history'}) != boundary:
            raise InstallError('Installed packages changed while preparing the native command. Retry.')
        history = prefix / 'conda-meta/history'
        previous_history = None if fresh else lifecycle.path_stamp(history)
        receipt_path = root / '.science-env-owner.json'
        if fresh and os.path.lexists(receipt_path) and not owned_science(root):
            raise InstallError('Unexpected ownership evidence for the selected prefix. Review Diagnostics.')
        previous_receipt = None if fresh else ownership_json(receipt_path)
        if not fresh:
            refresh_spyder_activation(root)
        receipt = claim_prefix(root, prefix, mm, fresh)
        mm_command = [*command, *native_matchspecs(command, requested)]
        if fallback is not None:
            mm_command = fallback.command(prefix, config['Channels'], requested, freeze=freeze, repair=repair)
        if fallback is None and disabled_spyder_menu(prefix, before.get('spyder-base', {})):
            print('The Spyder package disabled its Menu descriptor. Micromamba may report a shortcut unlink warning.'
                  ' The Scientific Python desktop launchers are managed separately.', flush=True)
        print('Review the package manager plan and approve changes at its prompt.', flush=True)
        start = time.monotonic()
        code = execute(mm_command, env, _HELD_LOCKS[lock_key(root)])
        print(f'Package manager finished in {time.monotonic() - start:.1f} s.', flush=True)
        if code:
            raise InstallError(f'Package manager failed (exit {code}). Use menu R to review the interrupted operation.')
        guard_science(root)
        installed = (before if not fresh and lifecycle.directory_boundary(metadata, {'history'}) == boundary
                     else records(prefix))
        changed = installed is not before and package_fingerprint(installed) != package_fingerprint(before)
        if not installed:
            if fresh:
                raise OperationDeclined('No packages were installed. Menu R can remove the owned empty prefix.')
            raise InstallError('The package database became empty. Use menu R for recovery.')
        if not changed and lifecycle.path_stamp(history) == previous_history and (fallback is None or repair):
            write_json(receipt_path, previous_receipt)
            raise OperationDeclined('No package transaction was applied. The existing Science state was preserved.')
        if cuda:
            assert_cuda_solution(installed, cuda)
        if repair:
            record_check.require_clean(prefix)
        write_json(root / '.science-env-owner.json', {**receipt, 'phase': 'installed'})
        if fallback is None and cuda and cuda['native_arch']:
            retired = cuda_solver.removal_plan(root, safety)
            if retired:
                safety.remove_tree(retired)
        return changed, installed


def remove_optional(root, config, names, mm, home=None, *, runner=run_process, execute=native_run):
    root = guard_root(root, home, existing=True)
    prefix = root / 'envs/science'
    with locked(root, reuse=True):
        guard_science(root)
        if transaction_state(root)['environment_state'] != 'ready':
            raise InstallError('A working owned Science environment is required. Review menu R if an operation was interrupted.')
        if using_science(prefix):
            raise_busy(prefix, 'updated')
        before = records(prefix)
        targets = set(names) & before.keys()
        if not targets:
            return True
        if targets & {spec_name(spec) for spec in specs(config)}:
            raise InstallError('An optional removal cannot target a package required by the active requests.')
        env = isolated_env(root, mm, home)
        command = [*native_command(mm, root, prefix, 'remove', ()), *sorted(targets)]
        result = runner([*command, '--dry-run', '--json'], env=env)
        if result.returncode:
            raise InstallError('Package manager could not plan removal.\n' + (result.stderr or result.stdout).strip())
        actions = parse_plan(result.stdout).get('actions', {})
        extra = {entry['name'] for entry in actions.get('UNLINK', ())} - targets
        if extra or actions.get('LINK'):
            raise InstallError('Optional removal would affect additional packages: ' + ', '.join(sorted(extra)))
        if using_science(prefix):
            raise_busy(prefix, 'updated')
        guard_science(root)
        if records(prefix) != before:
            raise InstallError('Installed packages changed during review. Retry with the updated prefix.')
        receipt = claim_prefix(root, prefix, mm, False)
        code = execute(command, env, _HELD_LOCKS[lock_key(root)])
        if code:
            raise InstallError(f'Package removal failed (exit {code}). Review menu R.')
        guard_science(root)
        installed = records(prefix)
        if (before.keys() - installed.keys()) - targets:
            raise InstallError('Unexpected dependent removals. Review Diagnostics and menu R.')
        require_installed_requests(installed, config)
        write_json(root / '.science-env-owner.json', {**receipt, 'phase': 'installed'})
        return not (targets & installed.keys())


def strip_blocks(content, begin, end):
    lines = content.splitlines(keepends=True)
    output = []; skipping = False
    for line in lines:
        marker = line.rstrip(b'\r\n')
        if marker == begin:
            if skipping:
                raise InstallError('Nested managed Bash block; profile unchanged.')
            skipping = True
        elif marker == end:
            if not skipping:
                raise InstallError('Unmatched managed Bash marker; profile unchanged.')
            skipping = False
        elif not skipping:
            output.append(line)
    if skipping:
        raise InstallError('Unclosed managed Bash block; profile unchanged.')
    return b''.join(output)


def profile(root, home=None, remove=False, mm=None):
    home = Path(home) if home is not None else Path.home()
    guard_root(root, home, existing=True)
    bashrc = home / '.bashrc'
    old = bashrc.read_bytes() if bashrc.exists() else b''
    new = strip_blocks(old, PATH_BEGIN, PATH_END)
    if not remove:
        block = (PATH_BEGIN + b'\n# Managed Scientific Python command paths.\n'
                 b'case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) export PATH="$HOME/.local/bin:$PATH" ;; esac\n')
        if mm is not None:
            block += ('if ! command -v micromamba >/dev/null 2>&1; then\n'
                      '    export PATH=' + shlex.quote(str(Path(mm).parent)) + ':"$PATH"\n'
                      '    if [[ -z ${MAMBA_ROOT_PREFIX-} ]]; then export MAMBA_ROOT_PREFIX=' + shlex.quote(str(root)) + '; fi\n'
                      'fi\n').encode()
        block += PATH_END + b'\n'
        new = new.rstrip(b'\r\n') + b'\n\n' + block if new else block
    if new != old:
        atomic_bytes(bashrc.resolve() if bashrc.is_symlink() else bashrc, new, None if bashrc.exists() else 0o644)

def desktop_exec(path):
    value = str(path)
    if '\n' in value or '\r' in value:
        raise InstallError('Invalid desktop launcher path.')
    value = value.replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
    # Desktop string unescaping precedes Exec argument unquoting. Preserve the
    # Exec-level backslashes through both layers (freedesktop Exec section 7).
    value = value.replace('\\', '\\\\')
    return '"' + value + '" %F'


def spyder_profile_hook(root, support, active, *, legacy=False):
    # Micromamba runs deactivate.d with the outgoing CONDA_SHLVL. Popping a
    # stacked environment can re-run activate.d for an already saved level.
    header = '# Scientific Python managed Spyder profile ' + fingerprint(str(root)) + '\n'
    guard = ''
    if active and not legacy:
        # Native package scripts activate the prefix while it is being changed.
        # They do not use Spyder's interactive user profile.
        guard = ('if [[ ${PREFIX-} == ' + shlex.quote(str(root / 'envs/science')) +
                 ' && -n ${PKG_NAME:-} && -n ${PKG_BUILDNUM:-} ]]; then return 0; fi\n')
    slot = '_SCIENCE_SPYDER_' + fingerprint(str(root))[:16] + '_'
    body = """
case ${CONDA_SHLVL:-} in
    ''|*[!0-9]*) printf 'Invalid science activation level.\\n' >&2; return 1 ;;
esac
_science_slot=@SLOT@${CONDA_SHLVL}
"""
    # Export each frame so a child Bash can deactivate an inherited science.
    if active:
        body += """
_science_state=${_science_slot}_set
if [[ ! -v $_science_state ]]; then
    export "${_science_state}=${SPYDER_CONFDIR+x}" "${_science_slot}_value=${SPYDER_CONFDIR-}"
fi
if ! _science_profile=$(/usr/bin/python3 -I -B @MANAGER@ spyder-profile --root @ROOT@); then
    # Some activation drivers continue after a failed sourced hook. Prevent a
    # subsequent plain Spyder from silently opening the previous/shared profile.
    export SPYDER_CONFDIR=/dev/null/science-spyder-profile-unavailable
    unset _science_profile _science_slot _science_state
    return 1
fi
export SPYDER_CONFDIR="$_science_profile"
unset _science_profile _science_state
"""
    else:
        body += """
_science_state=${_science_slot}_set
_science_value=${_science_slot}_value
case ${!_science_state-missing} in
    x) export SPYDER_CONFDIR="${!_science_value}" ;;
    '') unset SPYDER_CONFDIR ;;
esac
unset "$_science_state" "$_science_value" _science_state _science_value
"""
    body = body.replace('@SLOT@', slot).replace('@MANAGER@', shlex.quote(str(support / 'science-manager.py')))
    return header + '[ -n "${BASH_VERSION:-}" ] || return 0\n' + guard + body.replace('@ROOT@', shlex.quote(str(root))) + 'unset _science_slot\n'


def refresh_spyder_activation(root):
    hook = root / 'envs/science/etc/conda/activate.d/scientific-python-spyder.sh'
    support = root / 'share/scientific-python'
    try:
        existing, _, _ = safety.read_regular(hook)
    except (OSError, InstallError):
        return
    if existing == spyder_profile_hook(root, support, True, legacy=True).encode():
        atomic_bytes(hook, spyder_profile_hook(root, support, True).encode(), 0o644)


def prepare_spyder_profile(root, home=None):
    # Spyder 6 stores the two switches in spyder.ini and the path in
    # transient.ini. Touch only those options, in the existing owned profile.
    root = guard_root(root, home, existing=True)
    if not owned_science(root) or not (root / 'envs/science').is_dir():
        raise InstallError('An owned science environment is required for Spyder settings.')
    profile = prepare_settings(root, home)
    updates = []
    for name, options in [('spyder.ini', {'default': 'True', 'custom': 'False'}),
                          ('transient.ini', {'executable': str(root / 'envs/science/bin/python')})]:
        path = safety.plain_path(profile / 'config' / name, missing=True)
        config = configparser.RawConfigParser()
        if path.exists():
            config.read_string(safety.read_regular(path)[0].decode('utf-8'))
        if not config.has_section('main_interpreter'):
            config.add_section('main_interpreter')
        section = config['main_interpreter']
        if any(section.get(key) != value for key, value in options.items()):
            section.update(options)
            output = io.StringIO()
            config.write(output)
            updates.append((path, output.getvalue().encode('utf-8')))
    for path, content in updates:
        atomic_bytes(path, content, 0o600)
    return profile


def python_isolation_files(prefix, directory=BUNDLE):
    """Validate the prefix-scoped files without replacing foreign startup policy."""
    shared = science_config.shared(directory)
    variables = shared / 'science-python-env.json'
    env_file = prefix / 'etc/conda/env_vars.d/scientific-python.json'
    cfg = prefix / 'pyvenv.cfg'
    shadow = safety.plain_path(prefix / 'bin/pyvenv.cfg', missing=True)
    if shadow.exists():
        raise InstallError('An executable-local pyvenv.cfg shadows Science isolation.')
    policy = science_config.read_json(variables)
    state = prefix / 'conda-meta/state'
    for path in [env_file, cfg, state]:
        safety.plain_path(path, missing=True)
    competitors = sorted(env_file.parent.glob('*.json'))
    for path in competitors + ([state] if state.exists() else []):
        if path == env_file:
            continue
        data = safety.json_regular(path)
        if path == state:
            data = data.get('env_vars', {})
        if not isinstance(data, dict):
            raise InstallError('Invalid Science environment variables: ' + str(path))
        if any(key in policy and value != policy[key] for key, value in data.items()):
            raise InstallError('Conflicting Science Python isolation variable in ' + str(path))
    files = [(cfg, (shared / 'science-pyvenv.cfg').read_bytes()), (env_file, variables.read_bytes())]
    for path, content in files:
        if path.exists() and safety.read_regular(path)[0] != content:
            raise InstallError('Foreign Python isolation file is preserved: ' + str(path))
    return files


def artifacts(root, directory=BUNDLE, home=None, mm=None, desktop_shortcut=None):
    home = Path(home) if home is not None else Path.home()
    root = guard_root(root, home, existing=True)
    mm = Path(mm) if mm else root / 'bin/micromamba'
    launcher = home / '.local/bin/science-spyder'
    desktop = home / '.local/share/applications/scientific-python-spyder.desktop'
    targets = [(launcher, b'# Scientific Python managed Spyder launcher'), (desktop, b'X-Scientific-Python-Managed=true')]
    if desktop_shortcut: targets.append((Path(desktop_shortcut), b'X-Scientific-Python-Managed=true'))
    root_id = fingerprint(str(root))
    for path, marker in targets:
        safety.plain_path(path, missing=True)
        if path.is_symlink() or (path.exists() and marker not in path.read_bytes()):
            raise InstallError('A foreign or symlinked launcher exists: ' + str(path))
        if path == launcher and path.exists() and ('# Scientific-Python-Root-Id: ' + root_id + '\n').encode() not in path.read_bytes() and str(root).encode() not in path.read_bytes():
            raise InstallError('A managed command launcher belongs to another root.')
        if path.exists() and b'X-Scientific-Python-Root-Id=' in path.read_bytes() and ('X-Scientific-Python-Root-Id=' + root_id + '\n').encode() not in path.read_bytes():
            raise InstallError('A launcher belongs to another root: ' + str(path))
    support = root / 'share/scientific-python'
    if support.is_symlink(): raise InstallError('Symlinked support directory refused.')
    if support.exists() and not (support / 'science-release.json').is_file():
        raise InstallError('Unmanaged support directory will not be overwritten.')
    prefix = root / 'envs/science'
    hooks = []
    if prefix.exists():
        guard_science(root)
        hooks.extend(python_isolation_files(prefix, directory))
        for active, group in [(True, 'activate.d'), (False, 'deactivate.d')]:
            hook = prefix / 'etc/conda' / group / 'scientific-python-spyder.sh'
            content = spyder_profile_hook(root, support, active).encode()
            safety.plain_path(hook, missing=True)
            if hook.exists() and safety.read_regular(hook)[0] not in (
                    content, spyder_profile_hook(root, support, active, legacy=True).encode()):
                raise InstallError('Foreign or edited Spyder activation hook is preserved: ' + str(hook))
            hooks.append((hook, content))
            hook = prefix / 'etc/conda' / group / 'scientific-python-cuda-host.sh'
            content = cuda_host_hook(prefix, active).encode()
            safety.plain_path(hook, missing=True)
            if hook.exists() and safety.read_regular(hook)[0] != content:
                raise InstallError('Foreign or edited CUDA activation hook is preserved: ' + str(hook))
            hooks.append((hook, content))
        prepare_spyder_profile(root, home)
    # Refresh the immutable platform bundle and retire verified files from the previous manifest.
    source_manifest = (Path(directory) / 'SHA256SUMS.txt').read_bytes()
    old_manifest = support / 'SHA256SUMS.txt'
    previous_manifest = safety.read_regular(old_manifest)[0] if old_manifest.is_file() else b''
    for line in source_manifest.decode().splitlines():
        _, name = line.split('  ', 1)
        source = science_config.shared(directory) / name[7:] if name.startswith('shared/') else Path(directory) / name
        destination = support / name
        content = source.read_bytes()
        executable = name == 'science-spyder-micromamba.py'
        existing = safety.read_regular(destination) if destination.is_file() else None
        if existing is None or existing[0] != content or (executable and existing[2] != 0o755):
            atomic_bytes(destination, content, 0o755 if executable else 0o644)
    for name in ('science_transaction.py', 'science_repair.py'):
        obsolete = support / name
        if obsolete.is_file() and not obsolete.is_symlink():
            plan = safety.file_plan(obsolete)
            if (plan['sha256'] + '  ' + name).encode() in previous_manifest.splitlines():
                safety.unlink_file(plan)
    if previous_manifest != source_manifest:
        atomic_bytes(old_manifest, source_manifest, 0o644)
    snapshot = support / 'science-release.json'
    effective = science_config.effective(directory)
    current = (json.dumps({key: effective[key] for key in ('SchemaVersion', 'Channels', 'ScientificPackages')},
                          indent=2, ensure_ascii=False) + '\n').encode()
    if not snapshot.is_file() or safety.read_regular(snapshot)[0] != current:
        atomic_bytes(snapshot, current, 0o600)
    wrapper = (Path(directory) / 'spyder-launcher.sh').read_text().replace('@ROOT@', shlex.quote(str(root))).replace('@MM@', shlex.quote(str(mm))).replace('@ROOT_ID@', root_id).encode()
    if not launcher.is_file() or safety.read_regular(launcher)[::2] != (wrapper, 0o755):
        atomic_bytes(launcher, wrapper, 0o755)
    content = ('[Desktop Entry]\nVersion=1.0\nType=Application\nName=Scientific Python - Spyder\nComment=Spyder IDE in the science environment\n'
               'Exec=' + desktop_exec(launcher) + '\nTerminal=false\nCategories=Development;IDE;Science;\nStartupNotify=true\n'
               'Keywords=Python;Spyder;Science;IPython;\nIcon=applications-development\nX-Scientific-Python-Managed=true\n'
               'X-Scientific-Python-Root-Id=' + root_id + '\nX-Scientific-Python-Root=' + str(root).replace('\\', '\\\\') + '\n')
    desktop_tools.write_entry(desktop, content.encode(), 0o644, atomic_bytes)
    if desktop_shortcut: desktop_tools.write_entry(desktop_shortcut, content.encode(), 0o755, atomic_bytes)
    if not prefix.exists(): return desktop
    for hook, content in hooks:
        if not hook.is_file() or safety.read_regular(hook)[::2] != (content, 0o644):
            atomic_bytes(hook, content, 0o644)
    for active, group in [(True, 'activate.d'), (False, 'deactivate.d')]:
        target = prefix / 'etc/conda' / group / 'scientific-python-usage.sh'
        safety.plain_path(target, missing=True)
        if target.exists() and not safety.read_regular(target)[0].startswith(b'# Scientific Python science activation tracking'):
            raise InstallError('Foreign activation tracking hook is preserved.')
        atomic_bytes(target, processes.hook_text(prefix, support, active).encode(), 0o644)
    return desktop

def cuda_host_hook(prefix, active):
    compiler = shlex.quote(str(prefix / 'bin/x86_64-conda-linux-gnu-c++'))
    header = '# Scientific Python managed CUDA host compiler\n'
    if active:
        metadata = shlex.quote(str(prefix / 'conda-meta'))
        return header + f"""
if [[ ! -v NVCC_CCBIN && -x {compiler} ]] && compgen -G {metadata}'/cuda-version-12.9-*.json' >/dev/null; then
    export NVCC_CCBIN={compiler}
    export _SCIENCE_CUDA_HOST_MANAGED={compiler}
fi
"""
    return header + f"""
if [[ ${{_SCIENCE_CUDA_HOST_MANAGED-}} == {compiler} ]]; then
    if [[ ${{NVCC_CCBIN-}} == {compiler} ]]; then unset NVCC_CCBIN; fi
    unset _SCIENCE_CUDA_HOST_MANAGED
fi
"""


def verify_bundle(directory=BUNDLE):
    try: return science_integrity.verify(directory)
    except (ValueError, OSError) as exc: raise InstallError(str(exc)) from exc


def diagnostics(root, output=None, deep=False, *, inventory=None):
    root = Path(root)
    prefix = root / 'envs/science'
    if deep:
        integrity = record_check.scan(prefix, deep=True)
    else:
        try:
            if inventory is None:
                inventory = records(prefix)
            integrity = {'status': 'PASS' if inventory else 'FAIL', 'record_count': len(inventory), 'deep': False,
                         'packages': [public_record(record) for record in inventory.values()]}
        except (OSError, ValueError, InstallError):
            inventory = {}
            integrity = {'status': 'FAIL', 'record_count': 0, 'deep': False, 'reason': 'unreadable_package_metadata'}
    report = {'schema': 5, 'collection_status': 'SUCCESS', 'platform': sys.platform,
              'environment_present': prefix.is_dir(), 'integrity': integrity,
              'transaction': transaction_state(root, inventory=inventory), 'legacy_recovery': legacy_inventory(root),
              'cuda_fallback': cuda_solver.status(root, safety, conda_bridge.TOOL_REQUESTS)}
    if integrity['status'] == 'PASS':
        try:
            require_installed_requests({r['name']: r for r in integrity['packages']}, release())
            report['v4_package_policy'] = {'status': 'PASS'}
        except (InstallError, ValueError, KeyError):
            report['v4_package_policy'] = {'status': 'FAIL'}
    else:
        report['v4_package_policy'] = {'status': 'UNVERIFIED'}
    # Preserve the last recorded runtime outcome without publishing raw logs or paths.
    try:
        runtime = record_check.read_object(root / 'science-runtime.json')
        allowed = ('PASS', 'FAIL', 'SKIP', 'PENDING', 'BLOCKED')
        report['last_runtime'] = {name: row['status'] for name, row in runtime.get('checks', {}).items()
            if name in ('identity', 'packages', 'reporting', 'video_capabilities', 'videos', 'kernel',
                        'gui', 'spyder_startup', 'fontconfig_validation') and
            isinstance(row, dict) and row.get('status') in allowed}
    except (OSError, ValueError, AttributeError, RecursionError):
        report['last_runtime'] = {}
    # Preserve only safe numeric counts from an older audit file.
    plan = root / '.science-update-plan.json'
    if plan.is_file():
        try:
            counts = record_check.read_object(plan).get('counts')
            report['approved_plan_counts'] = {k: counts[k] for k in
                ('install', 'upgrade', 'downgrade', 'rebuild', 'remove', 'download_bytes')
                if isinstance(counts, dict) and type(counts.get(k)) is int}
        except (OSError, ValueError, RecursionError):
            report['approved_plan_readable'] = False
    if output is not None:
        write_json(output, report)
    return report


def mark_complete(root, config, home=None, mm=None, mode=None, micromamba_version=None):
    root = guard_root(root, home, existing=True)
    if not owned_science(root):
        raise InstallError('Environment ownership could not be verified during finalization.')
    installed = records(root / 'envs/science')
    content = (MARKER + '\ninstaller_version=' + config['InstallerVersion'] +
               '\nmicromamba_version=' + (micromamba_version or read_state(root).get('micromamba_version', 'unknown')) + '\npython_spec=' + config['Python'] +
               '\nspyder_spec=' + config['Spyder'] + '\nstatus=complete\nlayout=selected\nroot=' + str(root) +
               '\nscience=' + str(root / 'envs/science') + '\n')
    previous = read_state(root)
    mode = previous.get('mode', mode or 'Recommended')
    content += 'mode=' + mode.lower() + '\nroot_owned=' + previous.get('root_owned', 'true' if mode.lower() != 'existing' else 'false') + '\n'
    content += 'micromamba_exe=' + str(mm or root / 'bin/micromamba') + '\n'
    write_json(root / 'envs/science/.science-owner.json', {'managed_by': 'scientific-python-ubuntu', 'root': str(root)})
    content += 'release_fingerprint=' + fingerprint(config) + '\npackage_fingerprint=' + package_fingerprint(installed) + '\n'
    atomic_bytes(root / '.scientific-python-installer-state', content.encode(), 0o600)


def launcher_removal_plan(root, home=None):
    home = Path(home) if home is not None else Path.home()
    root = Path(root)
    safety.plain_path(home)
    safety.plain_path(root, missing=True)
    standard = {root / 'bin/science-spyder', home / '.local/bin/science-spyder',
                home / '.local/share/applications/scientific-python-spyder.desktop'}
    paths = set(standard)
    manifest = root / '.science-launchers.json'
    if os.path.lexists(manifest):
        value = safety.json_regular(manifest)
        if not isinstance(value.get('paths'), list) or not all(isinstance(item, str) for item in value['paths']):
            raise InstallError('Invalid launcher manifest; nothing was removed.')
        for item in value['paths']:
            target = Path(item)
            if target not in standard:
                if target.name != 'scientific-python-spyder.desktop' or not target.is_absolute():
                    raise InstallError('Launcher manifest escapes the known launcher locations.')
                if not shutil.which('xdg-user-dir'):
                    raise InstallError('Desktop shortcut location cannot be confirmed.')
                env = os.environ.copy(); env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'))
                result = run_process(['xdg-user-dir', 'DESKTOP'], env=env, timeout=10)
                desktop = Path(result.stdout.strip())
                if result.returncode or desktop == home or not desktop.is_absolute() or target.parent != desktop:
                    raise InstallError('Desktop shortcut is outside the current XDG desktop directory.')
            paths.add(target)
    plans = []
    root_id = fingerprint(str(root))
    state = read_state(root) if root.exists() else {}
    legacy = state.get('managed_by') == 'scientific-python-ubuntu' and root == home / 'micromamba'
    for target in sorted(paths):
        safety.plain_path(target, missing=True)
        if not target.exists(): continue
        content = safety.read_regular(target)[0]
        lines = content.splitlines()
        wrapper = b'# Scientific Python managed Spyder launcher' in lines
        desktop = b'X-Scientific-Python-Managed=true' in lines
        identified = ((('# Scientific-Python-Root-Id: ' + root_id).encode() in lines and wrapper) or
                      (('X-Scientific-Python-Root-Id=' + root_id).encode() in lines and desktop))
        legacy_identified = legacy and ((target == root / 'bin/science-spyder' and wrapper and b'ROOT="$HOME/micromamba"' in lines) or
            (desktop and ('Exec=' + desktop_exec(root / 'bin/science-spyder')).encode() in lines))
        if identified or legacy_identified: plans.append(safety.file_plan(target))
    return plans


def clean_launchers(root, home=None):
    plans = launcher_removal_plan(root, home)
    for plan in plans: safety.check_file(plan)
    for plan in plans: safety.unlink_file(plan)

def using_science(prefix):
    return processes.inspect(prefix)['status'] == 'BLOCKED'


def removal_ownership(root):
    root = Path(root)
    guard_science(root)
    receipt = root / '.science-env-owner.json'
    if os.path.lexists(receipt) and ownership_json(receipt).get('phase') == 'migration':
        raise InstallError('A migration receipt allows update only. Complete the verified update before using removal.')
    if (root / 'envs/science').exists():
        return True
    return owned_science(root)


REMOVAL_STAGES = ('Checking removal targets', 'Checking active processes', 'Removing science environment',
                  'Removing owned launchers', 'Verifying preservation')
REMOVAL_HEARTBEAT_SECONDS = 5


@contextlib.contextmanager
def activity(label):
    start = time.monotonic()
    stopped = threading.Event()

    def heartbeat():
        while not stopped.wait(REMOVAL_HEARTBEAT_SECONDS):
            print('{}  Still working... {:.0f} s elapsed'.format(label, time.monotonic() - start), flush=True)

    print(label + '  RUNNING', flush=True)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    outcome = {'status': 'PASS'}
    try:
        yield outcome
    except (UsageBlocked, OperationBlocked):
        outcome['status'] = 'BLOCKED'
        raise
    except BaseException:
        outcome['status'] = 'FAIL'
        raise
    finally:
        stopped.set()
        thread.join()
        print('{}  {} ({:.0f} s elapsed)'.format(label, outcome['status'], time.monotonic() - start), flush=True)


def removal_stage(number):
    return activity('[{}/{}] {}'.format(number, len(REMOVAL_STAGES), REMOVAL_STAGES[number - 1]))


def remove_science(root, home=None, runner=run_process, busy=using_science, mm=None):
    home = Path(home) if home is not None else Path.home()
    root = Path(root)
    with contextlib.ExitStack() as lock:
        with removal_stage(1):
            safety.plain_path(root, missing=True)
            if not root.exists(): return {'status': 'PASS', 'science_removed': True, 'reason': 'Selected root is already absent.'}
            guard_root(root, home, existing=True)
            prefix = root / 'envs/science'
            lock.enter_context(locked(root))
            guard_root(root, home, existing=True)
            removal_ownership(root)
            if busy(prefix): raise_busy(prefix, 'removed')
            mm = Path(mm) if mm else Path(read_state(root).get('micromamba_exe', str(root / 'bin/micromamba')))
            preserved = lifecycle.preservation(root, home, mm)
            tree = safety.tree_plan(prefix) if prefix.exists() else None
            registry = safety.registry_plan(home, prefix)
            launchers = launcher_removal_plan(root, home)
            receipt = root / '.science-env-owner.json'
            receipt_plan = safety.file_plan(receipt) if receipt.exists() else None
            fallback_plan = cuda_solver.removal_plan(root, safety)
            # Validate every target before the first deletion. No Micromamba command,
            # uninstall hook, package-cache cleanup or Bash edit is executed here.
            safety.check_registry(registry)
            for plan in launchers + ([receipt_plan] if receipt_plan else []): safety.check_file(plan)
            guard_root(root, home, existing=True)
        with removal_stage(2):
            if busy(prefix): raise_busy(prefix, 'removed')
        expected_registry = registry['new'] if registry else b''
        registry_path = Path(registry['path']) if registry else home / '.conda/environments.txt'
        try:
            with removal_stage(3):
                if tree: safety.remove_tree(tree)
                if fallback_plan: safety.remove_tree(fallback_plan)
                safety.write_registry(registry)
            with removal_stage(4):
                for plan in launchers: safety.unlink_file(plan)
                if receipt_plan: safety.unlink_file(receipt_plan)
        except (OSError, InstallError, KeyboardInterrupt) as error:
            try:
                failed = lifecycle.verify(root, home, mm, preserved, [item['path'] for item in launchers], expected_registry, registry_path, runner, isolated_env(root, mm))
            except (OSError, ValueError, subprocess.SubprocessError) as verification_error:
                failed = {'remaining_targets': [str(prefix)] if prefix.exists() else [], 'verification_error': str(verification_error)}
            failed.update(status='FAIL', changes_may_have_started=True, error_type=type(error).__name__, error=str(error), instruction='Removal may be partial. Do not use the remaining science prefix. Review remaining_targets; retry only if ownership checks permit. Never remove the root/cache or change other environments to work around this error.')
            write_json(root / 'science-removal.json', failed)
            error.removal_report = failed
            raise
        with removal_stage(5) as outcome:
            report = lifecycle.verify(root, home, mm, preserved, [item['path'] for item in launchers], expected_registry, registry_path, runner, isolated_env(root, mm))
            report['cuda_fallback_removed'] = not os.path.lexists(cuda_solver.directory(root))
            write_json(root / 'science-removal.json', report)
            outcome['status'] = report['status']
    if report['status'] == 'PASS':
        print('Science removal PASS. Owned launchers and registration are gone; the shared cache and other environments were preserved.')
    else:
        print('Science removal INCOMPLETE. Review ' + str(root / 'science-removal.json') + '. No complete SUCCESS is claimed.')
    return report

def prepare_settings(root, home=None):
    home = Path(home) if home is not None else Path.home()
    root = Path(root)
    target = safety.settings_directory(root, home)
    safety.plain_path(target, missing=True)
    if target.exists():
        owner = safety.json_regular(target / '.science-settings-owner.json')
        if owner != safety.settings_owner(root):
            raise InstallError('A foreign Spyder settings directory will not be modified.')
    else:
        target.mkdir(parents=True)
        write_json(target / '.science-settings-owner.json', safety.settings_owner(root))
    return target


def remove_settings(home=None, root=None):
    home = Path(home) if home is not None else Path.home()
    if root is None:
        raise InstallError('Choose the installation root before removing its Spyder settings.')
    plan = safety.settings_plan(Path(root), home)
    if plan: safety.remove_tree(plan)
    print("Removed only this installation's owned Spyder settings. Shared/legacy Spyder profiles were preserved.")

def root_removal_plan(root, home=None, runner=run_process):
    home = Path(home) if home is not None else Path.home()
    root = guard_root(root, home, existing=True)
    state = read_state(root)
    if state.get('managed_by') != 'scientific-python-ubuntu':
        raise InstallError('Micromamba is not installer-managed; it is preserved.')
    if state.get('mode') == 'existing' or state.get('root_owned') == 'false':
        raise InstallError('Existing Micromamba installations can never be removed.')
    origin_path = root / '.science-root-owner.json'
    origin = safety.json_regular(origin_path)
    origin_plan = safety.file_plan(origin_path)
    mm = root / 'bin/micromamba'
    if origin.get('managed_by') != 'scientific-python-ubuntu' or origin.get('scope') != 'micromamba-binary' or origin.get('root') != str(root) or origin.get('executable') != str(mm):
        raise InstallError('Micromamba ownership/original installation cannot be confirmed.')
    if origin.get('created_root_identity') is not None:
        info = root.stat()
        if origin['created_root_identity'] != [info.st_dev, info.st_ino]:
            raise InstallError('Micromamba directory identity disagrees with its installer receipt.')
    binary = safety.file_plan(mm)
    if binary['sha256'] != origin.get('sha256'):
        raise InstallError('Micromamba was changed outside this installer; it is preserved.')
    if using_science(root): raise InstallError('Processes still use this installation.')
    registry = safety.root_inventory(root, home, mm, runner)
    if read_state(root) != state: raise InstallError('Installation ownership changed during inventory; removal refused.')
    safety.check_file(origin_plan)
    safety.check_file(binary)
    return binary, registry


def remove_root(root, home=None, runner=run_process, *, approved=None):
    home = Path(home) if home is not None else Path.home()
    root = Path(root)
    safety.plain_path(root, missing=True)
    if not root.exists() and approved is None: return
    guard_root(root, home, existing=True)
    with locked(root):
        binary, registry = root_removal_plan(root, home, runner)
        if approved is not None and binary != approved:
            raise InstallError('The selected Micromamba executable changed during confirmation.')
        safety.check_registry(registry)
        if using_science(root): raise InstallError('A process began using this Micromamba installation; removal refused.')
        if any((root / 'envs').iterdir()): raise InstallError('An environment appeared during review; removal refused.')
        fallback = cuda_solver.removal_plan(root, safety)
        if fallback:
            safety.remove_tree(fallback)
        safety.unlink_file(binary)
        bashrc = home / '.bashrc'
        if bashrc.is_file() and not bashrc.is_symlink():
            block = strip_blocks(bashrc.read_bytes(), PATH_BEGIN, PATH_END)
            if shlex.quote(str(root / 'bin')).encode() in bashrc.read_bytes().replace(block, b'', 1):
                profile(root, home)
    print('The Micromamba executable was removed.')

DEDICATED_ROOT_RECEIPT = '.science-dedicated-root.json'
def dedicated_tree(root):
    envs = root / 'envs'
    prefixes = tuple(sorted(path for path in envs.iterdir()
                            if not path.is_symlink() and (path / 'conda-meta/history').is_file())) if envs.is_dir() else ()
    return safety.tree_plan(root, dedicated=True, prefixes=prefixes)


def total_removal_plan(root, home, inventory):
    root = guard_root(root, home, existing=True)
    home = Path(home)
    protected = tuple(map(Path, ('/bin', '/boot', '/dev', '/etc', '/lib', '/lib64', '/proc',
                                 '/run', '/sbin', '/sys', '/usr')))
    if (home.is_relative_to(root) or BUNDLE.is_relative_to(root)
            or any(root.is_relative_to(path) for path in protected)):
        raise InstallError('Unsafe root: select a dedicated Micromamba directory outside system and installer paths.')
    origin_path = root / '.science-root-owner.json'
    origin = safety.json_regular(origin_path) if os.path.lexists(origin_path) else None
    binary = root / 'bin/micromamba'
    digest = hashlib.sha256(safety.read_regular(binary)[0]).hexdigest()
    if digest not in {release()['MicromambaExeSha256'], *LEGACY_V3_BINARY_HASHES}:
        raise InstallError('The selected root has no verified, independently fingerprinted executable.')
    if origin is not None and (origin.get('scope') != 'micromamba-binary' or origin.get('managed_by') != safety.PRODUCT
            or origin.get('root') != str(root) or origin.get('executable') != str(binary)
            or digest != origin.get('sha256')):
        raise InstallError('The executable disagrees with its installer ownership receipt.')
    if origin and origin.get('created_root_identity') is not None:
        info = root.stat()
        if origin['created_root_identity'] != [info.st_dev, info.st_ino]:
            raise InstallError('Selected root identity disagrees with its creation receipt.')
    configs = safety.config_sources(root, home)
    def channels_only(path):
        path = Path(path)
        if not path.is_file() or path.stat().st_size > 32768:
            return False
        lines = [line for line in safety.read_regular(path)[0].decode().splitlines() if not re.fullmatch(r'\s*(#.*)?', line)]
        return bool(lines and lines[0] == 'channels:' and all(re.fullmatch(r'\s+-\s+[A-Za-z0-9_.-]+\s*', line) for line in lines[1:]))
    if (inventory.get('unknown') or inventory.get('external_cache_settings') or any(not channels_only(path) for path in configs)
            or any(os.environ.get(key) for key in ('CONDA_ENVS_PATH', 'CONDA_ENVS_DIRS', 'MAMBA_ENVS_DIRS'))):
        raise InstallError('Unknown inventory, external cache or custom Conda/Mamba settings prevent proving an exclusive root.')
    for name, row in inventory['details'].items():
        other = Path(name)
        if other != root and (other.is_relative_to(root) or root.is_relative_to(other)):
            raise InstallError('Another detected root overlaps the selected root: ' + name)
        if other != root and other.exists() and ((other / 'pkgs').is_symlink() or any(
            not channels_only(path) for path in safety.config_sources(other, home)
        )):
            raise InstallError('Another detected root has unknown contents or settings; cache isolation cannot be established: ' + name)
    if not Path('/proc/self').is_dir():
        raise InstallError('Process inventory is unavailable.')
    if using_science(root) or using_science(root / 'envs/science') or (
        os.environ.get('CONDA_PREFIX') and Path(os.environ['CONDA_PREFIX']).is_relative_to(root)
    ):
        raise InstallError('A process or the calling shell uses the selected root. Start a clean terminal after closing all users.')
    tree = dedicated_tree(root)
    for prefix in tree['prefixes']:
        if using_science(prefix):
            raise InstallError('An active process uses ' + str(prefix))
    if not (origin or tree['prefixes'] or (root / 'conda-meta/history').is_file() or (root / 'pkgs').is_dir()):
        raise InstallError('The executable is recognized, but this directory has no Micromamba root layout.')
    if os.path.lexists(root / DEDICATED_ROOT_RECEIPT):
        receipt = safety.json_regular(root / DEDICATED_ROOT_RECEIPT)
        if any(receipt.get(k) != v for k, v in {'managed_by': safety.PRODUCT, 'scope': 'dedicated-root',
               'root': str(root), 'identity': list(tree['identity'])}.items()):
            raise InstallError('The recorded dedicated root identity does not match.')
    registry = safety.registry_plan(home)
    if registry:
        if any(path != root and root.is_relative_to(path) for path in registry['paths']):
            raise InstallError('An external registered environment contains the selected root.')
        included = {str(path) for path in registry['paths'] if path.is_relative_to(root)}
        registry['new'] = b''.join(line for line in registry['original'].splitlines(keepends=True)
                                   if os.fsdecode(line.rstrip(b'\r\n')) not in included)
    return {'tree': tree, 'registry': registry}


def apply_total_removal(root, home, approved, inventory):
    lock_name = LOCK_NAME
    # A standalone Micromamba root has no installer lock until Apply.
    # Compare before creating it and exclude only that one creation afterward.
    if total_removal_plan(root, home, inventory()) != approved:
        raise InstallError('Deletion plan changed after approval; no targets removed.')
    lock_expected = lock_name in approved['tree']['entries']
    with locked(root) as migrated:
        current = total_removal_plan(root, home, inventory())
        compared_entries = dict(current['tree']['entries'])
        if not lock_expected:
            compared_entries.pop(lock_name, None)
        elif migrated:
            before, after = approved['tree']['entries'][lock_name], compared_entries.get(lock_name)
            if (after and before[:2] == after[:2] and before[3:] == after[3:]
                    and stat.S_IMODE(before[2]) == 0o664 and stat.S_IMODE(after[2]) == 0o600):
                compared_entries[lock_name] = before
        comparison = {**current, 'tree': {**current['tree'], 'entries': compared_entries}}
        if comparison != approved:
            raise InstallError('Deletion plan changed after approval; no targets removed.')
        completed = []
        remaining = [str(root)]
        if current['registry'] and current['registry']['new'] != current['registry']['original']:
            remaining.append('selected entries in ' + current['registry']['path'])
        try:
            safety.check_registry(current['registry'])
            safety.remove_tree(current['tree'])
            completed.append(remaining.pop(0))
            if remaining:
                safety.write_registry(current['registry'])
                completed.append(remaining.pop(0))
        except (OSError, safety.SafetyError, KeyboardInterrupt) as exc:
            raise InstallError(json.dumps({'status': 'PARTIAL_OR_BLOCKED', 'root': str(root), 'completed': completed,
                'remaining_or_incomplete': remaining, 'preserved': 'Other roots, external environments/caches, settings and user package configuration',
                'reason': str(exc), 'recovery': 'Inspect the remaining paths and backup before retrying; no rollback was attempted.'}, indent=2)) from exc
        return completed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['config', 'release-version', 'spyder-profile', 'guard-platform', 'bootstrap', 'sync', 'profile', 'artifacts', 'guard-root', 'guard-remove', 'diagnostics', 'verify-bundle', 'state', 'remove-science', 'remove-root', 'remove-settings', 'clean-launchers'])
    parser.add_argument('--root', type=Path, default=Path.home() / 'micromamba')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--remove', action='store_true')
    parser.add_argument('--allow-new', action='store_true')
    args = parser.parse_args()
    if args.action == 'spyder-profile':
        print(prepare_spyder_profile(args.root)); return 0
    if args.action == 'release-version':
        print(science_config.read_json(BUNDLE / 'science-installer-release.json')['InstallerVersion'])
        return 0
    config = release()
    if args.action == 'config':
        print('\t'.join(config[k] for k in ['InstallerVersion', 'MicromambaVersion', 'Python', 'Spyder']))
        return 0
    if args.action == 'verify-bundle':
        verify_bundle(); return 0
    if args.action == 'diagnostics':
        diagnostics(args.root, args.output or args.root / 'science-diagnostics.json'); return 0
    platform_guard()
    if args.action == 'guard-platform':
        return 0
    if args.action in ['bootstrap', 'sync']:
        science_config.initialize(BUNDLE, root=args.root)
        config = release()
        science_config.require_workflow(config)
    if args.action == 'bootstrap':
        bootstrap(args.root, config)
    elif args.action == 'sync':
        sync(args.root, config)
    elif args.action == 'profile':
        profile(args.root, remove=args.remove)
    elif args.action == 'artifacts':
        artifacts(args.root)
    elif args.action == 'state':
        mark_complete(args.root, config)
    elif args.action == 'remove-science':
        report = remove_science(args.root)
        return 0 if report and report.get('status') == 'PASS' else 1
    elif args.action == 'remove-root':
        remove_root(args.root)
    elif args.action == 'remove-settings':
        remove_settings(root=args.root)
    elif args.action == 'clean-launchers':
        clean_launchers(args.root)
    else:
        guard_root(args.root, allow_new=args.allow_new)
        if args.action == 'guard-remove':
            root_removal_plan(args.root)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (InstallError, OSError, ValueError, configparser.Error, subprocess.SubprocessError, tarfile.TarError) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr)
        sys.exit(1)
