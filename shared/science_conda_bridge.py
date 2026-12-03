"""Run the isolated, hardware-verified Conda fallback through its native CLI."""
import json
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys

TOOL_REQUESTS = ('conda=26.10.0', 'nvidia-virtual-packages=0.3.0')


def environment(work, cache, source=None):
    """Keep Conda configuration and registration local to this operation."""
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
               CONDA_ALWAYS_YES='false', CONDA_CHANNEL_PRIORITY='strict',
               CONDA_ADD_PIP_AS_PYTHON_DEPENDENCY='false',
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


def legacy_locked_request(request):
    """Recognize the retired Windows installer's complete transaction replays."""
    argv = request.get('cmd', ())
    if not argv or PureWindowsPath(argv[0]).stem.lower() != 'micromamba':
        return False
    for index, value in enumerate(argv[:-1]):
        if value == '--file':
            path = PureWindowsPath(argv[index + 1])
            return (path.name in ('explicit-local.txt', 'locked-environment.yml')
                    and bool(re.fullmatch(r'science-transaction-[0-9a-f]{32}', path.parent.name))
                    and path.parent.parent.name.lower() == 'tmp')
    return False


def additional_requests(prefix, requested):
    from conda.history import History
    from conda.models.match_spec import MatchSpec

    class ExplicitHistory(History):
        def get_user_requests(self):
            return [row for row in super().get_user_requests() if not legacy_locked_request(row)]

    active = {MatchSpec(spec).name for spec in requested}
    previous = ExplicitHistory(prefix).get_requested_specs_map()
    return [str(spec) for name, spec in sorted(previous.items()) if name not in active]


def args(prefix, channels, *, existing, operation='install', dry_run=False, freeze=False, repair=False,
         update_all=False):
    if operation not in ('install', 'remove') or (operation == 'remove' and not existing):
        raise ValueError('Unsupported Conda fallback operation.')
    verb = operation if existing else 'create'
    if update_all and (verb != 'install' or freeze):
        raise ValueError('A flexible dependency update requires an existing installation without frozen packages.')
    result = [verb, '-p', str(prefix), '--override-channels', '--solver', 'libmamba']
    for channel in channels:
        result.extend(('-c', channel))
    if verb == 'create':
        result.append('--no-default-packages')
    if verb == 'install':
        if update_all:
            result.append('--update-all')
        if freeze:
            result.append('--freeze-installed')
        if repair:
            result.append('--force-reinstall')
    if dry_run:
        result.extend(('--dry-run', '--json'))
    return result


def main(request_path):
    request = json.loads(Path(request_path).read_text(encoding='utf-8-sig'))
    env = environment(Path(request['work']), Path(request['cache']))
    cli = command(sys.executable)
    def progress(label):
        destination = request.get('progress')
        if destination:
            path = Path(destination)
            stage = path.with_suffix('.tmp')
            stage.write_text(label, encoding='utf-8')
            stage.replace(path)
        elif not request['dry_run']:
            print(label, file=sys.stderr, flush=True)

    progress('Checking Conda NVIDIA virtual packages')
    info = subprocess.run(cli + ['info', '--json'], env=env, capture_output=True, check=True, timeout=60)
    verify_hardware(json.loads(info.stdout), request['driver'], request['architecture'])
    progress('Conda NVIDIA virtual packages verified. Solving CUDA dependencies'
             if request['dry_run'] else 'Conda NVIDIA virtual packages verified. Review the native Science plan when prompted.')
    argv = args(request['prefix'], request['channels'], existing=request['existing'],
                operation=request.get('operation', 'install'), dry_run=request['dry_run'],
                freeze=request.get('freeze', False), repair=request.get('repair', False),
                update_all=request.get('update_all', False))
    # Keep Conda in charge of the displayed plan, approval, progress and transaction.
    retained = []
    if request.get('update_all'):
        # Conda's in-process History reader uses the same isolated configuration
        # and disabled prefix interoperability as the native command.
        os.environ.update(env)
        retained = additional_requests(request['prefix'], request['specs'])
    native = cli + argv + request['specs'] + retained
    if os.name == 'posix':
        # Replacing the bridge also preserves the inherited installer lock.
        return os.execvpe(native[0], native, env)
    return subprocess.run(native, env=env).returncode


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1]))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit('Conda CUDA fallback: ' + str(error))
