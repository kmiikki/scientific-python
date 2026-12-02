"""Own the optional CUDA solver and keep its work separate from Science."""
import json
import os
from pathlib import Path


def directory(root):
    return Path(root) / '.science-cuda-solver'


def owner(path):
    st = path.stat()
    return {'schema': 1, 'product': 'scientific-python', 'scope': 'cuda-solver',
            'root': str(path.parent), 'device': st.st_dev, 'inode': st.st_ino}


def owned(root, safety):
    path = directory(root)
    safety.plain_path(path, missing=True)
    if not path.exists():
        return None
    if not path.is_dir() or safety.json_regular(path / 'owner.json') != owner(path):
        raise safety.SafetyError('Unowned CUDA fallback directory is preserved.')
    return path


def status(root, safety, requests):
    try:
        path = owned(root, safety)
        if path is None:
            return {'state': 'absent'}
        versions = installed_versions(path / 'tool')
        ready = all(versions.get(spec.split('=')[0]) == spec.split('=')[1] for spec in requests)
        return {'state': 'ready' if ready else 'incomplete', 'versions': versions}
    except (OSError, ValueError):
        return {'state': 'unverified'}


def installed_versions(tool):
    versions = {}
    for package in ('conda', 'nvidia-virtual-packages'):
        candidates = sorted((tool / 'conda-meta').glob(package + '-[0-9]*.json'))
        if len(candidates) == 1:
            record = json.loads(candidates[0].read_bytes())
            if record.get('name') == package:
                versions[package] = record['version']
    return versions


def removal_plan(root, safety):
    path = owned(root, safety)
    return safety.tree_plan(path, prefixes=(path / 'tool',)) if path is not None else None


class Solver:
    def __init__(self, root, mm, settings, bridge, safety, write_json, runner, env, stack):
        self.settings = settings
        self.bridge = bridge
        self.runner = runner
        path = directory(root)
        current = owned(root, safety)
        if current is None:
            path.mkdir(mode=0o700)
            write_json(path / 'owner.json', owner(path))
        if status(root, safety, bridge.TOOL_REQUESTS)['state'] != 'ready':
            # Retry a failed provisioning only inside this owned directory.
            for name in ('tool', 'bootstrap'):
                target = path / name
                if os.path.lexists(target):
                    safety.remove_tree(safety.tree_plan(target))
            private = path / 'bootstrap'
            private.mkdir(mode=0o700)
            home = private / 'home'
            home.mkdir(mode=0o700)
            private_env = {key: value for key, value in env.items()
                           if not key.startswith(('CONDA_', 'MAMBA_'))}
            private_env.update(HOME=str(home), XDG_CONFIG_HOME=str(home / 'config'),
                               XDG_CACHE_HOME=str(home / 'cache'), XDG_DATA_HOME=str(home / 'data'),
                               MAMBA_ROOT_PREFIX=str(private / 'root'), CONDA_PKGS_DIRS=str(private / 'pkgs'),
                               CONDA_REGISTER_ENVS='false')
            try:
                command = [mm, 'create', '--no-rc', '-p', path / 'tool', '--override-channels', '-c', 'conda-forge',
                           '--strict-channel-priority', '--no-pyc', '--json', '-y', *bridge.TOOL_REQUESTS]
                result = runner(command, env=private_env)
                if result.returncode or json.loads(result.stdout).get('success') is not True:
                    raise safety.SafetyError('Could not provision the isolated CUDA fallback.')
            finally:
                safety.remove_tree(safety.tree_plan(private))
        if status(root, safety, bridge.TOOL_REQUESTS)['state'] != 'ready':
            raise safety.SafetyError('The CUDA fallback tool package identities could not be verified.')
        self.python = path / 'tool/bin/python'
        if not self.python.is_file() or not self.python.resolve().is_relative_to(path / 'tool'):
            raise safety.SafetyError('The CUDA fallback Python is missing or redirected.')
        # A previous interrupted solve can only leave this owned disposable folder.
        self.work = path / 'work'
        if self.work.exists():
            safety.remove_tree(safety.tree_plan(self.work))
        self.work.mkdir(mode=0o700)
        stack.callback(lambda: safety.remove_tree(safety.tree_plan(self.work)))
        self.request_file = self.work / 'request.json'
        self.write_json = write_json
        self.env = env

    def run(self, prefix, channels, *, args=(), update=False, freeze=False,
            offline=False, commit=False, records=None, file=None, cache=None):
        request = {'prefix': str(prefix), 'channels': list(channels), 'specs': list(args),
                   'work': str(self.work), 'cache': str(cache or self.work / 'pkgs'),
                   'driver': self.settings['driver'], 'architecture': self.settings['architecture'],
                   'update': update, 'freeze': freeze, 'offline': offline, 'commit': commit}
        if records is not None:
            request['locked'] = records
        if file is not None:
            request['file'] = str(file)
        self.write_json(self.request_file, request)
        result = self.runner([self.python, '-I', Path(self.bridge.__file__), self.request_file], env=self.env)
        if result.returncode == 0:
            plan = json.loads(result.stdout)
            if plan['success'] is False:
                return type(result)(result.args, 1, result.stdout, result.stderr)
        return result
