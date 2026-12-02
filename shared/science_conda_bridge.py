"""Adapt Conda's CUDA fallback to the installer's reviewed transaction format."""
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
from urllib.parse import unquote

TOOL_REQUESTS = ('conda=26.10.0', 'nvidia-virtual-packages=0.3.0')
UNSATISFIABLE = {'LibMambaUnsatisfiableError', 'UnsatisfiableError',
                 'PackagesNotFoundError', 'PackagesNotFoundInChannelsError'}


def package_key(row):
    return (row['name'], row['version'], row.get('build') or row['build_string'],
            row.get('subdir') or row['platform'])


def normalize(plan, prefix, before, locked=None, locked_channel=None):
    """Enrich Conda's lightweight action rows using matched package metadata."""
    if plan.get('success') is not True:
        if plan.get('exception_name') in UNSATISFIABLE:
            return {'success': False, 'solver_problems': [plan.get('message') or plan['exception_name']]}
        raise ValueError('Conda did not return a successful transaction or a recognized conflict.')
    actions = plan.get('actions', {})
    for path in (plan.get('prefix'), actions.get('PREFIX')):
        if path is not None and Path(path).resolve() != prefix.resolve():
            raise ValueError('Conda reported an unexpected transaction prefix.')
    if actions.get('LINK') or actions.get('UNLINK'):
        if not (plan.get('prefix') or actions.get('PREFIX')):
            raise ValueError('Conda did not identify its transaction prefix.')
    fetched = {package_key(record): record for record in actions.get('FETCH', [])}
    if len(fetched) != len(actions.get('FETCH', [])):
        raise ValueError('Conda returned ambiguous archive metadata.')
    old = {package_key(record): record for record in before}
    approved = {package_key(record): record for record in locked or []}
    normalized = {}
    for kind in ('LINK', 'UNLINK'):
        rows = []
        seen = set()
        for action in actions.get(kind, []):
            key = package_key(action)
            if key[0] in seen or key[0].startswith('__'):
                raise ValueError('Unexpected duplicate or virtual record in Conda ' + kind + '.')
            seen.add(key[0])
            if kind == 'UNLINK':
                record = old.get(key)
                if record:
                    fields = ('name', 'version', 'build', 'subdir', 'sha256', 'url', 'fn', 'size')
                    record = {field: record[field] for field in fields if field in record}
            else:
                record = fetched.get(key)
                if locked is not None:
                    same = approved.get(key)
                    if record and (not same or same['sha256'] != record.get('sha256')):
                        raise ValueError('Conda selected a different archive than the approved lock.')
                    source = unquote(action.get('base_url', '').rstrip('/'))
                    if locked_channel and source not in (locked_channel, locked_channel + '/' + key[3]):
                        raise ValueError('Conda selected a package outside the locked local channel.')
                    record = same
                if record and action.get('dist_name') and action['dist_name'] != '-'.join(key[:3]):
                    raise ValueError('Conda reported a different archive name.')
                if record and locked is None:
                    base = unquote(action.get('base_url', '').rstrip('/'))
                    url = unquote(record['url'])
                    channel, subdir, _ = url.rsplit('/', 2)
                    if not base or base not in (channel, channel + '/' + subdir):
                        raise ValueError('Conda LINK and FETCH disagree about the source channel.')
            if not record or not re.fullmatch('[a-f0-9]{64}', record.get('sha256', '')):
                raise ValueError(f'No verified metadata for Conda {kind} of {key[0]}.')
            rows.append(record)
        normalized[kind] = rows
    return {'success': True, 'prefix': str(prefix),
            'actions': {'PREFIX': str(prefix), 'FETCH': list(fetched.values()), **normalized}}


def environment(work, cache, source=None):
    """Keep Conda configuration, caches and registration local to this operation."""
    env = dict(os.environ if source is None else source)
    for key in list(env):
        if key.upper().startswith(('CONDA_', 'MAMBA_', 'PYTHON')) or key.upper() == 'CONDARC':
            env.pop(key)
    home = work / 'home'
    home.mkdir(exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    rc = work / 'condarc'
    if not rc.exists():
        with rc.open('x') as stream:
            stream.write('channels: []\nauto_activate_base: false\n')
    env.update(HOME=str(home), USERPROFILE=str(home), XDG_CONFIG_HOME=str(home / 'config'),
               XDG_CACHE_HOME=str(home / 'cache'), XDG_DATA_HOME=str(home / 'data'),
               CONDARC=str(rc), CONDA_PKGS_DIRS=str(cache), CONDA_ENVS_PATH=str(work / 'envs'),
               CONDA_REGISTER_ENVS='false', CONDA_SAFETY_CHECKS='enabled',
               CONDA_EXTRA_SAFETY_CHECKS='true', CONDA_ADD_PIP_AS_PYTHON_DEPENDENCY='false',
               CONDA_PREFIX_DATA_INTEROPERABILITY='false', CONDA_NOTIFY_OUTDATED_CONDA='false',
               CONDA_NUMBER_CHANNEL_NOTICES='0',
               PYTHONNOUSERSITE='1')
    if os.name == 'nt':
        tool = Path(sys.executable).parent
        env['PATH'] = os.pathsep.join(map(str, (tool, tool / 'Library/bin', tool / 'Scripts'))) + os.pathsep + env.get('PATH', '')
        env['APPDATA'] = str(home / 'AppData/Roaming')
        env['LOCALAPPDATA'] = str(home / 'AppData/Local')
    return env


def verify_hardware(info, driver, architecture):
    virtual = info.get('virtual_pkgs')
    if not isinstance(virtual, list):
        raise ValueError('Conda did not report virtual packages.')
    for name, value in (('__cuda', driver), ('__cuda_arch', architecture)):
        if [row for row in virtual if row and row[0] == name] != [[name, value, '0']]:
            raise ValueError(f'Conda {name} differs from verified NVIDIA hardware information.')


def command(python):
    return [python, '-I', '-m', 'conda']


def args(prefix, channels, *, existing, offline=False, update=False, freeze=False):
    result = ['install' if existing else 'create', '-p', str(prefix), '--json',
              '--override-channels', '--strict-channel-priority', '--solver', 'libmamba']
    for channel in channels:
        result.extend(('-c', channel))
    if not existing:
        result.append('--no-default-packages')
    if offline:
        result.extend(('--offline', '--repodata-fn', 'repodata.json'))
    if update:
        result.append('--update-all')
    if freeze:
        result.append('--freeze-installed')
    return result


def locked_specs(records):
    return '\n'.join("{name}[version='=={version}',build='{build}',subdir='{subdir}',sha256='{sha256}']".format(**r)
                     for r in records) + '\n'


def prefix_records(prefix):
    return [json.loads(path.read_bytes()) for path in sorted((prefix / 'conda-meta').glob('*.json'))]


def canonical_installed_paths(record):
    """Translate Conda's noarch-Python archive paths to its recorded installed paths."""
    if record.get('noarch') != 'python':
        return record
    data = record.get('paths_data', {})
    entries = data.get('paths') if isinstance(data, dict) else None
    files = record.get('files')
    if not isinstance(files, list) or not isinstance(entries, list):
        return record
    names = {path.replace('\\', '/'): path for path in files}
    aliases = {}
    for installed, spelling in names.items():
        match = re.fullmatch(r'(?:lib/python\d+\.\d+|Lib)/site-packages/(.+)', installed)
        if match:
            aliases.setdefault('site-packages/' + match[1], []).append(spelling)
        match = re.fullmatch(r'(?:bin|Scripts)/(.+)', installed)
        if match:
            aliases.setdefault('python-scripts/' + match[1], []).append(spelling)
    if {row['_path'] for row in entries} == set(files) and len(entries) == len(files):
        return record
    mapped = []
    for entry in entries:
        original = entry['_path'].replace('\\', '/')
        if original in names:
            installed = names[original]
        else:
            candidates = aliases.get(original, [])
            if len(candidates) != 1 or any(part in ('', '.', '..') for part in original.split('/')):
                raise ValueError('Conda archive path has no unique installed path.')
            installed = candidates[0]
        mapped.append({**entry, '_path': installed})
    if len(files) != len(names) or len(mapped) != len(files) or {e['_path'] for e in mapped} != set(files):
        raise ValueError('Conda installed path inventories could not be reconciled.')
    return {**record, 'paths_data': {**data, 'paths': mapped}}


def reconcile_installed_paths(prefix, linked):
    """Only update path spelling in newly linked, hash-identified package records."""
    changes = []
    for item in linked:
        fields = tuple(item[key] for key in ('name', 'version', 'build'))
        if not all(re.fullmatch(r'[A-Za-z0-9_.+!-]+', value) for value in fields):
            raise ValueError('Unsafe Conda package record identity.')
        path = prefix / 'conda-meta' / ('-'.join(fields) + '.json')
        if path.resolve() != path or not path.is_file():
            raise ValueError('Missing or redirected Conda package record.')
        original = path.read_bytes()
        record = json.loads(original)
        if package_key(record) != package_key(item) or record.get('sha256') != item['sha256']:
            raise ValueError('Installed Conda record differs from its approved archive.')
        updated = canonical_installed_paths(record)
        if updated != record:
            changes.append((path, original, updated))
    for path, original, updated in changes:
        fd, temporary = tempfile.mkstemp(prefix='.science-conda-', dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(updated, stream, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, stat.S_IMODE(path.stat().st_mode))
            if path.resolve() != path or path.read_bytes() != original:
                raise ValueError('Conda package record changed during path reconciliation.')
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
    return [path.name for path, _, _ in changes]


def main(request_path):
    """PowerShell entry point executed by the isolated tool's own Python."""
    request = json.loads(Path(request_path).read_text(encoding='utf-8-sig'))
    prefix = Path(request['prefix'])
    env = environment(Path(request['work']), Path(request['cache']))
    cli = command(sys.executable)
    info = subprocess.run(cli + ['info', '--json'], env=env, capture_output=True, check=True, timeout=60)
    verify_hardware(json.loads(info.stdout), request['driver'], request['architecture'])
    before = prefix_records(prefix)
    if request.get('offline'):
        # Conda's libmamba offline mode reads only cached indexes, even for
        # file:// channels. Prime that cache through Conda using the sole
        # locked local channel before invoking the offline transaction.
        channel = (Path(request['file']).parent / 'channel').resolve().as_uri()
        if request['channels'] != [channel] or not request.get('locked'):
            raise ValueError('Conda offline update requires the sole locked local channel.')
        sample = request['locked'][0]['name']
        subprocess.run(cli + ['search', '--json', '--override-channels', '-c', channel,
                              '--repodata-fn', 'repodata.json', sample],
                       env=env, capture_output=True, check=True, timeout=60)
    argv = args(prefix, request['channels'], existing=bool(before), offline=request.get('offline', False),
                update=request.get('update', False), freeze=request.get('freeze', False))
    if request.get('file'):
        argv.extend(('--file', request['file']))
    argv.extend(request.get('specs', []))
    argv.append('-y' if request.get('commit') else '--dry-run')
    proc = subprocess.run(cli + argv, env=env, capture_output=True, timeout=2400)
    locked_channel = unquote(request['channels'][0].rstrip('/')) if request.get('offline') else None
    result = normalize(json.loads(proc.stdout), prefix, before, request.get('locked'), locked_channel)
    if bool(proc.returncode) == bool(result['success']):
        raise ValueError('Conda exit code and JSON status disagree.')
    if result['success'] and request.get('commit'):
        result['canonicalized_paths'] = reconcile_installed_paths(prefix.resolve(), result['actions']['LINK'])
    print(json.dumps(result))


if __name__ == '__main__':
    try:
        main(sys.argv[1])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit('Conda CUDA fallback: ' + str(error))
