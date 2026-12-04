"""Exercise the Ubuntu optional-package menu without touching a user environment."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'linux'
spec = importlib.util.spec_from_file_location('optional_package_installer', BUNDLE / 'science-install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
manager = installer.m
config = manager.science_config


class OptionalPackageTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix='science-optional-tests-')
        self.addCleanup(workspace.cleanup)
        self.work = Path(workspace.name)
        self.env = patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.work / 'config')})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.path = config.active_path()
        self.defaults = config.initialize(BUNDLE)

    def menu(self, *answers, cuda=False, fresh=False):
        output = []
        reader = iter(answers)
        with patch.object(manager, 'has_nvidia_device', return_value=cuda):
            install = installer.select_optional_packages(lambda _: next(reader), output.append, fresh=fresh)
        return install, '\n'.join(output)

    def test_cpu_saves_exact_backup_and_repeated_selection_is_read_only(self):
        before = self.path.read_bytes()
        install, output = self.menu('1')
        self.assertTrue(install)
        self.assertIn('Configured PyTorch backend: NONE', output)
        self.assertTrue(output.endswith('PyTorch CPU selected.'))
        self.assertEqual(config.read_json(self.path)['ScientificPackages'],
                         self.defaults['ScientificPackages'] + ["pytorch[build='cpu*']"])
        backup, = self.path.parent.glob('science-release.optional-*.json')
        self.assertEqual(backup.read_bytes(), before)
        mtime = self.path.stat().st_mtime_ns
        self.assertTrue(self.menu('1')[0])
        self.assertEqual(self.path.stat().st_mtime_ns, mtime)
        self.assertEqual(list(self.path.parent.glob('science-release.optional-*.json')), [backup])

    def test_cuda_switch_preserves_pytorch_version_channel_and_other_requests(self):
        value = self.defaults
        value['Channels'].append('my-lab')
        value['ScientificPackages'] += ['my-lab::package=1', 'conda-forge::pytorch>=2.13,<=2.14', 'torchvision']
        self.path.write_text(json.dumps(value))
        self.assertTrue(self.menu('1')[0])
        self.assertTrue(self.menu('2', cuda=True)[0])
        after = config.read_json(self.path)
        self.assertEqual(after['Channels'], value['Channels'])
        self.assertEqual(after['ScientificPackages'], value['ScientificPackages'][:-2] +
                         ["conda-forge::pytorch>=2.13,<=2.14[build='cuda*']", 'torchvision'])

    def test_back_unavailable_cuda_and_declined_removal_keep_bytes(self):
        self.assertTrue(self.menu('1')[0])
        before = self.path.read_bytes()
        self.assertFalse(self.menu('r', '')[0])
        install, output = self.menu('2', 'q')
        self.assertFalse(install)
        self.assertIn('CUDA requires a working NVIDIA driver', output)
        self.assertEqual(self.path.read_bytes(), before)

    def test_cuda_device_probe_runs_after_selection(self):
        output = []
        with patch.object(manager, 'has_nvidia_device', return_value=True) as probe:
            def choose_cuda(_):
                probe.assert_not_called()
                self.assertFalse(any(line.startswith('NVIDIA CUDA device') for line in output))
                return '2'

            self.assertTrue(installer.select_optional_packages(choose_cuda, output.append, fresh=True))
            probe.assert_called_once_with()
        self.assertTrue(any(line.startswith('NVIDIA CUDA device detected.') for line in output))

    def test_removal_preserves_other_requests_and_does_not_start_install(self):
        value = self.defaults
        value['ScientificPackages'] += ["pytorch[version='>=2.13',build='cpu*']", 'torchvision=1']
        self.path.write_text(json.dumps(value))
        self.assertFalse(self.menu('r', 'yes')[0])
        self.assertEqual(config.read_json(self.path)['ScientificPackages'], value['ScientificPackages'][:-2] + ['torchvision=1'])

    def test_explicit_build_conflict_is_not_silently_replaced(self):
        self.defaults['ScientificPackages'] += ["pytorch[version='2.13.0',build='cpu_mkl_py314_0']"]
        self.path.write_text(json.dumps(self.defaults))
        original = self.path.read_bytes()
        with self.assertRaisesRegex(config.ConfigError, 'explicit build constraint'):
            self.menu('2', cuda=True)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(list(self.path.parent.glob('science-release.optional-*.json')))

    def test_configuration_changes_during_prompt_are_preserved(self):
        def edit_then_choose(_):
            self.path.write_bytes(self.path.read_bytes() + b'\n')
            return '1'
        with patch.object(manager, 'has_nvidia_device', return_value=False):
            with self.assertRaisesRegex(config.ConfigError, 'changed during review'):
                installer.select_optional_packages(edit_then_choose, lambda _: None)
        self.assertEqual(config.read_json(self.path), self.defaults)

    def test_main_menu_routes_to_optional_action_and_rejects_redirected_input(self):
        result = subprocess.run(['bash', str(BUNDLE / '00-menu.sh')], input='O\nQ\n',
                                capture_output=True, text=True, check=True)
        self.assertIn('O  Configure optional packages and install/update', result.stdout)
        self.assertIn('Open an interactive terminal to review the package manager plan', result.stderr)

    def run_install(self, root, answers, runner, *, cuda=False, preflight=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        binary = root / 'bin/micromamba'
        settings = {'driver': '13.2', 'architecture': '12.0', 'runtime_limit': '13.3',
                    'overrides': {}, 'minor_limit': None}
        ask = installer.ask
        with ExitStack() as stack:
            for boundary in (
                redirect_stdout(stdout), redirect_stderr(stderr),
                patch.object(sys.stdin, 'isatty', return_value=True),
                patch.object(stdout, 'isatty', return_value=True),
                patch.object(sys, 'argv', ['science-install.py', 'install']),
                patch.object(Path, 'home', return_value=self.work),
                patch('builtins.input', side_effect=answers),
                patch.object(installer, 'ask', side_effect=lambda prompt, default=None, reader=None:
                             ask(prompt, default, reader or input)),
                patch.object(manager, 'platform_guard'),
                patch.object(installer, 'detect', return_value={'prior': []}),
                patch.object(installer, 'select', return_value=('Existing', root, binary)),
                patch.object(installer, 'ensure_micromamba', return_value=(binary, '2.10.0')),
                patch.object(installer, 'preflight', side_effect=preflight), patch.object(installer, 'summary'),
                patch.object(installer, 'diagnostics'), patch.object(installer, 'recheck_usage', return_value=True),
                patch.object(installer, 'logged_runner', side_effect=runner),
                patch.object(manager, 'using_science', return_value=False),
            ):
                stack.enter_context(boundary)
            probe = stack.enter_context(patch.object(manager, 'has_nvidia_device', return_value=cuda))
            compatibility = stack.enter_context(patch.object(manager, 'cuda_solver_settings', return_value=settings))
            code = installer.main()
        return code, stdout.getvalue(), stderr.getvalue(), probe, compatibility

    def test_fresh_default_clears_saved_cuda_and_keeps_other_requests(self):
        self.assertTrue(self.menu('2', cuda=True)[0])
        value = config.read_json(self.path)
        value['ScientificPackages'].append('pytest')
        self.path.write_text(json.dumps(value))
        original = self.path.read_bytes()
        proceed, output = self.menu('2', '', fresh=True)
        self.assertTrue(proceed)
        self.assertIn('CUDA requires a working NVIDIA driver', output)
        self.assertTrue(output.endswith('No PyTorch selected.'))
        self.assertEqual(config.read_json(self.path)['ScientificPackages'], self.defaults['ScientificPackages'] + ['pytest'])
        self.assertTrue(any(path.read_bytes() == original for path in self.path.parent.glob('science-release.optional-*.json')))

    def test_update_keeps_active_requests_and_recovers_snapshot_only_if_missing(self):
        root = self.work / 'existing'
        (root / 'envs/science').mkdir(parents=True)
        support = root / 'share/scientific-python'
        support.mkdir(parents=True)
        snapshot = support / 'science-release.json'
        snapshot.write_text(json.dumps(self.defaults | {
            'ScientificPackages': self.defaults['ScientificPackages'] + ["pytorch[build='cuda*']"]}))
        self.path.unlink()
        recovered = config.initialize(BUNDLE, root=root)
        self.assertEqual(config.pytorch_backend(recovered['ScientificPackages']), 'cuda')
        self.assertTrue(self.menu('1')[0])
        original = config.effective(BUNDLE)
        with patch.object(manager, 'owned_science', return_value=True):
            result = self.run_install(root, ['n'], lambda *_: self.fail('Unexpected solver invocation'),
                                      preflight=RuntimeError('Reached update'))
            self.assertEqual(result[0], 1)
            self.assertIn('Reached update', result[2])
        active = config.effective(BUNDLE)
        self.assertCountEqual(active['ScientificPackages'], original['ScientificPackages'])
        self.assertEqual(active['Channels'], original['Channels'])
        self.assertEqual(config.pytorch_backend(active['ScientificPackages']), 'cpu')

    def cuda_runner(self, virtual, solve=None, capabilities='12.0\n', driver=True):
        def runner(argv, env=None, **_):
            if Path(argv[0]).name == 'nvidia-smi':
                if argv[1] == '--query':
                    xml = '<driver_version>595.99.02</driver_version><cuda_version>13.2</cuda_version>'
                    return subprocess.CompletedProcess(argv, 0 if driver else 1, xml, '')
                return subprocess.CompletedProcess(argv, 0, capabilities, '')
            if argv[1] == 'info':
                return subprocess.CompletedProcess(argv, 0, json.dumps({'virtual packages': virtual(env)}), '')
            self.assertIsNotNone(solve, 'Solver must not start')
            return solve(argv, env)
        return runner

    def test_cuda_uses_native_virtual_packages_when_they_match_hardware(self):
        runner = self.cuda_runner(lambda _: ['__cuda=13.2=0', '__cuda_arch=9.0=0'],
                                  capabilities='12.0\n9.0\n')
        with patch.object(manager.shutil, 'which', return_value='/inert/nvidia-smi'):
            settings = manager.cuda_solver_settings('micromamba', self.work, runner, {})
        self.assertEqual(settings['overrides'], {})
        self.assertEqual(settings['architecture'], '9.0')

    def test_cuda_overrides_use_verified_hardware_and_stay_in_subprocesses(self):
        for supports_architecture in (False, True):
            with self.subTest(supports_architecture=supports_architecture):
                seen = []

                def virtual(env):
                    seen.append(dict(env))
                    packages = ['__cuda=' + env.get('CONDA_OVERRIDE_CUDA', '12.9') + '=0']
                    if supports_architecture and 'CONDA_OVERRIDE_CUDA_ARCH' in env:
                        packages.append('__cuda_arch=' + env['CONDA_OVERRIDE_CUDA_ARCH'] + '=0')
                    return packages

                with patch.object(manager.shutil, 'which', return_value='/inert/nvidia-smi'):
                    original = {}
                    settings = manager.cuda_solver_settings('micromamba', self.work, self.cuda_runner(virtual), original)
                self.assertEqual(original, {})
                self.assertEqual(seen, [{}, {'CONDA_OVERRIDE_CUDA': '13.2'}])
                self.assertEqual(settings['driver'], '13.2')
                self.assertNotIn('CONDA_OVERRIDE_CUDA_ARCH', settings['overrides'])

    def test_cuda_rejects_incorrect_architecture_and_missing_driver(self):
        for runner, reason in [
            (self.cuda_runner(lambda _: ['__cuda=13.2=0', '__cuda_arch=12.1=0']), 'disagrees'),
            (self.cuda_runner(lambda env: ['__cuda=13.2=0', '__cuda_arch=12.1=0']
                              if env else ['__cuda=12.9=0']), 'different from'),
            (self.cuda_runner(lambda _: [], driver=False), 'could not be verified'),
            (self.cuda_runner(lambda _: []), 'verify the NVIDIA driver'),
            (self.cuda_runner(lambda _: [], capabilities='[Not Supported]'), 'could not be verified'),
        ]:
            with self.subTest(reason=reason), patch.object(manager.shutil, 'which', return_value='/inert/nvidia-smi'):
                with self.assertRaisesRegex(manager.InstallError, reason):
                    manager.cuda_solver_settings('micromamba', self.work, runner, {})

    def test_cuda_rejects_other_runtime_majors_and_unsupported_gpu(self):
        settings = {'driver': '13.2', 'runtime_limit': '13.3', 'minor_limit': '14', 'architecture': '12.0'}
        with self.assertRaisesRegex(manager.InstallError, 'GPU compute capability'):
            manager.assert_cuda_solution({'cuda-arch': {'version': '12.1'}}, settings)
        with self.assertRaisesRegex(manager.InstallError, 'exceeds'):
            manager.assert_cuda_solution({'cuda-arch': {'version': '12.0'}, 'cuda-version': {'version': '14.0'}},
                                         settings)


if __name__ == '__main__':
    unittest.main()
