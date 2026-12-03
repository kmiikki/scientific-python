"""Focused tests for the CUDA fallback trust boundary and lifecycle."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load('bridge_test', 'shared/science_conda_bridge.py')
manager = load('cuda_manager_test', 'linux/science-manager.py')
records = load('cuda_records_test', 'shared/science_records.py')


class CudaFallbackTests(unittest.TestCase):
    def test_virtual_packages_attest_both_hardware_values(self):
        packages = {'virtual_pkgs': [['__cuda', '13.2', '0'], ['__cuda_arch', '12.0', '0']]}
        bridge.verify_hardware(packages, '13.2', '12.0')
        for driver, arch in (('13.4', '12.0'), ('13.2', '12.1')):
            with self.assertRaises(ValueError):
                bridge.verify_hardware(packages, driver, arch)
        with self.assertRaises(ValueError):
            bridge.verify_hardware({'virtual_pkgs': packages['virtual_pkgs'][:1]}, '13.2', '12.0')

    def test_native_fallback_inherits_io_and_disables_auto_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            request = work / 'request.json'
            request.write_text(json.dumps({
                'prefix': str(work / 'root/envs/science'), 'channels': ['conda-forge'],
                'work': str(work), 'cache': str(work / 'root/pkgs'), 'driver': '13.2',
                'architecture': '12.0', 'specs': ['pytorch-gpu'], 'existing': True,
                'dry_run': False,
            }))
            info = {'virtual_pkgs': [['__cuda', '13.2', '0'], ['__cuda_arch', '12.0', '0']]}
            hardware = subprocess.CompletedProcess([], 0, json.dumps(info))
            native_return = subprocess.CompletedProcess([], 9)
            with patch.dict(bridge.os.environ, {
                    'CONDA_ALWAYS_YES': 'true', 'CONDA_OVERRIDE_CUDA': '99.9',
                    'CONDA_OVERRIDE_CUDA_ARCH': '99.9', 'CONDA_JSON': 'true'}):
                with patch.object(bridge.subprocess, 'run', side_effect=[hardware, native_return]) as run:
                    if bridge.os.name == 'posix':
                        with patch.object(bridge.os, 'execvpe') as execute:
                            bridge.main(request)
                        _, command, env = execute.call_args.args
                        self.assertEqual(run.call_count, 1)
                    else:
                        self.assertEqual(bridge.main(request), 9)
                        command, = run.call_args.args
                        env = run.call_args.kwargs['env']
                        self.assertEqual(run.call_args.kwargs, {'env': env})
            self.assertEqual(env['CONDA_ALWAYS_YES'], 'false')
            self.assertEqual(env['CONDA_PKGS_DIRS'], str(work / 'root/pkgs'))
            self.assertEqual(env['CONDA_CHANNEL_PRIORITY'], 'strict')
            self.assertNotIn('CONDA_OVERRIDE_CUDA', env)
            self.assertNotIn('CONDA_OVERRIDE_CUDA_ARCH', env)
            self.assertNotIn('CONDA_JSON', env)
            self.assertIn('install', command)
            self.assertNotIn('-y', command)
            self.assertNotIn('--json', command)
            self.assertEqual(command[-1], 'pytorch-gpu')

    def test_fallback_probe_and_removal_use_supported_native_flags(self):
        create = bridge.args('test-prefix', ['conda-forge'], existing=False, dry_run=True)
        self.assertEqual(create[0], 'create')
        self.assertIn('--no-default-packages', create)
        self.assertEqual(create[-2:], ['--dry-run', '--json'])
        remove = bridge.args('test-prefix', ['conda-forge'], existing=True, operation='remove')
        self.assertEqual(remove[0], 'remove')
        self.assertIn('--override-channels', remove)
        self.assertNotIn('--strict-channel-priority', remove)
        self.assertNotIn('--force', remove)
        flexible = bridge.args('test-prefix', ['conda-forge'], existing=True, dry_run=True, update_all=True)
        self.assertIn('--update-all', flexible)
        self.assertNotIn('--no-pin', flexible)
        self.assertNotIn('--yes', flexible)
        for options in ({'existing': False}, {'existing': True, 'freeze': True},
                        {'existing': True, 'operation': 'remove'}):
            with self.assertRaises(ValueError):
                bridge.args('test-prefix', ['conda-forge'], update_all=True, **options)

    def test_interrupted_payload_keeps_completed_package_counters(self):
        with tempfile.TemporaryDirectory() as name:
            prefix = Path(name)
            meta = prefix / 'conda-meta'
            meta.mkdir()
            (meta / 'history').touch()
            for package in ('first', 'second'):
                data = prefix / (package + '.bin')
                data.write_bytes(b'checked')
                row = {'name': package, 'version': '1', 'build': '0', 'subdir': 'noarch',
                       'sha256': 'c' * 64, 'paths_data': {'paths': [
                           {'_path': data.name, 'path_type': 'hardlink', 'sha256_in_prefix': records.sha(data)}]}}
                (meta / f'{package}-1-0.json').write_text(json.dumps(row))

            def cancel(stage, package, counts):
                if package == 'second':
                    raise KeyboardInterrupt

            report = records.scan(prefix, deep=True, progress=cancel)
            self.assertEqual(report['status'], 'INTERRUPTED')
            self.assertEqual(report['payload_audit']['package_count'], 2)
            self.assertEqual(report['payload_audit']['packages_processed'], 1)
            self.assertEqual(report['payload_audit']['hashes_read'], 1)
            self.assertEqual(report['payload_audit']['bytes_read'], len(b'checked'))

    def test_only_legacy_installer_lock_files_are_exempt_from_history_replay(self):
        transaction = 'science-transaction-' + '7' * 32
        prefix = rf'C:\fixture\tmp\{transaction}'
        for filename in ('explicit-local.txt', 'locked-environment.yml'):
            argv = [r'C:\fixture\micromamba.exe', 'install', '--file', prefix + '\\' + filename]
            self.assertTrue(bridge.legacy_locked_request({'cmd': argv}))
        for path in (r'C:\fixture\locked-environment.yml', prefix + r'\my-requirements.txt',
                     r'C:\fixture\tmp\science-transaction-fake\explicit-local.txt'):
            self.assertFalse(bridge.legacy_locked_request({'cmd': ['micromamba', 'install', '--file', path]}))
        self.assertFalse(bridge.legacy_locked_request({
            'cmd': ['conda', 'install', '--file', prefix + r'\locked-environment.yml']}))

    def test_owned_tool_and_work_removed_without_touching_sibling(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = manager.cuda_solver.directory(root)
            path.mkdir()
            with self.assertRaises(manager.InstallError):
                manager.cuda_solver.removal_plan(root, manager.safety)
            (path/'owner.json').write_text(json.dumps(manager.cuda_solver.owner(path)))
            (path/'tool/conda-meta').mkdir(parents=True)
            other = root/'envs/other'
            other.mkdir(parents=True)
            manager.safety.remove_tree(manager.cuda_solver.removal_plan(root, manager.safety))
            self.assertFalse(path.exists())
            self.assertTrue(other.is_dir())

    def test_conda_noarch_paths_are_checked_without_rewriting_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            prefix = Path(tmp)
            meta = prefix / 'conda-meta'
            meta.mkdir()
            (meta / 'history').touch()
            for layout in ('lib/python3.14', 'Lib'):
                with self.subTest(layout=layout):
                    installed = f'{layout}/site-packages/sample/a.py'
                    payload = prefix / installed
                    payload.parent.mkdir(parents=True)
                    payload.write_text('fixture')
                    row = {'name': 'sample', 'version': '1.0', 'build': '0',
                           'subdir': 'noarch', 'sha256': 'c' * 64, 'noarch': 'python',
                           'files': [installed], 'paths_data': {'paths': [
                               {'_path': 'site-packages/sample/a.py', 'path_type': 'hardlink',
                                'sha256_in_prefix': records.sha(payload)}]}}
                    record = meta / 'sample-1.0-0.json'
                    record.write_text(json.dumps(row))
                    before = record.read_bytes()
                    self.assertEqual(records.scan(prefix, deep=True)['status'], 'PASS')
                    self.assertEqual(record.read_bytes(), before)
                    payload.write_text('modified')
                    self.assertEqual(records.scan(prefix, deep=True)['counts'], {'modified': 1})
                    row['files'] = ['bin/unrelated']
                    record.write_text(json.dumps(row))
                    self.assertEqual(records.scan(prefix, deep=True)['counts'], {'invalid_record': 1})

    def test_cuda_host_hook_respects_explicit_compiler(self):
        with tempfile.TemporaryDirectory(prefix='science host ') as tmp:
            prefix = Path(tmp)
            compiler = prefix/'bin/x86_64-conda-linux-gnu-c++'
            compiler.parent.mkdir()
            compiler.touch(mode=0o755)
            (prefix/'conda-meta').mkdir()
            (prefix/'conda-meta/cuda-version-12.9-test.json').touch()
            activate = manager.cuda_host_hook(prefix, True)
            deactivate = manager.cuda_host_hook(prefix, False)
            code = activate + 'printf "%s," "$NVCC_CCBIN"\n' + deactivate + 'printf "%s," "${NVCC_CCBIN-unset}"\n'
            code += 'export NVCC_CCBIN=custom\n' + activate + deactivate + 'printf "%s" "$NVCC_CCBIN"\n'
            result = subprocess.check_output(['bash', '-c', code], text=True, env={'PATH':'/usr/bin:/bin'})
            self.assertEqual(result, f'{compiler},unset,custom')
