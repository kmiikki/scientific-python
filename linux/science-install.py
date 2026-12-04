#!/usr/bin/python3 -EsB
"""Scientific Python installer with approved user-local maintenance."""
import argparse
import configparser
import datetime
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

BUNDLE = Path(__file__).resolve().parent
_integrity_spec = importlib.util.spec_from_file_location('science_install_integrity', BUNDLE / 'science_integrity.py')
science_integrity = importlib.util.module_from_spec(_integrity_spec)
_integrity_spec.loader.exec_module(science_integrity)
try:
    science_integrity.verify(BUNDLE)
except (ValueError, OSError) as exc:
    raise SystemExit('ERROR: ' + str(exc)) from None
spec = importlib.util.spec_from_file_location('science_manager', BUNDLE / 'science-manager.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
LABELS = ['Checking operating system', 'Selecting Micromamba root', 'Checking Micromamba',
          'Reviewing and applying packages', 'Installing Spyder launchers', 'Checking the runtime']


def step(number, status):
    print('[{}/{}] {:32} {}'.format(number, len(LABELS), LABELS[number - 1], status), flush=True)


def print_installer_heading(version):
    heading = f'Scientific Python {version} (Ubuntu LTS)'
    print(f'\n{heading}\n' + '=' * len(heading) + '\n')


def report_preflight(error, action, home=None, output=None, *, before_changes=True):
    """Show local details and keep them separate from shareable Diagnostics."""
    heading = f'{action} BLOCKED'
    issues = error.issues
    if output is None:
        logs = (home or Path.home()) / '.local/state/scientific-python/logs'
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        output = logs / (stamp + '.preflight.json')
    report = {'operation': action, 'status': 'BLOCKED', 'issues': issues}
    if before_changes:
        report.update(package_transaction='NOT STARTED', existing_environment='PRESERVED')
    print(f'\n{heading}\n' + '=' * 60, file=sys.stderr)
    print(f'\nBlocking issues: {len(issues)}', file=sys.stderr)
    for index, issue in enumerate(issues, 1):
        print(f"\n[{index}/{len(issues)}] {issue['purpose']}\n" + '-' * 60, file=sys.stderr)
        print(f"Path:\n  {issue['path']}\n\nProblem:\n  {issue['problem']}", file=sys.stderr)
        information = (('Current owner', 'owner'), ('Current permissions', 'permissions'),
                       ('Expected owner', 'expected_owner'), ('Expected permissions', 'expected_permissions'))
        for label, key in information:
            if issue[key] is not None:
                print(f'{label:<22} {issue[key]}', file=sys.stderr)
        repair = 'Attempted; review the reported change.' if issue['modified'] else 'No change made.'
        print(f"\nAutomatic repair: {repair}\n  {issue['repair_reason']}\n"
              f"\nRequired action:\n  {issue['action']}\n"
              f"\nFile modified: {'Yes' if issue['modified'] else 'No'}", file=sys.stderr)
    print('\n' + '=' * 60, file=sys.stderr)
    if before_changes:
        print('Package transaction: NOT STARTED\nExisting environment: PRESERVED', file=sys.stderr)
    try:
        m.safety.plain_path(output, missing=True)
        m.write_json(output, report)
        print(f'\nLocal diagnostic report:\n  {output}', file=sys.stderr)
    except (m.InstallError, OSError) as save_error:
        print(f'\nCould not save the local diagnostic report: {save_error}', file=sys.stderr)
    print('=' * 60 + '\n', file=sys.stderr, flush=True)


def ask(prompt, default=None, reader=input):
    answer = reader(prompt).strip()
    return answer if answer else default


def index_file(home):
    return Path(home) / '.local/state/scientific-python/installations.json'


def read_index(home):
    path = index_file(home)
    m.safety.plain_path(path, missing=True)
    if not path.exists(): return []
    if not path.is_file() or path.stat().st_size > 256 * 1024: raise m.InstallError('Installation index is not a bounded regular file.')
    value = json.loads(path.read_text())
    if not isinstance(value, list) or not all(isinstance(item, str) and Path(item).is_absolute() for item in value): raise m.InstallError('Invalid installation index.')
    return value


def expand_path(value, home):
    if value == '~': value = str(home)
    elif value.startswith('~/'): value = str(home / value[2:])
    path = Path(value)
    if not path.is_absolute(): raise m.InstallError('Please enter an absolute path or ~/path.')
    return path


def detect(home=None, env=None, runner=m.run_process):
    home = Path(home) if home is not None else Path.home()
    env = os.environ if env is None else env
    roots = {}; executables = []; unverified = []; matched = {}
    policy = m.science_config.read_json(BUNDLE / 'science-installer-release.json')
    allowed_hashes = {policy['MicromambaExeSha256'], *m.LEGACY_V3_BINARY_HASHES}
    def root(value, source):
        if not value: return
        path = Path(value)
        if path.is_absolute() and '..' not in path.parts and len(roots) < 64:
            sources = roots.setdefault(str(path), [])
            if source not in sources:
                sources.append(source)
    def exe(value):
        if not value or len(executables) + len(unverified) >= 32:
            return
        path = Path(value)
        if str(path) in executables or str(path) in unverified:
            return
        try:
            m.safety.plain_path(path)
            info = path.lstat()
            if not path.is_file() or info.st_size > 100 * 1024 * 1024 or info.st_mode & 0o022 or not os.access(path, os.X_OK):
                raise ValueError('Untrusted executable file')
            if hashlib.sha256(m.safety.read_regular(path)[0]).hexdigest() not in allowed_hashes:
                raise ValueError('Unknown executable fingerprint')
        except (OSError, ValueError, m.safety.SafetyError):
            unverified.append(str(path))
            return
        executables.append(str(path))
    root(env.get('MAMBA_ROOT_PREFIX'), 'MAMBA_ROOT_PREFIX')
    if env.get('CONDA_PREFIX'):
        prefix = Path(env['CONDA_PREFIX'])
        if prefix.parent.name == 'envs':
            root(str(prefix.parent.parent), 'active Conda prefix')
    exe(env.get('MAMBA_EXE'))
    exe(shutil.which('micromamba', path=env.get('PATH', '')))
    bashrc = home / '.bashrc'
    try:
        m.safety.plain_path(bashrc)
        text = bashrc.read_text(errors='replace') if bashrc.is_file() and bashrc.stat().st_size <= 256 * 1024 else ''
    except (m.safety.SafetyError, OSError):
        text = ''
    # Inspect literal assignments without sourcing arbitrary user shell code.
    for name, value in re.findall(r'''(?:export\s+)?(MAMBA_ROOT_PREFIX|MAMBA_EXE)\s*=\s*['"]?([^'";\n]+)''', text):
        value = value.strip().replace('${HOME}', str(home)).replace('$HOME', str(home))
        if '$' in value or '`' in value: continue
        if name == 'MAMBA_EXE': exe(value)
        else: root(value, 'Bash activation')
    external = []; unknown = []
    try:
        registry_path = home / '.conda/environments.txt'
        m.safety.plain_path(registry_path, missing=True)
        if registry_path.exists() and registry_path.stat().st_size > 256 * 1024:
            raise ValueError('Environment registry exceeds the inventory bound')
        registered = (m.safety.registry_plan(home) or {'paths': []})['paths']
    except (m.safety.SafetyError, OSError, ValueError) as error:
        registered = []; unknown.append('Environment registry: ' + str(error))
    try:
        indices = read_index(home)
    except (m.safety.SafetyError, m.InstallError, OSError, ValueError) as error:
        indices = []; unknown.append('Installation index: ' + str(error))
    known = {home / 'micromamba', home / '.local/share/mamba', *map(Path, roots), *map(Path, indices[:32])}
    for prefix in registered[:128]:
        parent = prefix.parent.parent
        if prefix.parent.name == 'envs' and (parent in known or (parent / 'bin/micromamba').is_file()):
            root(str(parent), 'environment registry')
        elif prefix not in known:
            external.append(str(prefix))
    if len(registered) > 128:
        unknown.append('Additional registry entries were not enumerated')
    for path in dict.fromkeys([*map(Path, roots), home / 'micromamba', home / '.local/share/mamba', *map(Path, indices[:32])]):
        try:
            m.safety.plain_path(path)
            if not path.is_dir():
                continue
            root(str(path), 'existing directory')
            binary = path / 'bin/micromamba'
            if os.path.lexists(binary):
                exe(binary)
                if str(binary) in executables:
                    matched.setdefault(str(path), []).append(str(binary))
        except (m.safety.SafetyError, OSError):
            continue
    # Probe only a fingerprinted active/known executable; HOME and config are isolated.
    if (home / '.local/bin/micromamba').exists():
        exe(home / '.local/bin/micromamba')
    for binary in executables:
        try:
            with tempfile.TemporaryDirectory(prefix='science-inventory-') as temp:
                probe = dict(PATH=os.defpath, HOME=temp, XDG_CONFIG_HOME=temp, XDG_CACHE_HOME=temp, XDG_DATA_HOME=temp, LC_ALL='C')
                active = env.get('MAMBA_ROOT_PREFIX')
                # Isolate even the root; report associations from corroborated local evidence.
                result = runner([binary, 'info', '--json', '--no-rc', '-r', temp], env=probe, timeout=15)
                value = json.loads(result.stdout) if result.returncode == 0 else {}
                if value.get('base environment') == temp and binary == env.get('MAMBA_EXE') and active in roots:
                    matched.setdefault(active, [])
                    if binary not in matched[active]:
                        matched[active].append(binary)
                    root(active, 'micromamba info: ' + binary)
        except (OSError, ValueError, subprocess.SubprocessError):
            continue
    details = {}
    for name in roots:
        path = Path(name)
        row = {'executables': matched.get(name, []), 'environments': [], 'unknown': [], 'ownership': 'unverified'}
        try:
            m.safety.plain_path(path)
            if not path.is_dir():
                raise ValueError('Root is not a directory')
            row['environments'] = ['base'] if (path / 'conda-meta/history').is_file() else []
            children = m.safety.plain_path(path / 'envs', missing=True)
            if children.is_dir():
                with os.scandir(children) as scan:
                    for i, item in enumerate(scan):
                        if i == 128:
                            row['unknown'].append('Additional envs entries were not enumerated'); break
                        if item.is_dir(follow_symlinks=False) and not (Path(item.path) / 'conda-meta').is_symlink() and (Path(item.path) / 'conda-meta/history').is_file():
                            row['environments'].append(item.name)
                        else:
                            row['unknown'].append(item.name)
            if 'science' in row['environments'] and m.owned_science(path):
                row['ownership'] = 'verified Science environment'
        except (m.safety.SafetyError, m.InstallError, OSError, ValueError) as error:
            row['unknown'].append(str(error))
        details[name] = row
    return {'roots': roots, 'executables': executables, 'unverified_executables': unverified, 'details': details,
            'registered_external': [value for value in external if value not in roots], 'unknown': unknown,
            'external_cache_settings': [name for name in ('CONDA_PKGS_DIRS', 'MAMBA_PKGS_DIRS', 'CONDARC', 'MAMBARC') if env.get(name)],
            'bash_activation': 'mamba initialize' in text or 'shell hook' in text,
            'prior': [name for name, row in details.items() if 'science' in row['environments']]}


def verified_existing_binary(home, root, detection, config):
    """Verify the active choice using the V4-r5 ownership receipt for its location."""
    active = os.environ.get('MAMBA_EXE', '')
    binary = Path(active)
    if active not in detection['executables']:
        raise m.InstallError('The active MAMBA_EXE is missing or differs from the detected executable paths.')
    if binary == home / '.local/bin/micromamba':
        receipt = home / '.local/share/scientific-python/micromamba-owner.json'
    elif binary == root / 'bin/micromamba':
        receipt = root / '.science-root-owner.json'
    else:
        raise m.InstallError('The active executable has no supported installer ownership receipt.')
    for path in (receipt, binary):
        m.safety.plain_path(path)
        info = path.stat()
        if not path.is_file() or info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise m.InstallError('Ownership or write permissions are ambiguous: ' + str(path))
    owner = m.safety.json_regular(receipt)
    expected = {'managed_by': m.safety.PRODUCT, 'root': str(root), 'executable': active,
                'sha256': config['MicromambaExeSha256']}
    if receipt.parent == root:
        expected['scope'] = 'micromamba-binary'
    if any(owner.get(key) != value for key, value in expected.items()):
        raise m.InstallError('Executable ownership receipt differs from the selected root or release.')
    if hashlib.sha256(m.safety.read_regular(binary)[0]).hexdigest() != expected['sha256']:
        raise m.InstallError('Executable SHA-256 differs from the release.')
    if 'micromamba info: ' + active not in detection['roots'].get(str(root), []):
        raise m.InstallError('Micromamba info did not confirm the selected Existing root.')
    if shutil.which('micromamba') != active or not normal_micromamba_selection(binary, root, home, verify_hook=True):
        raise m.InstallError('Current PATH, Bash executable or Bash root differs from the selected installation.')
    return binary


def select(home=None, detection=None, reader=input, manage_science=True, for_update=False):
    home = Path(home) if home is not None else Path.home()
    detection = detect(home) if detection is None else detection
    guard = m.guard_update if for_update else m.guard_root
    roots = detection['roots']
    usable = {name: row['executables'] for name, row in detection['details'].items() if row['executables'] and Path(name).is_dir()}
    default = '3' if usable else '1'
    print('''\n1 – Recommended: ~/micromamba
    Recommended for a new installation; easy to find and manage.
    Environments and package cache are kept together.
2 – XDG: ~/.local/share/mamba
    Linux per-user application data layout; keeps the home directory tidy.
    Functionality is the same as Recommended.
3 – Existing
    Reuses your executable and root, avoids a parallel root and preserves other environments.
    A compatible executable is reused; an upgrade for old versions is a separate choice.
4 – Custom
    Choose a dedicated directory, for example on a separate disk.
    Paths and write permissions are checked; unmanaged files are never replaced.''')
    if detection['prior']:
        print('Previous Scientific Python root(s): ' + ', '.join(detection['prior']))
        if set(detection['prior']) & set(usable):
            print('Recommendation: retain the previous root (Existing).')
        else:
            print('Those roots do not have a verified executable association. Inspect Info before retrying.')
    choice = ask('Micromamba layout [{}]: '.format(default), default, reader)
    if choice not in ['1', '2', '3', '4']: raise m.InstallError('Invalid layout selection.')
    mode = {'1': 'Recommended', '2': 'XDG', '3': 'Existing', '4': 'Custom'}[choice]
    if choice == '3':
        if not usable: raise m.InstallError('No verified root/executable pair found. See Info for unverified candidates; do not overwrite an existing environment.')
        candidates = list(usable)
        if len(candidates) > 1:
            print('Conflicting/different roots were detected. Select explicitly:')
            for i, value in enumerate(candidates, 1): print(' {}: {} ({})'.format(i, value, ', '.join(roots[value])))
            answer = ask('Existing root number or absolute path (no default): ', reader=reader)
            if not answer: raise m.InstallError('An explicit root is required when roots differ.')
            if answer.isdigit() and 1 <= int(answer) <= len(candidates): answer = candidates[int(answer) - 1]
        else:
            suggested = candidates[0] if candidates else None
            answer = ask('Existing root [{}]: '.format(suggested or 'absolute path required'), suggested, reader)
        if not answer: raise m.InstallError('No root selected.')
        root = expand_path(answer, home)
        guard(root, home, existing=True)
        binaries = usable.get(str(root))
        if not binaries:
            raise m.InstallError('The selected root has no verified executable association. No changes made.')
        config = m.science_config.read_json(BUNDLE / 'science-installer-release.json')
        try:
            mm = verified_existing_binary(home, root, detection, config)
            if str(mm) not in binaries:
                raise m.InstallError('The active binary does not match this root.')
        except (m.InstallError, OSError, ValueError, subprocess.SubprocessError) as error:
            print('Automatic selection unavailable: ' + str(error))
            if len(binaries) > 1:
                for i, value in enumerate(binaries, 1): print(' {}: {}'.format(i, value))
                selected = ask('Micromamba executable number (no default): ', reader=reader)
                if not selected or not selected.isdigit() or not 1 <= int(selected) <= len(binaries):
                    raise m.InstallError('Select an existing executable explicitly.')
                mm = Path(binaries[int(selected) - 1])
            else:
                mm = Path(binaries[0])
                print('Using the only detected Existing executable: ' + str(mm))
        else:
            print('Micromamba {} selected automatically.\nExecutable: {}\nRoot: {}\nStatus: VERIFIED'
                  .format(config['MicromambaVersion'], mm, root), flush=True)
    else:
        root = home / ('micromamba' if choice == '1' else '.local/share/mamba') if choice != '4' else expand_path(ask('Custom root (absolute path or ~/path): ', reader=reader) or '', home)
        guard(root, home, allow_new=True)
        mm = root / 'bin/micromamba'
    if manage_science: m.guard_science(root)
    return mode, root, mm


def select_inventory_root(detection, env=None, reader=input, removal=False, total=False):
    env = os.environ if env is None else env
    if removal and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise m.InstallError('Removal selection requires an interactive terminal.')
    details = detection['details']
    roots = [name for name in details if Path(name).is_dir()]
    if not roots:
        raise m.InstallError('No existing Micromamba root was identified.')
    science = [name for name in roots if details[name]['ownership'] == 'verified Science environment']
    active = [name for name in science if env.get('CONDA_PREFIX') == str(Path(name) / 'envs/science')]
    default = active[0] if len(active) == 1 else (science[0] if len(science) == 1 and len(detection['prior']) == 1 else None)
    print('Micromamba inventory (bounded; externally registered: {}):'.format(', '.join(detection['registered_external']) or 'none found'))
    for number, name in enumerate(roots, 1):
        row = details[name]
        print('[{}] {}: {}; environments: {}; unknown: {}'.format(number, name, row['ownership'],
              ', '.join(row['environments']) or 'none found', ', '.join(row['unknown']) or 'none found'))
    print('[0] Cancel')
    key = str(roots.index(default) + 1) if default is not None else None
    answer = ask('Select Micromamba directory [{}]: '.format(key or 'no default'), key, reader)
    if answer in (None, '0'):
        return None, None
    if not answer.isascii() or not answer.isdecimal() or len(answer) > 3 or not 1 <= int(answer) <= len(roots):
        raise m.InstallError('Invalid inventory selection.')
    name = roots[int(answer) - 1]
    root = Path(name)
    if str(root.resolve()) != name:
        raise m.InstallError('Root is redirected or noncanonical. No changes made.')
    if removal and not total and name != default and reader('Type the exact selected directory {}: '.format(name)) != name:
        raise m.InstallError('The root path did not match exactly. No changes made.')
    binaries = details[name]['executables']
    mm = Path(env['MAMBA_EXE']) if env.get('MAMBA_EXE') in binaries else (Path(binaries[0]) if len(binaries) == 1 else None)
    return (root, mm, name == default) if total else (root, mm)


def confirm_total_removal(root, is_default, reader=input, output=print):
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise m.InstallError('Total Remove requires interactive terminal input and output.')
    phrase = 'Yes, I do understand.'
    try:
        if not is_default and reader('Type the exact selected directory {}: '.format(root)) != str(root):
            return False
        output('First confirmation for {}'.format(root))
        if reader('Type exactly "{}": '.format(phrase)) != phrase:
            return False
        output('FINAL CONFIRMATION: removal of {} cannot be undone.'.format(root))
        return reader('Type again exactly "{}": '.format(phrase)) == phrase
    except (EOFError, KeyboardInterrupt):
        return False


def total_remove_action(root, home, detected, is_default):
    with m.activity('Checking the selected directory'):
        plan = m.total_removal_plan(root, home, detected)
    print('Selected Micromamba directory:', root, '', 'This will permanently delete:', '',
          '- All environments in this directory', '- Package caches',
          '- All other files, including user files', '',
          'The selected directory and its entire contents will be deleted.', sep='\n')
    if plan['registry'] and plan['registry']['original'] != plan['registry']['new']:
        for path in plan['registry']['paths']:
            action = 'Remove' if path.is_relative_to(root) else 'Keep'
            print(f'{action} environment registration: {path}')
    if not confirm_total_removal(root, is_default):
        print('Cancelled. Nothing was removed.')
        return 0
    with m.activity('Rechecking and removing the selected directory'):
        removed = m.apply_total_removal(root, home, plan, lambda: detect(home))
    print('Removed targets: ' + json.dumps(removed))
    return 0


def remove_micromamba_action(root, home, reader=input):
    binary, _ = m.root_removal_plan(root, home)
    print('Micromamba executable:', binary['path'], 'Micromamba directory:', root,
          'This Micromamba may also manage other Python environments.',
          'All environments and package caches will be preserved.', sep='\n')
    if ask('Remove this Micromamba executable? [y/N]: ', 'n', reader).lower() not in ('y', 'yes'):
        print('Micromamba removal cancelled.')
        return 0
    m.remove_root(root, home, approved=binary)
    return 0


def review_migration(root, home, mm, reader=input):
    prefix = root / 'envs/science'
    if not prefix.exists() or m.owned_science(root):
        return None
    try:
        evidence = m.migration_evidence(root, home)
    except (m.InstallError, m.safety.SafetyError, OSError, ValueError):
        try:
            evidence = m.adoption_evidence(root, home, mm)
        except (m.InstallError, m.safety.SafetyError, OSError, ValueError) as error:
            raise m.InstallError('Cannot adopt the selected Science prefix: {}. Review its path and existing installer or Conda metadata before retrying.'.format(error)) from error
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise m.InstallError('Legacy migration requires an interactive terminal. No changes made.')
    print('Existing Science to adopt for an in-place update: {}'.format(prefix))
    print('Verified evidence: {}. Micromamba: {}'.format(evidence['format'], mm))
    if ask('Adopt this Science prefix for update? [y/N]: ', 'n', reader).lower() not in ('y', 'yes'):
        raise PreparationPending('Legacy migration declined. The existing environment was preserved.')
    return evidence


def check_micromamba(mm, root, config, runner=m.run_process, require_contract=True, actual=None):
    if actual is None:
        result = runner([mm, '--version'], env=m.isolated_env(root, mm), timeout=15)
        if result.returncode:
            raise m.InstallError('Micromamba version check failed: ' + result.stderr)
        actual = result.stdout.strip()
    m.version(actual)
    if not require_contract or actual == config.get('MicromambaVersion'):
        return actual
    if m.version(actual) < m.version('2.3.2'):
        raise m.InstallError('Existing Micromamba must be >=2.3.2 and support the tested CLI contract.')
    for args, required in [(['install', '--help'], ['--dry-run', '--no-pyc', '--no-allow-uninstall', '--force-reinstall', '--no-shortcuts']),
                           (['update', '--help'], ['--no-prune-deps']),
                           (['remove', '--help'], ['--no-prune-deps', '--dry-run'])]:
        probe = runner([mm, *args], env=m.isolated_env(root, mm), timeout=15)
        if probe.returncode or not all(flag in probe.stdout for flag in required):
            raise m.InstallError('Existing Micromamba lacks required functions: ' + ' '.join(args))
    return actual


class PreparationPending(m.InstallError):
    pass


def normal_micromamba_selection(mm, root, home, verify_hook=False):
    inherited = os.environ.get('MAMBA_EXE')
    if not inherited or Path(inherited).resolve() != Path(mm).resolve() or os.environ.get('MAMBA_ROOT_PREFIX') != str(root):
        return False
    script = ('test "$MAMBA_EXE" = ' + shlex.quote(str(mm)) +
              ' && test "$MAMBA_ROOT_PREFIX" = ' + shlex.quote(str(root)) +
              ' && test "$(micromamba --version)" = 2.10.0')
    if verify_hook:
        # The native Bash hook embeds the path of the executable that produced it.
        # This also detects a function dispatching to a different same-version binary.
        script += """ || exit 1
            test "$(type -t micromamba)" = function && test "$(type -P micromamba)" = "$MAMBA_EXE" || exit 1
            args=(shell hook --no-rc --shell bash --root-prefix "$MAMBA_ROOT_PREFIX")
            expected=$("$MAMBA_EXE" "${args[@]}") && actual=$(micromamba "${args[@]}") &&
                [[ -n $expected && $actual == "$expected" ]]
        """
    env = os.environ.copy(); env['HOME'] = str(home)
    try:
        result = m.run_process(['bash', '--noprofile', '--rcfile', home / '.bashrc', '-ic', script], env=env, timeout=30)
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def ensure_micromamba(mm, root, config, home, reader=input, actual=None):
    if actual in (None, 'unavailable'):
        actual = check_micromamba(mm, root, config, require_contract=False)
    if m.version(actual) >= m.version('2.3.2'):
        return mm, check_micromamba(mm, root, config, actual=actual)
    current_root = os.environ.get('MAMBA_ROOT_PREFIX')
    if current_root and Path(current_root).resolve() != Path(root).resolve():
        raise PreparationPending('The normal Bash root differs from the selected installation root. No automatic root migration or binary/shell switch was performed. Select the current root with Existing, or explicitly configure the intended root in your calling Bash and restart. Current root: ' + current_root + '; selected root: ' + str(root))
    print('Current Micromamba: ' + actual + ' at ' + str(mm))
    print('Target: ' + config['MicromambaVersion'] + ' at ' + str(home / '.local/bin/micromamba'))
    print('The system executable is retained. Only approved per-user binary/Bash selection files are changed and backed up. No environment packages are changed.')
    if ask('Approve this separate user-local Micromamba version change? [y/N]: ', 'n', reader).lower() != 'y':
        raise PreparationPending('Micromamba version change declined. Current selection is preserved; no science package changes were started.')
    tools = m.helper('micromamba')
    try:
        result = tools.promote(home, root, mm, config, m)
    except RuntimeError as error:
        raise m.InstallError('Micromamba preparation was blocked; existing setup is retained. ' + str(error)) from error
    print(json.dumps(result, indent=2))
    if result['status'] != 'PASS':
        raise m.InstallError('Micromamba promotion failed and settings were restored. ' + result.get('reason', '') + ' Backup: ' + result['backup'])
    # A child process cannot replace its calling shell's existing function/env.
    # Stop before installing packages; the next fresh terminal uses the same
    # selected executable for both the installer and normal micromamba commands.
    raise PreparationPending(result['instruction'] + '\nPromotion completed; science installation is PENDING, not FAIL. Backup: ' + result['backup'])


def recheck_usage(prefix, operation, reader=input):
    while True:
        report = m.processes.inspect(prefix)
        if report['status'] == 'PASS': return True
        print('[usage] BLOCKED\n' + m.processes.guidance(report, operation), flush=True)
        if any(item['kind'] == 'current_shell' for item in report['blockers']):
            print('Exit this installer, run micromamba deactivate in its calling terminal, then relaunch. Recheck can only refresh other processes, not the inherited parent-shell environment.')
        if ask('Recheck [r] or return without changes [q]? ', 'q', reader).lower() != 'r': return False


def remove_action(root, mm, home, reader=input):
    prefix = root / 'envs/science'
    heading = 'Remove Science environment'
    target = 'Selected environment: ' + str(prefix)
    print(heading, target, sep='\n')
    if ask('Remove Science environment and its shortcuts? [y/N]: ', 'n', reader).lower() != 'y':
        print('Science removal cancelled.')
        return 0
    logdir = home / '.local/state/scientific-python/logs';m.safety.plain_path(logdir, missing=True);logdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    log = logdir / (stamp + '.removal.log');report_path = logdir / (stamp + '.removal.json')
    old_out, old_err = sys.stdout, sys.stderr;result = {'status': 'BLOCKED', 'phase': 'preconditions'}
    with log.open('x') as stream:
        os.chmod(log, 0o600)
        print(heading, target, sep='\n', file=stream)
        sys.stdout, sys.stderr = Tee(old_out, stream), Tee(old_err, stream)
        try:
            if not recheck_usage(prefix, 'removed', reader):
                result.update(usage=m.processes.inspect(prefix),instruction='Resolve the listed science users and run removal again. No deletion was started.');return 2
            while True:
                try:
                    result = m.remove_science(root, home=home, mm=mm, runner=logged_runner)
                    result = result or {'status': 'FAIL', 'reason': 'No post-removal verification report was returned.'}
                    print(json.dumps(result, indent=2));return 0 if result['status'] == 'PASS' else 1
                except m.OperationBlocked as error:
                    result = {'status':'BLOCKED','phase':'installer_lock','reason':str(error)}
                    if isinstance(error, m.safety.PreflightBlocked):
                        report_preflight(error, 'REMOVE', home, log.with_suffix('.preflight.json'))
                    else:
                        print(str(error))
                    if ask('Recheck installer lock [r] or return [q]? ', 'q', reader).lower() != 'r': return 2
                except m.UsageBlocked as error:
                    result = {'status':'BLOCKED','usage':error.report,'reason':str(error)}
                    print(str(error))
                    if not recheck_usage(prefix, 'removed', reader):return 2
        except (m.InstallError, OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as error:
            if isinstance(error, m.safety.PreflightBlocked) and not hasattr(error, 'removal_report'):
                report_preflight(error, 'REMOVE', home, log.with_suffix('.preflight.json'))
                result = {'status': 'FAIL', 'phase': 'preconditions', 'reason': str(error), 'issues': error.issues}
                print(json.dumps(result, indent=2))
                return 1
            result=getattr(error, 'removal_report', {'status':'FAIL','reason':str(error),'instruction':'Review the named target and ownership/registry checks. Do not remove the root or shared cache. Retry only the science operation after resolving the reported issue.'});print(json.dumps(result, indent=2));return 1
        finally:
            result.update(root=str(root),micromamba=str(mm),log=str(log),report=str(report_path))
            m.write_json(report_path,result)
            print('Removal result: ' + result['status'] + '\nLog: ' + str(log) + '\nReport: ' + str(report_path), flush=True)
            sys.stdout, sys.stderr = old_out, old_err


def desktop_directory(home, runner=m.run_process):
    if not shutil.which('xdg-user-dir'): return None
    env = os.environ.copy(); env['HOME'] = str(home)
    env['XDG_CONFIG_HOME'] = str(home / '.config')
    result = runner(['xdg-user-dir', 'DESKTOP'], env=env, timeout=10)
    if result.returncode: return None
    target = Path(result.stdout.strip())
    if not target.is_absolute() or target == home or target.is_symlink(): return None
    return target


def desktop_support(runner=m.run_process):
    if 'GNOME' not in os.environ.get('XDG_CURRENT_DESKTOP', '').upper(): return 'Unknown'
    if not shutil.which('gnome-extensions') or not os.environ.get('DBUS_SESSION_BUS_ADDRESS'): return 'Unknown'
    try:
        result = runner(['gnome-extensions', 'list', '--enabled'], timeout=10)
        if result.returncode: return 'Unknown'
        return 'Available' if re.search(r'ding@|desktop-icons@|gtk4-ding@', result.stdout) else 'Unsupported'
    except (OSError, subprocess.SubprocessError): return 'Unknown'


def launcher_validation(desktop, home, runner=m.run_process):
    results = {}
    if shutil.which('desktop-file-validate'):
        value = runner(['desktop-file-validate', desktop], timeout=15)
        results['syntax'] = 'PASS' if value.returncode == 0 else 'FAIL'
        if value.returncode: print(value.stdout + value.stderr)
    else: results['syntax'] = 'SKIP (desktop-file-validate unavailable)'
    if shutil.which('update-desktop-database'):
        value = runner(['update-desktop-database', desktop.parent], timeout=15)
        results['cache'] = 'PASS' if value.returncode == 0 else 'FAIL'
        if value.returncode: print(value.stdout + value.stderr)
    # Gio discovery is stronger evidence than file existence, but does not certify
    # that an interactive GNOME search or launch succeeded.
    probe = '''import gi,json
from gi.repository import Gio
apps=[a for a in Gio.AppInfo.get_all() if a.get_id()=="scientific-python-spyder.desktop"]
print(json.dumps({"found":bool(apps),"visible":bool(apps and apps[0].should_show()),"name":apps[0].get_name() if apps else None}))
'''
    env = os.environ.copy()
    env.update(HOME=str(home), XDG_DATA_HOME=str(home / '.local/share'))
    try:
        value = runner(['/usr/bin/python3', '-c', probe], env=env, timeout=20)
        if value.returncode == 0:
            found = json.loads(value.stdout)
            results['gio_discovery'] = 'PASS' if found['found'] and found['visible'] and found['name'] == 'Scientific Python - Spyder' else 'FAIL'
        else: results['gio_discovery'] = 'SKIP (Gio bindings unavailable)'
    except (OSError, ValueError, subprocess.SubprocessError): results['gio_discovery'] = 'SKIP (Gio discovery unavailable)'
    results['gnome_search_and_launch'] = 'SKIP (requires user graphical acceptance)'
    return results


def native_version(mm):
    if mm is None or not mm.is_file():
        return 'unavailable'
    try:
        result = m.run_process([mm, '--version'], timeout=10)
        value = result.stdout.strip()
        return value if not result.returncode and re.fullmatch(r'[0-9]+(?:[.][0-9]+){1,3}', value) else 'unavailable'
    except (OSError, subprocess.SubprocessError):
        return 'unavailable'


def current_versions(root, mm):
    names = ('python', 'spyder', 'opencv', 'ffmpeg')
    try:
        prefix = root / 'envs/science'
        installed = m.records(prefix, names=names) if prefix.exists() else {}
        values = {name: installed.get(name, {}).get('version', 'not installed') for name in names}
    except (m.InstallError, OSError, ValueError, TypeError, AttributeError):
        values = dict.fromkeys(names, 'unverified')
    return dict(values, micromamba=native_version(mm))


def preflight(mode, root, mm, config, shortcut, validate=False, *, values=None):
    values = current_versions(root, mm) if values is None else values
    action = 'Validation' if validate else ('Update' if (root / 'envs/science').exists() else 'Fresh installation')
    print_installer_heading(config['InstallerVersion'])
    print('Ubuntu            : ' + platform.freedesktop_os_release().get('VERSION_ID', 'unknown'))
    print('Architecture      : ' + platform.machine())
    print('Operation         : ' + action)
    print('Installation mode : ' + mode)
    print('Micromamba exe    : ' + str(mm))
    print('Micromamba root   : ' + str(root))
    print('Science env       : ' + str(root / 'envs/science'))
    print('GNOME launcher    : ' + str(Path.home() / '.local/share/applications/scientific-python-spyder.desktop'))
    print('Desktop shortcut  : ' + str(shortcut or 'Not requested / Unsupported'))
    print('\n             Current                  Target\n' + '-' * 61)
    configured = {m.spec_name(value): value for value in config['ScientificPackages']}
    for name, target in [('micromamba', config['MicromambaVersion'] + ' (separate approval for version changes)'),
                         ('python', '3.14.x (GIL)'), ('spyder', configured['spyder']), ('opencv', configured['opencv'] + ' (5.x Qt6)'),
                         ('ffmpeg', configured['ffmpeg'] + ' (9.x GPL)')]:
        print('{:12} {:24} {}'.format(name.capitalize(), values[name], target))
    if validate:
        print('Validation checks installed files and runs isolated probes.\n')
    else:
        print('The package manager shows the exact resolved target versions before approval.\n')
    return action


class Tee:
    def __init__(self, terminal, log, lock=None):
        self.terminal, self.log = terminal, log
        self.lock = lock if lock is not None else threading.Lock()

    def write(self, value):
        with self.lock:
            self.terminal.write(value)
            self.log.write(value)
            self.log.flush()

    def write_log(self, value):
        with self.lock:
            self.log.write(value)
            self.log.flush()

    def flush(self):
        with self.lock:
            self.terminal.flush()
            self.log.flush()

    def isatty(self): return self.terminal.isatty()


def diagnostics(root, mm, output, home=None, launcher=None, deep=False, probe_opencl=False, *, actual=None, inventory=None):
    home = Path(home) if home is not None else Path.home()
    report = m.diagnostics(root, deep=deep, inventory=inventory)
    report.update(os=platform.freedesktop_os_release().get('PRETTY_NAME'), architecture=platform.machine(),
                  micromamba_version=actual or native_version(mm))
    flags = dict.fromkeys(('compiled', 'available', 'enabled'))
    prefix = root / 'envs/science'
    if probe_opencl and mm and report['transaction']['environment_state'] in ('ready', 'finalization_pending'):
        try:
            result = m.run_process([mm, '--no-rc', 'run', '-r', root, '-p', prefix, prefix / 'bin/python',
                                    BUNDLE / 'science-runtime-check.py', '--prefix', prefix, '--stage', 'opencl'],
                                   env=m.isolated_env(root, mm), timeout=30)
            if not result.returncode:
                details = json.loads(result.stdout.split('SCIENCE_RESULT=')[-1])['details']
                flags.update({key: details[key] for key in flags if type(details.get(key)) is bool})
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            pass
        print('OpenCV OpenCL: ' + json.dumps(flags))
    if probe_opencl:
        report['opencl'] = flags
    desktop = home / '.local/share/applications/scientific-python-spyder.desktop'
    report['gnome_launcher_present'] = desktop.is_file()
    m.write_json(output, report)
    return report


def logged_runner(argv, **kwargs):
    write_log = getattr(sys.stdout, 'write_log', None)
    if write_log:
        write_log('\nPROCESS: ' + repr([str(arg) for arg in argv]) + '\n')
    result = m.run_process(argv, **kwargs)
    if write_log:
        write_log('EXIT: ' + str(result.returncode) + '\nSTDOUT:\n' + result.stdout + '\nSTDERR:\n' + result.stderr + '\n')
    return result


def install_packages(root, config, **options):
    return m.sync(root, config, runner=logged_runner, **options)


def run_runtime(root, mm):
    output = root / 'science-runtime.json'
    # A stale PASS can never certify a new unsuccessful attempt.
    m.write_json(output, {'status': 'FAIL', 'checks': {}, 'reason': 'Runtime tests have not completed'})
    prefix = root / 'envs/science'
    args = [mm, '--no-rc', 'run', '-r', root, '-p', prefix, prefix / 'bin/python',
            BUNDLE / 'science-runtime-check.py', '--prefix', prefix, '--output', output]
    args.append('--quick')
    result = logged_runner(args, env=m.isolated_env(root, mm), timeout=120)
    print(result.stdout, end=''); print(result.stderr, end='', file=sys.stderr)
    report = json.loads(output.read_text())
    if result.returncode or report.get('status') not in ['PASS', 'PENDING']: raise m.InstallError('Runtime tests failed. See runtime report and detailed log.')
    return report


def validation_command(mm, root, prefix, script, *arguments):
    # Micromamba run already inherits all three streams. An unknown option
    # before the executable becomes the first argument of its Bash exec.
    return [mm, '--no-rc', 'run', '-r', root, '-p', prefix,
            prefix / 'bin/python', '-IBu', script, *arguments]


def validation_report(path, code, accepted):
    """Match the native exit status to a result written by this probe."""
    try:
        report = m.record_check.read_object(path)
    except FileNotFoundError:
        report = {'launch_error': 'The probe produced no report.'}
    except (OSError, ValueError):
        report = {'report_error': 'The probe report is unreadable.'}
    status = report.get('status')
    if status != accepted.get(code) or not status:
        report.setdefault('report_error', 'The probe did not provide a matching completed result.')
        status = 'FAIL'
    report.update(status=status, exit_code=code)
    return status, report


def graphical_validation(root, mm, output=None):
    prefix = root / 'envs/science'
    output = output or root / 'science-graphical-validation.json'
    m.safety.plain_path(output, missing=True)
    m.write_json(output, {'status': 'RUNNING'})
    report = {}
    code = None
    status = 'FAIL'
    work = None
    print('Graphical validation starting. Each visual check requires your confirmation.', flush=True)
    try:
        if not (mm and prefix.is_dir()):
            raise m.InstallError('Select an installed Science environment with its verified Micromamba executable.')
        m.guard_science(root)
        python = prefix / 'bin/python'
        if not python.is_file() or not python.resolve().is_relative_to(prefix):
            raise m.InstallError('The selected Science Python is unavailable.')
        script = m.science_config.shared(BUNDLE) / 'science_graphical.py'
        work = Path(tempfile.mkdtemp(prefix='science-graphical-launch-'))
        run_output = work / 'report.json'
        env = m.isolated_env(root, mm)
        interactive_desktop = (sys.stdin.isatty() and sys.stdout.isatty()
                               and (env.get('DISPLAY') or env.get('WAYLAND_DISPLAY')))
        env.update(TMPDIR=str(work), TMP=str(work), TEMP=str(work))
        started = time.monotonic()
        next_progress = started + 30

        def pulse():
            nonlocal next_progress
            now = time.monotonic()
            if now >= next_progress:
                print(f'  Graphical review active | elapsed {now - started:.0f} s', flush=True)
                next_progress = now + 30

        command = validation_command(mm, root, prefix, script, '--prefix', prefix, '--output', run_output)
        code = m.validation.run_probe(command, env=env, pulse=pulse, interactive=True)
        status, report = validation_report(run_output, code, {
            0: 'PASS', 1: 'FAIL', 2: 'MANUAL VERIFICATION REQUIRED'})
        cleanup = report.get('cleanup')
        checks = report.get('checks')
        workers = report.get('worker_runs')
        cases = m.validation.graphical.CASES
        if status != 'FAIL' and (
                not isinstance(checks, dict) or set(checks) != {label for case in cases.values() for label in case}
                or not isinstance(workers, dict) or workers.keys() != cases.keys()
                or not isinstance(cleanup, dict) or (interactive_desktop and cleanup.get('status') != 'PASS')
                or (status == 'PASS' and (cleanup.get('status') != 'PASS'
                                         or any(not isinstance(row, dict) or row.get('visual') != 'PASS'
                                                for row in checks.values())))):
            status = 'FAIL'
            report['report_error'] = 'The graphical worker did not report all checks and completed cleanup.'
        if report.get('interrupted') and status != 'FAIL':
            status = 'INTERRUPTED'
    except KeyboardInterrupt:
        status = 'INTERRUPTED'
        if work is not None:
            with contextlib.suppress(OSError, ValueError):
                report = m.record_check.read_object(run_output)
        report['interrupted'] = True
    except (OSError, ValueError, m.InstallError, subprocess.SubprocessError) as error:
        report = {'launch_error': str(error), 'error_type': type(error).__name__}
    finally:
        if work is not None:
            try:
                shutil.rmtree(work)
            except OSError:
                status = 'FAIL'
                report.update(report_error='Could not remove the graphical launcher workspace.',
                              remaining_workspace=str(work))
    report.update(status=status, exit_code=code)
    m.write_json(output, report)
    if error := report.get('launch_error') or report.get('report_error'):
        print(f'Graphical validation startup or report failed (exit code {code}): {error}', flush=True)
    print(f'Graphical validation result: {status} | Report: {output}', flush=True)
    return {'PASS': 0, 'FAIL': 1}.get(status, 2)


def validate_science(root, mm, config, output, started):
    shared = m.science_config.shared(BUNDLE)
    validation = m.validation
    prefix = root / 'envs/science'
    output = output or root / 'science-validation.json'
    m.safety.plain_path(output, missing=True)
    names = ('Environment inventory', 'Package metadata', 'Payload integrity', 'Runtime validation',
             'Spyder automated desktop', 'Workspace cleanup', 'Diagnostic report')
    stages = {name: {'status': 'NOT TESTED', 'elapsed_seconds': None} for name in names}
    report = {'schema': 5, 'collection_status': 'RUNNING',
              'validation': {'status': 'RUNNING', 'stages': stages, 'interrupted_phase': None}}
    phase = names[0]
    workspace = None
    lock = contextlib.ExitStack()
    next_pulse = 0
    phase_started = started
    probe_reports = {
        names[3]: ('runtime', 'runtime.json', root / 'science-runtime.json'),
        names[4]: ('spyder_desktop', 'spyder-desktop.json', root / 'science-spyder-desktop.json'),
    }

    def save_probe(stage, result):
        key, _, sidecar = probe_reports[stage]
        report[key] = result
        m.write_json(sidecar, result)

    def save():
        report['validation']['elapsed_seconds'] = round(time.monotonic() - started, 3)
        m.write_json(output, report)

    def phase_status(name, status):
        nonlocal phase, phase_started
        now = time.monotonic()
        if status == 'RUNNING':
            phase, phase_started = name, now
        stages[name].update(status=status, elapsed_seconds=round(now - phase_started, 3))
        print(f'{name}: {status} | elapsed {now - started:.1f} s', flush=True)
        save()

    def pulse(label, package=None, counts=None):
        nonlocal next_pulse
        now = time.monotonic()
        if now < next_pulse:
            return
        next_pulse = now + 2
        detail = ''
        if counts is not None:
            detail = (f' | {package or "records"} | packages {counts["packages_processed"]}/{counts["package_count"]}'
                      f' | hashes {counts["hashes_read"]} | unverified {counts["unverified_entries"]}'
                      f' | differences {counts["differences"]}')
        print(f'  {label}{detail} | elapsed {now - started:.1f} s', flush=True)

    def probe(script, arguments, timeout):
        command = validation_command(mm, root, prefix, script, *arguments)
        return validation.run_probe(command, env=env, pulse=lambda: pulse(phase), timeout=timeout)

    try:
        phase_status(names[0], 'RUNNING')
        print('Press Ctrl+C to cancel Validation and save its results.', flush=True)
        m.guard_science(root)
        lock.enter_context(m.locked(root))
        if not mm:
            raise m.InstallError('The selected Science environment lacks its Micromamba executable.')
        check_micromamba(mm, root, config)
        phase_status(names[0], 'PASS')
        phase_status(names[1], 'RUNNING')
        print('Payload integrity: scanning each package after reading its metadata.', flush=True)
        integrity = m.record_check.scan(prefix, deep=True, progress=pulse)
        report['integrity'] = integrity
        report['payload_audit'] = integrity['payload_audit']
        metadata_failed = any(reason in integrity['counts'] for reason in
                              ('invalid_record', 'invalid_prefix', 'invalid_history', 'duplicate', 'empty_inventory'))
        for name, seconds, status in (
                (names[1], 'metadata_seconds', 'FAIL' if metadata_failed else 'PASS'),
                (names[2], 'payload_seconds', integrity['status'])):
            stages[name].update(status=status, elapsed_seconds=round(integrity['timings'][seconds], 3))
            print(f'{name}: {status} ({stages[name]["elapsed_seconds"]:.1f} s)', flush=True)
        if integrity.get('interrupted'):
            phase = names[2]
            raise KeyboardInterrupt
        save()
        phase_status(names[3], 'RUNNING')
        python = prefix / 'bin/python'
        if not python.is_file() or not python.resolve().is_relative_to(prefix):
            raise m.InstallError('The selected Science Python is unavailable.')
        workspace = Path(tempfile.mkdtemp(prefix='science-validation-'))
        env = m.isolated_env(root, mm)
        env.update(TMPDIR=str(workspace), TMP=str(workspace), TEMP=str(workspace),
                   MPLCONFIGDIR=str(workspace / 'mpl'), PYTHONUNBUFFERED='1')
        runtime_output = workspace / 'runtime.json'
        desktop_output = workspace / 'spyder-desktop.json'
        code = probe(BUNDLE / 'science-runtime-check.py', ['--prefix', prefix, '--output', runtime_output,
                                                          '--kernel', '--progress'], 1800)
        status, runtime = validation_report(runtime_output, code, {0: 'PASS', 1: 'FAIL'})
        required = ('identity', 'packages', 'reporting', 'video_capabilities', 'videos', 'opencl', 'kernel')
        checks = runtime.get('checks')
        if status == 'PASS' and (not isinstance(checks, dict) or any(
                not isinstance(checks.get(name), dict) or
                checks[name].get('status') not in (('PASS', 'SKIP') if name == 'reporting' else ('PASS',))
                for name in required)):
            status = 'FAIL'
            runtime.update(status=status, report_error='The runtime probe omitted required results.')
        if error := runtime.get('launch_error') or runtime.get('report_error'):
            print(f'Runtime validation probe (exit code {code}): {error}', flush=True)
        save_probe(names[3], runtime)
        phase_status(names[3], status)
        phase_status(names[4], 'RUNNING')
        code = probe(shared / 'science_spyder_desktop.py', ['--output', desktop_output], 210)
        status, desktop = validation_report(desktop_output, code, {0: 'PASS', 1: 'FAIL', 2: 'SKIP', 130: 'INTERRUPTED'})
        checks = desktop.get('checks')
        if ((status == 'PASS' and (not isinstance(checks, dict) or len(checks) != 7
                                   or any(value != 'PASS' for value in checks.values()) or desktop.get('cleanup') != 'PASS'))
                or (status == 'SKIP' and (desktop.get('reason') != 'No graphical desktop session'
                                          or desktop.get('checks') or desktop.get('cleanup') != 'NOT TESTED'))):
            status = 'FAIL'
            desktop.update(status=status, report_error='The desktop probe did not confirm completion or a headless skip.')
        if error := desktop.get('launch_error') or desktop.get('report_error'):
            print(f'Spyder desktop probe (exit code {code}): {error}', flush=True)
        save_probe(names[4], desktop)
        if status == 'INTERRUPTED':
            raise KeyboardInterrupt
        phase_status(names[4], status)
    except (KeyboardInterrupt, subprocess.TimeoutExpired) as error:
        if workspace is not None and phase in probe_reports:
            key, filename, _ = probe_reports[phase]
            result = report.get(key, {})
            with contextlib.suppress(ValueError, OSError):
                result = m.record_check.read_object(workspace / filename)
            result['status'] = 'INTERRUPTED' if isinstance(error, KeyboardInterrupt) else 'FAIL'
            if isinstance(error, subprocess.TimeoutExpired):
                result['failure'] = 'TIMEOUT'
            save_probe(phase, result)
        if isinstance(error, KeyboardInterrupt):
            report['validation']['interrupted_phase'] = phase
            phase_status(phase, 'INTERRUPTED')
        else:
            stages[phase]['failure'] = 'TIMEOUT'
            print(f'{phase} timed out.', flush=True)
            phase_status(phase, 'FAIL')
    except (OSError, ValueError, m.InstallError, subprocess.SubprocessError) as error:
        report['validation']['error_type'] = type(error).__name__
        print(f'Validation failed: {error}', flush=True)
        phase_status(phase, 'FAIL')
    finally:
        phase_status(names[5], 'RUNNING')
        cleanup = 'SKIP'
        if workspace is not None:
            try:
                shutil.rmtree(workspace)
                cleanup = 'PASS'
            except OSError:
                cleanup = 'FAIL'
                report['validation']['remaining_workspace'] = str(workspace)
        lock.close()
        phase_status(names[5], cleanup)
    phase_status(names[6], 'RUNNING')
    failed = any(row['status'] == 'FAIL' for row in stages.values())
    interrupted = report['validation']['interrupted_phase']
    status = ('FAIL' if failed else 'INTERRUPTED' if interrupted else
              'PASS' if stages[names[4]]['status'] == 'PASS' else 'MANUAL VERIFICATION REQUIRED')
    report['collection_status'] = 'INTERRUPTED' if interrupted else 'SUCCESS'
    report['validation']['status'] = status
    phase_status(names[6], 'PASS')
    if 'payload_audit' in report:
        print('Payload summary: ' + json.dumps(report['payload_audit']), flush=True)
    print(f'Validation: {status} | total {time.monotonic() - started:.1f} s\nReport: {output}', flush=True)
    return {'FAIL': 1, 'PASS': 0}.get(status, 2)


def finalize_launchers(root, mm, home, shortcut, launchers):
    desktop = m.artifacts(root, home=home, mm=mm, desktop_shortcut=shortcut)
    managed_mm = mm == root / 'bin/micromamba' and (root / '.science-root-owner.json').is_file()
    m.profile(root, home=home, mm=mm if managed_mm else None)
    launchers.update(launcher_validation(desktop, home))
    if any(value == 'FAIL' for value in launchers.values()):
        raise m.InstallError('Launcher verification failed.')
    status = 'Not requested'
    if shortcut:
        trust = m.desktop_tools.trust(shortcut, m.fingerprint(str(root)), approved=True)
        launchers['desktop_launcher_trust'] = trust
        status = trust['status']
        if status != 'PASS':
            print(trust.get('reason', '') + '\n' + trust['instruction'])
    m.write_json(root / '.science-launchers.json', {
        'paths': [str(desktop), str(home / '.local/bin/science-spyder')] + ([str(shortcut)] if shortcut else []),
        'desktop_shortcut': status})
    return status


def finalization_current(root, mm, home, shortcut, config, state, installed):
    if (state.get('status') != 'complete' or state.get('micromamba_exe') != str(mm)
            or state.get('release_fingerprint') != m.fingerprint(config)
            or state.get('package_fingerprint') != m.package_fingerprint(installed)):
        return False
    support = root / 'share/scientific-python'
    desktop = home / '.local/share/applications/scientific-python-spyder.desktop'
    launcher = home / '.local/bin/science-spyder'
    root_id = m.fingerprint(str(root))
    try:
        if m.safety.read_regular(support / 'SHA256SUMS.txt')[0] != (BUNDLE / 'SHA256SUMS.txt').read_bytes():
            return False
        m.verify_bundle(support)
        if m.record_check.read_object(root / 'science-runtime.json').get('status') != 'PASS':
            return False
        m.desktop_tools.validate(desktop, root_id)
        code, _, mode = m.safety.read_regular(launcher)
        if not mode & 0o100 or f'# Scientific-Python-Root-Id: {root_id}\n'.encode() not in code:
            return False
        if shortcut:
            receipt = m.record_check.read_object(root / '.science-launchers.json')
            return (receipt.get('desktop_shortcut') == 'PASS' and str(shortcut) in receipt.get('paths', ())
                    and bool(m.desktop_tools.validate(shortcut, root_id).st_mode & 0o100))
        return True
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, configparser.Error):
        return False


def summary(mode, root, mm, status, runtime, launchers, shortcut, log, report, package_status, *,
            release_version, diagnostic=None):
    print_installer_heading(release_version)
    print('Installation status: ' + status)
    print('Package installation: ' + package_status)
    print('Automatic tests     : ' + runtime.get('status', 'SKIP'))
    selection=runtime.get('checks',{}).get('packages',{}).get('details',{}).get('package_selection',{})
    if selection:
        print('Requested packages/imports: '+selection['status'])
        print('Release defaults not requested: '+(', '.join(selection['release_not_requested']) or 'none'))
        print('Release defaults not installed: '+(', '.join(selection['release_not_installed']) or 'none'))
    if diagnostic is None:
        values = current_versions(root, mm)
        transaction = m.transaction_state(root)
    else:
        integrity = diagnostic['integrity']
        values = {row['name']: row['version'] for row in integrity.get('packages', ())}
        values['micromamba'] = diagnostic['micromamba_version']
        transaction = diagnostic['transaction']
    print('Micromamba version  : ' + values['micromamba'])
    print('User GUI acceptance : PENDING (GNOME search, Spyder and IPython kernel)')
    print('Installation mode   : ' + mode)
    print('Micromamba exe      : ' + str(mm))
    print('Micromamba root     : ' + str(root))
    print('Science env         : ' + str(root / 'envs/science'))
    for name in ['python', 'spyder', 'opencv', 'ffmpeg']:
        status_value = runtime.get('checks', {}).get('packages', {}).get('status', 'SKIP')
        print('{:20}: {} {}'.format(name.capitalize(), values.get(name, 'unverified'), status_value))
    for label, key in [('Python runtime', 'identity'), ('Spyder packages', 'packages'), ('Spyder startup', 'spyder_startup'), ('Fontconfig validation', 'fontconfig_validation'), ('IPython kernel', 'kernel'), ('Video tests', 'videos'), ('OpenCV HighGUI', 'gui')]:
        print('{:20}: {}'.format(label, runtime.get('checks', {}).get(key, {}).get('status', 'SKIP')))
    print('GNOME launcher      : ' + json.dumps(launchers))
    print('Desktop launcher trust: ' + str(launchers.get('desktop_launcher_trust', {}).get('status', 'SKIP')))
    print('Desktop shortcut    : ' + shortcut)
    for key in ('environment_state', 'repair_required'):
        print('{}: {}'.format(key, transaction.get(key, 'unknown')))
    print('Log file            : ' + str(log))
    print('Diagnostic report   : ' + str(report))


def select_optional_packages(reader=None, output=print, *, fresh=False, root=None, mm=None, home=None):
    reader = reader or input
    config = m.science_config
    path = config.active_path()
    original = m.safety.read_regular(path)[0]
    value = config.validate(config.read_json(path), BUNDLE)
    if m.safety.read_regular(path)[0] != original:
        raise config.ConfigError('Configuration changed while reading; start again.')
    backend = config.pytorch_backend(value['ScientificPackages'])
    output('PyTorch for this fresh Science installation' if fresh else 'Optional packages')
    output('Configured PyTorch backend: ' + backend.upper())
    if fresh:
        output('The selection is saved in the active package configuration.')
        output('0  No PyTorch (default)')
    output('1  PyTorch CPU')
    output('2  PyTorch NVIDIA CUDA')
    if not fresh:
        output('R  Remove optional PyTorch packages')
    output('Q  Back')
    choices = ('0', '1', '2', 'q') if fresh else ('1', '2', 'r', 'q')
    while True:
        choice = ask('PyTorch [0]: ' if fresh else 'Optional packages: ', '0' if fresh else 'q', reader).lower()
        if choice in choices:
            if choice == '2':
                if not m.has_nvidia_device():
                    output('CUDA requires a working NVIDIA driver and a detectable GPU.')
                    continue
                output('NVIDIA CUDA device detected. The solver will check compatibility.')
            break
        output('Unknown selection.')
    if choice == 'q':
        return False
    selection = {'0': 'remove', '1': 'cpu', '2': 'cuda', 'r': 'remove'}[choice]
    installed = choice == 'r' and root is not None and (root / 'envs/science').exists()
    if choice == 'r' and ask('Review removal of optional PyTorch packages from Science? [y/N]: ', 'n', reader).lower() not in ('y', 'yes'):
        return False
    with m.locked(root) if installed else contextlib.nullcontext():
        if m.safety.read_regular(path)[0] != original:
            raise config.ConfigError('Configuration changed during review; start again.')
        if installed:
            if mm is None:
                raise m.InstallError('Select a verified Micromamba executable for removal.')
            names = m.conda_torch_names
            candidate = {**m.release(), 'ScientificPackages': [spec for spec in value['ScientificPackages']
                                                               if m.spec_name(spec) not in names]}
            if not m.remove_optional(root, candidate, names, mm, home):
                output('No PyTorch packages were removed. The configuration is unchanged.')
                return False
        backup = config.choose_pytorch_request(BUNDLE, selection, path, expected=original)
    if backup:
        output('Previous package configuration saved to ' + str(backup))
    if choice == 'r':
        output('PyTorch is no longer requested in the active configuration.')
        return False
    output('No PyTorch selected.' if choice == '0' else 'PyTorch ' + selection.upper() + ' selected.')
    return True


def repair_action(root, mm, home, *, apply=False, reader=input):
    state = m.transaction_state(root)['environment_state']
    print('Science prefix:', root / 'envs/science')
    print('Environment state:', state)
    evidence = m.legacy_inventory(root)
    if evidence:
        print('Retained legacy evidence:', ', '.join(evidence))
    interactive = apply and sys.stdin.isatty() and sys.stdout.isatty()
    if state == 'create_interrupted':
        print('Remove the interrupted Science prefix using menu 3 and then choose Install/update to start again.')
        if interactive:
            return remove_action(root, mm, home, reader)
    elif state == 'finalization_pending':
        print('Verified packages are present. The launcher and runtime setup is still pending.')
        if interactive and mm and ask('Finish installer setup? [y/N]: ', 'n', reader).lower() in ('y', 'yes'):
            with m.locked(root):
                if m.transaction_state(root)['environment_state'] != 'finalization_pending':
                    raise m.InstallError('Environment state changed during review. Use menu R again.')
                m.guard_science(root)
                if m.using_science(root / 'envs/science'):
                    m.raise_busy(root / 'envs/science', 'updated')
                config = m.release()
                actual = check_micromamba(mm, root, config)
                m.require_installed_requests(m.records(root / 'envs/science'), config)
                directory = desktop_directory(home) if desktop_support() != 'Unsupported' else None
                shortcut = directory / 'scientific-python-spyder.desktop' if directory and ask(
                    'Create desktop shortcut? [Y/n]: ', 'y', reader).lower() in ('y', 'yes') else None
                finalize_launchers(root, mm, home, shortcut, {})
                run_runtime(root, mm)
                m.mark_complete(root, config, home=home, mm=mm, micromamba_version=actual)
                print('Installer finalization completed.')
            return 0
        return 2
    elif state == 'update_interrupted':
        print('Native package reinstallation can check an interrupted update in place. Keep your environment backup and configuration.')
        if interactive and mm and ask('Review native reinstallation of the configured packages? [y/N]: ', 'n', reader).lower() == 'y':
            m.science_config.initialize(BUNDLE, root=root, reviewer=reader)
            config = m.release()
            check_micromamba(mm, root, config)
            install_packages(root, config, mm=mm, home=home, existing=True, repair=True)
            run_runtime(root, mm)
            print('Native recovery and the basic runtime check passed. Run Validation to review the full environment.')
            return 0
        return 2
    elif state in ('invalid_package_database', 'unmanaged'):
        if state == 'invalid_package_database':
            print('Restore from a verified backup, or save your configuration and user files, then use menu 3 for approved removal and reinstall. Package records are too damaged for automatic repair.')
        else:
            print('Ownership is unverified. Review the prefix and backups in Diagnostics before considering a separate recovery or rebuild.')
        return 2
    else:
        targets = m.legacy_disposable(root)
        if targets:
            print('Old disposable work directories:', ', '.join(str(path) for path in targets))
            print('Approved plans, package history and legacy backups are retained.')
            if interactive and ask('Remove only the listed work directories? [y/N]: ', 'n', reader).lower() == 'y':
                m.cleanup_legacy(root, targets, home)
                print('Legacy work directories removed.')
    return 0


def camera_launcher(arguments):
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument('--root', type=Path, help='Select a detected Micromamba root.')
    args, camera_args = parser.parse_known_args(arguments)
    camera = m.science_config.shared(BUNDLE) / 'science-camera.py'
    if '-h' in camera_args or '--help' in camera_args:
        print('Ubuntu launcher: --root PATH selects a detected Science installation.', flush=True)
        os.execv(sys.executable, [sys.executable, '-IB', str(camera), '--help'])
    m.platform_guard()
    detected = detect()
    roots = [Path(root) for root in detected['prior']]
    if args.root is not None:
        root = args.root.expanduser()
        if root not in roots:
            raise m.InstallError('Select an existing detected Science root with --root.')
    elif len(roots) == 1:
        root = roots[0]
    elif len(roots) > 1:
        if not (sys.stdin.isatty() and sys.stdout.isatty()) or any(
                arg == '--json' or arg == '--list' or arg == '--all' or arg.startswith('--device') for arg in camera_args):
            raise m.InstallError('Several Science installations detected. Select one with --root PATH.')
        root, _ = select_inventory_root(detected)
        if root is None:
            print('Camera test: SKIP (USER_CANCELLED)')
            return 2
        if root not in roots:
            raise m.InstallError('The selected root has no Science environment.')
    else:
        print('Install Scientific Python first.', file=sys.stderr)
        return 1
    prefix = root / 'envs/science'
    python = prefix / 'bin/python'
    m.safety.plain_path(prefix)
    if not python.is_file() or not python.resolve().is_relative_to(prefix) or not os.access(python, os.X_OK):
        raise m.InstallError('The selected Science Python interpreter is missing or redirected.')
    env = os.environ.copy()
    env['PATH'] = str(python.parent) + os.pathsep + env.get('PATH', '')
    os.execve(python, [str(python), '-IB', str(camera), *camera_args, '--prefix', str(prefix)], env)


def main():
    validation_started = time.monotonic()
    if sys.argv[1:2] == ['camera']:
        return camera_launcher(sys.argv[2:])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='install', choices=['install', 'optional', 'validate', 'graphical', 'diagnostics', 'repair', 'remove-science', 'remove-root', 'remove-settings', 'remove-total', 'info'])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--deep', action='store_true', help='Hash installed payload during diagnostics.')
    parser.add_argument('--root', type=Path, help='Select a detected root for diagnostics or recovery.')
    parser.add_argument('--apply', action='store_true', help='Review and confirm the displayed recovery plan.')
    args = parser.parse_args()
    if args.action == 'validate':
        print('Validation starting. Verifying installer files and selecting an environment.', flush=True)
    elif args.action == 'diagnostics':
        print('Diagnostics starting. Checking the selected environment.', flush=True)
    recovery = args.action == 'repair'
    if (args.root and not (recovery or args.action == 'diagnostics')) or (args.apply and not recovery) or (args.deep and args.action != 'diagnostics'):
        parser.error('Invalid options for the selected action.')
    home = Path.home()
    config = m.science_config.read_json(BUNDLE / 'science-installer-release.json')
    detected = detect(home)
    if args.action == 'info':
        print_installer_heading(config['InstallerVersion'])
        print('Ubuntu 24.04/26.04 x86-64')
        print('Installer layout lineage: V4-r5.2')
        print('Default new root: ' + str(home / 'micromamba'))
        print('Science path: <selected root>/envs/science')
        print('Detected roots: ' + json.dumps(detected['roots']))
        print('Detected executable(s): ' + json.dumps(detected['executables']))
        print('Bash activation detected: ' + str(detected['bash_activation']))
        print('Bounded inventory: ' + json.dumps({key: detected[key] for key in ('details', 'unverified_executables', 'registered_external', 'external_cache_settings', 'unknown')}))
        return 0
    if args.action in ('install', 'optional') and not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise m.InstallError('Open an interactive terminal to review the package manager plan.')
    if args.action != 'diagnostics': m.platform_guard()
    step(1, 'PASS')
    if args.action == 'remove-total':
        selection = select_inventory_root(detected, removal=True, total=True)
        return total_remove_action(selection[0], home, detected, selection[2]) if selection[0] else 0
    if args.action in ('diagnostics', 'graphical') or recovery or args.action.startswith('remove-'):
        if args.root is not None:
            if str(args.root) not in detected['details'] or args.root.resolve() != args.root:
                raise m.InstallError('Select a detected canonical Micromamba root.')
            root = args.root
            binaries = detected['details'][str(root)]['executables']
            mm = Path(binaries[0]) if len(binaries) == 1 else None
        else:
            root, mm = select_inventory_root(detected, removal=args.action.startswith('remove-'))
        if root is None:
            return 0
        if recovery:
            return repair_action(root, mm, home, apply=args.apply)
        mode = 'Existing'
    else:
        mode, root, mm = select(home, detection=detected, manage_science=False,
                                for_update=args.action in ('install', 'optional'))
    step(2, 'PASS')
    if args.action != 'remove-root':
        print('Root: {}\nMicromamba executable: {}'.format(root, mm or 'unverified'))
    migration = review_migration(root, home, mm) if args.action in ('install', 'optional') else None
    if args.action in ['install', 'optional', 'validate']:
        try:
            interactive = sys.stdin.isatty() and sys.stdout.isatty()
            fresh = not (root / 'envs/science').exists()
            if args.action != 'validate' and interactive and fresh:
                m.science_config.review_new_root_configuration(BUNDLE, root, detected['prior'], reader=input)
            if migration and migration['format'] == 'ubuntu-lts-v3' and not m.science_config.active_path().exists():
                print('V3 had no saved configuration file. Use the verified archived requests with the current release constraints?')
                if ask('Approve recovery of the V3 package configuration? [y/N]: ', 'n').lower() not in ('y', 'yes'):
                    raise PreparationPending('V3 configuration recovery declined. No environment changes made.')
                m.science_config.recover_v3(BUNDLE, root, m.LEGACY_V3_SPECS, m.history_specs(root / 'envs/science'))
            if args.action != 'validate':
                m.science_config.initialize(BUNDLE, root=root, reviewer=input if interactive else None)
                m.science_config.prepare_package_list(BUNDLE)
            if args.action == 'install':
                m.science_config.offer_release_packages(BUNDLE, interactive=interactive, managed_only=True)
            if args.action == 'optional' or (args.action == 'install' and fresh and interactive):
                if not select_optional_packages(fresh=fresh, root=root, mm=mm, home=home):
                    return 0
                args.action = 'install'
            config = m.release()
            m.science_config.require_workflow(config)
            print('Package list: ' + str(m.science_config.package_list()))
        except m.science_config.ConfigError as exc:
            path = m.science_config.active_path()
            raise m.safety.PreflightBlocked(m.safety.preflight_issue(
                path, 'Active package configuration', 'config_review_failed', str(exc),
                'Open the package configuration from menu C. Restore the verified original file or review the saved requests before retrying.'
            )) from exc
    if args.action == 'diagnostics':
        output = args.output or Path.cwd() / 'science-diagnostics.json'
        diagnostics(root, mm, output, home, deep=args.deep, probe_opencl=True)
        print('Diagnostic collection: SUCCESS. Runtime findings are reported independently.\nReport: ' + str(output)); return 0
    if args.action == 'graphical':
        return graphical_validation(root, mm, args.output)
    if args.action == 'validate':
        logdir = home / '.local/state/scientific-python/logs'
        m.safety.plain_path(logdir, missing=True)
        logdir.mkdir(parents=True, exist_ok=True)
        log = logdir / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.log')
        with os.fdopen(os.open(log, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            log_lock = threading.Lock()
            with contextlib.redirect_stdout(Tee(sys.stdout, stream, log_lock)), \
                    contextlib.redirect_stderr(Tee(sys.stderr, stream, log_lock)):
                preflight(mode, root, mm, config, None, validate=True)
                code = validate_science(root, mm, config, args.output, validation_started)
                print_installer_heading(config['InstallerVersion'])
        return code
    if args.action == 'remove-science':
        return remove_action(root, mm, home)
    if args.action == 'remove-root':
        return remove_micromamba_action(root, home)
    if args.action == 'remove-settings':
        target = m.safety.settings_directory(root, home)
        m.safety.settings_plan(root, home)
        print('Shared ~/.config/spyder-py3 and legacy science Spyder settings are preserved.')
        if ask('Remove owned Spyder settings at {}? [y/N]: '.format(target), 'n').lower() == 'y':
            m.remove_settings(home, root=root)
        return 0
    requested = args.action != 'validate' and ask('Create desktop shortcut? [Y/n]: ', 'y').lower() in ['y', 'yes']
    directory = desktop_directory(home) if requested else None
    support = desktop_support() if requested else 'Not requested'
    shortcut = directory / 'scientific-python-spyder.desktop' if directory and support != 'Unsupported' else None
    if requested and support == 'Unsupported': print('Desktop icons are unsupported: the GNOME desktop icons extension is not enabled. The application menu launcher will still be installed.')
    if requested and not directory: print('Desktop shortcut unavailable: xdg-user-dir DESKTOP did not return a usable desktop directory.')
    if shortcut: print('Desktop icons support: ' + support + '. Trust will be applied and read back for this approved launcher; unsupported sessions receive a manual instruction.')
    logdir = home / '.local/state/scientific-python/logs'
    m.safety.plain_path(logdir, missing=True)
    logdir.mkdir(parents=True, exist_ok=True)
    log = logdir / (datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.log')
    runtime = {}; launchers = {}; package_status = 'SKIP'; result = 'FAIL'; current_step = 3
    diagnostic = actual = current_inventory = None
    report_path = log.with_suffix('.diagnostics.json')
    shortcut_status = 'Not requested' if not requested else ('Unsupported' if not shortcut else 'Pending')
    with os.fdopen(os.open(log, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as logfile, contextlib.ExitStack() as streams:
        log_lock = threading.Lock()
        streams.enter_context(contextlib.redirect_stdout(Tee(sys.stdout, logfile, log_lock)))
        streams.enter_context(contextlib.redirect_stderr(Tee(sys.stderr, logfile, log_lock)))
        session = contextlib.ExitStack(); session_locked = False
        try:
            if root.exists():
                session.enter_context(m.locked(root)); session_locked = True
            versions = current_versions(root, mm)
            preflight(mode, root, mm, config, shortcut, values=versions)
            if args.action == 'install':
                if mode != 'Existing':
                    if ask('Prepare installer-managed Micromamba in this root? [y/N]: ', 'n').lower() != 'y': raise m.InstallError('Preparation was not approved.')
                    m.bootstrap(root, config)
                    if not session_locked:
                        session.enter_context(m.locked(root)); session_locked = True
                mm, actual = ensure_micromamba(mm, root, config, home, actual=versions['micromamba'] if mode == 'Existing' else None)
                if mode != 'Existing' and actual != config['MicromambaVersion']: raise m.InstallError('Managed Micromamba must be 2.10.0.')
                print('Micromamba ' + actual + ' compatible; executable preserved.'); step(3, 'PASS')
                current_step = 4; step(4, 'RUNNING')
                if not recheck_usage(root / 'envs/science', 'updated'): raise m.UsageBlocked(m.processes.inspect(root / 'envs/science'), 'updated')
                if migration is not None:
                    m.write_migration_receipt(root, home, mm, migration)
                changed, installed = install_packages(root, config, mm=mm, existing=mode == 'Existing')
                package_status = 'SUCCESS' if changed else 'No package changes'
                step(4, 'PASS')
                previous = m.read_state(root)
                if not changed and finalization_current(root, mm, home, shortcut, config, previous, installed):
                    current_inventory = installed
                    print('Science package state and installer support are current. Skipping repeated setup and Quick Check.')
                    if shortcut:
                        shortcut_status = 'PASS'
                    step(5, 'SKIP')
                    step(6, 'SKIP')
                else:
                    selected_mode = previous.get('mode', mode.lower()) if previous.get('root_owned') == 'true' else mode.lower()
                    content = (m.MARKER + '\ninstaller_version=' + config['InstallerVersion'] +
                               '\nstatus=packages_ready\nmode=' + selected_mode + '\nmicromamba_exe=' + str(mm) +
                               '\nroot_owned=' + previous.get('root_owned', 'false' if mode == 'Existing' else 'true') + '\n')
                    m.atomic_bytes(root / '.scientific-python-installer-state', content.encode(), 0o600)
                    index = read_index(home)
                    if str(root) not in index: m.write_json(index_file(home), index + [str(root)])
                    current_step = 5; step(5, 'RUNNING')
                    current_shortcut = finalize_launchers(root, mm, home, shortcut, launchers)
                    if shortcut:
                        shortcut_status = current_shortcut
                    step(5, 'PASS'); current_step = 6; step(6, 'RUNNING')
                    runtime = run_runtime(root, mm); step(6, runtime.get('status', 'FAIL'))
                    m.mark_complete(root, config, mm=mm, mode=mode, micromamba_version=actual)
                    existing = read_index(home)
                    if str(root) not in existing: m.write_json(index_file(home), existing + [str(root)])
            diagnostic = diagnostics(root, mm, report_path, home, launchers, actual=actual, inventory=current_inventory)
            result = 'SUCCESS'
        except (Exception, KeyboardInterrupt) as exc:
            result = 'PENDING' if isinstance(exc, (PreparationPending, m.OperationDeclined)) else 'BLOCKED' if isinstance(exc, (m.UsageBlocked, m.OperationBlocked)) else 'FAIL'
            if isinstance(exc, m.safety.PreflightBlocked):
                result = 'BLOCKED'
                step(current_step, result)
                report_preflight(exc, 'UPDATE' if (root / 'envs/science').exists() else 'INSTALLATION',
                                 home, log.with_suffix('.preflight.json'), before_changes=current_step < 4)
                if current_step < 4:
                    return 2
            else:
                step(current_step, result)
                print('ERROR: ' + str(exc), file=sys.stderr)
            file = root / 'science-runtime.json'
            if current_step == 6 and file.is_file():
                with contextlib.suppress(OSError, ValueError):
                    runtime = m.record_check.read_object(file)
            transaction = m.transaction_state(root)
            if transaction['repair_required'] or current_step == 4:
                package_status = transaction['environment_state']
            try: diagnostic = diagnostics(root, mm, report_path, home, launchers, actual=actual)
            except Exception as report_error: print('Diagnostic collection FAIL: ' + str(report_error), file=sys.stderr)
        finally:
            session.close()
            if result != 'BLOCKED' or current_step >= 4:
                try:
                    summary(mode, root, mm, result, runtime, launchers, shortcut_status, log, report_path, package_status, release_version=config['InstallerVersion'], diagnostic=diagnostic)
                except Exception as summary_error:
                    print('Summary unavailable: ' + str(summary_error), file=sys.stderr)

    # The menu remains open. Direct terminal invocations leave the summary visible.
    return 0 if result == 'SUCCESS' else 2 if result in ['PENDING', 'BLOCKED'] else 1


if __name__ == '__main__':
    try: sys.exit(main())
    except m.safety.PreflightBlocked as exc:
        action = sys.argv[1] if len(sys.argv) > 1 else 'install'
        heading = {'install': 'UPDATE', 'optional': 'UPDATE', 'validate': 'VALIDATION',
                   'repair': 'RECOVERY', 'remove-total': 'TOTAL REMOVE'}.get(action, 'REMOVE')
        report_preflight(exc, heading)
        sys.exit(2)
    except (m.InstallError, OSError, ValueError, subprocess.SubprocessError, EOFError, KeyboardInterrupt) as exc:
        print('ERROR: ' + str(exc), file=sys.stderr); sys.exit(1)
