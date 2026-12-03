import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('science_cuda_windows', ROOT / 'shared/science_cuda_windows.py')
cuda = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cuda)


def completed(code=0, stdout='', stderr=''):
    return subprocess.CompletedProcess([], code, stdout, stderr)


class CudaWindowsTests(unittest.TestCase):
    def setUp(self):
        trial = tempfile.TemporaryDirectory()
        self.addCleanup(trial.cleanup)
        self.work = Path(trial.name)
        self.toolchain = cuda.WindowsCudaToolchain(self.work / 'science')

    def files(self, root, names):
        for name in names:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def developer_environment(self):
        tools = self.work / 'MSVC/14.44.35207'
        sdk = self.work / 'SDK'
        release = '10.0.26100.0'
        self.files(tools, ('bin/Hostx64/x64/cl.exe', 'bin/Hostx64/x64/link.exe', 'include/vcruntime.h', 'lib/x64/libcmt.lib'))
        self.files(sdk, [f'Include/{release}/{part}' for part in
                         ('um/Windows.h', 'shared/sdkddkver.h', 'ucrt/corecrt.h')])
        self.files(sdk, [f'Lib/{release}/{part}' for part in ('um/x64/kernel32.lib', 'ucrt/x64/ucrt.lib')])
        headers = [tools / 'include', *(sdk / 'Include' / release / part for part in ('um', 'shared', 'ucrt'))]
        libs = [tools / 'lib/x64', *(sdk / 'Lib' / release / part for part in ('um/x64', 'ucrt/x64'))]
        return tools, release, {'VCTOOLSINSTALLDIR': str(tools), 'WINDOWSSDKDIR': str(sdk),
                                'WINDOWSSDKVERSION': release + '\\',
                                'INCLUDE': os.pathsep.join(map(str, headers)), 'LIB': os.pathsep.join(map(str, libs))}

    def test_science_nvcc_required_even_with_a_system_nvcc(self):
        self.files(self.work / 'system', ('nvcc.exe',))
        with patch.dict(os.environ, {'PATH': str(self.work / 'system')}), patch.object(cuda, 'captured') as invoke:
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.detect_nvcc(self.work)
            invoke.assert_not_called()
        self.assertEqual(problem.exception.fields['error_code'], 'nvcc_missing')
        self.assertEqual(problem.exception.fields['status'], 'BLOCKED')

    def test_initialized_environment_requires_matching_headers_and_libraries(self):
        tools, release, values = self.developer_environment()
        values.update(PATH=str(self.work / 'system'), CL='/options', NVCC_PREPEND_FLAGS='--unsafe')
        with patch.dict(os.environ, values, clear=True), patch.object(self.toolchain, 'install_paths') as discovery:
            selected, sdk, child = next(self.toolchain.candidates(self.work))
            discovery.assert_not_called()
            self.assertEqual((selected, sdk), (tools, release))
            self.assertEqual(self.toolchain.report['visual_studio']['source'], 'initialized')
            self.assertEqual(Path(child['PATH'].split(os.pathsep)[0]), self.toolchain.nvcc.parent)
            self.assertEqual(child['INCLUDE'], values['INCLUDE'])
            self.assertEqual(child['LIB'], values['LIB'])
            self.assertNotIn('CL', child)
            self.assertNotIn('NVCC_PREPEND_FLAGS', child)
            self.assertEqual(os.environ['CL'], '/options')
        self.assertEqual(cuda.developer_tools({**values, 'LIB': str(tools / 'lib/x64')}), (tools, None))

    def test_vswhere_accepts_all_editions_and_sorts_all_valid_installations(self):
        self.files(self.work, (cuda.INSTALLER,))
        rows = []
        for index, edition in enumerate(('Community', 'Professional', 'Enterprise', 'BuildTools')):
            path = self.work / edition
            path.mkdir()
            rows.append({'installationPath': str(path), 'installationVersion': f'17.{index}.0',
                         'productId': 'Microsoft.VisualStudio.Product.' + edition})
        rows.append({'installationPath': str(self.work), 'installationVersion': '18.0.0', 'isComplete': False})
        with patch.dict(os.environ, {'ProgramFiles(x86)': str(self.work)}, clear=True):
            with patch.object(cuda, 'captured', return_value=completed(stdout=json.dumps(rows))) as run:
                self.assertEqual([x[2] for x in self.toolchain.install_paths(self.work)],
                                 ['BuildTools', 'Enterprise', 'Professional', 'Community'])
                self.assertEqual(run.call_args.args[0][:4], [self.work / cuda.INSTALLER, '-all', '-products', '*'])
            for output, code in [('[]', 'visual_studio_missing'), ('no JSON', 'visual_studio_discovery_failed'),
                                 (json.dumps(rows[-1:]), 'visual_studio_installation_invalid')]:
                with self.subTest(code=code), patch.object(cuda, 'captured', return_value=completed(stdout=output)):
                    with self.assertRaises(cuda.CudaProbeError) as problem:
                        self.toolchain.install_paths(self.work)
                    self.assertEqual(problem.exception.fields['error_code'], code)

    def test_unavailable_vs_ms_tools_and_sdk_are_distinct(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(cuda.CudaProbeError) as problem:
            self.toolchain.install_paths(self.work)
        self.assertEqual(problem.exception.fields['error_code'], 'visual_studio_missing')
        installation = [(self.work, '17.14.0', 'BuildTools')]
        with patch.dict(os.environ, {}, clear=True), patch.object(self.toolchain, 'detect_nvcc'), \
                patch.object(self.toolchain, 'install_paths', return_value=installation):
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.compile([self.toolchain.nvcc], self.work, ptx=False)
            self.assertEqual(problem.exception.fields['error_code'], 'msvc_missing')
            self.files(self.work, (cuda.VCVARS, cuda.TOOLS / '14.44.35207/bin/Hostx64/x64/cl.exe'))
            with patch.object(self.toolchain, 'initialize', side_effect=cuda.sdk_missing()):
                with self.assertRaises(cuda.CudaProbeError) as problem:
                    self.toolchain.compile([self.toolchain.nvcc], self.work, ptx=False)
                self.assertEqual(problem.exception.fields['error_code'], 'windows_sdk_missing')
                self.assertEqual(problem.exception.fields['status'], 'BLOCKED')

    def test_retry_older_msvc_and_keep_native_and_ptx_results_separate(self):
        newer = self.work / '14.50.0'
        older = self.work / '14.44.0'
        compiler_env = {'PATH': 'private sentinel'}
        candidates = [(tools, '10.0.1.0', compiler_env) for tools in (newer, older)]
        nvcc = [self.toolchain.nvcc, '--some-test-flag']
        exe = self.work / 'test.exe'
        with patch.object(self.toolchain, 'detect_nvcc'), \
                patch.object(self.toolchain, 'candidates', side_effect=lambda _: iter(candidates)) as discover, \
                patch.object(cuda, 'captured', side_effect=[
                    completed(2, stderr='error: unsupported Microsoft Visual Studio version'),
                    completed(), completed(stdout='verified 16 GPU values'),
                    completed(), completed(11, stderr='failed (222): private path sentinel'),
                ]) as run:
            native, ptx = self.work / 'native', self.work / 'ptx'
            native.mkdir()
            ptx.mkdir()
            self.toolchain.compile_and_run(nvcc, exe, native, ptx=False)
            self.assertEqual(self.toolchain.report['native_execution']['status'], 'PASS')
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.compile_and_run(nvcc, exe, ptx, ptx=True)
            self.assertEqual(self.toolchain.report['ptx_compile']['status'], 'PASS')
            self.assertEqual(problem.exception.fields['error_code'], 'ptx_unsupported_by_driver')
            self.assertIn('private path sentinel', str(problem.exception))
            self.assertNotIn('private path sentinel', json.dumps(problem.exception.fields))
            discover.assert_called_once()
            for call, tools in zip((0, 1, 3), (newer, older, older)):
                self.assertEqual(run.call_args_list[call].args[0],
                                 [nvcc[0], '-ccbin', tools / 'bin/Hostx64/x64/cl.exe', nvcc[1]])
            self.assertEqual(run.call_args_list[4].kwargs['env']['CUDA_CACHE_PATH'], str(ptx / 'jit-cache'))
            self.assertNotIn('CUDA_CACHE_PATH', compiler_env)

    def test_failed_setup_timed_out_compiler_and_bad_gpu_values(self):
        environment = {'SYSTEMROOT': str(self.work), 'PATH': 'base', 'INCLUDE': 'wrong'}
        with patch.object(cuda, 'captured', return_value=completed(7, stderr='error: local build tool path')) as run:
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.initialize(self.work / cuda.VCVARS, '14.44.0', self.work, environment)
            self.assertEqual(problem.exception.fields['error_code'], 'compiler_environment_failed')
            self.assertEqual(problem.exception.fields['return_code'], 7)
            self.assertNotIn('local build tool path', json.dumps(problem.exception.fields))
            self.assertNotIn('INCLUDE', run.call_args.kwargs['env'])
        with patch.object(cuda, 'captured', side_effect=subprocess.TimeoutExpired('private argv', 10)):
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.run('native_compile', ['nvcc'], self.work, {}, 10)
            self.assertEqual(problem.exception.fields['error_code'], 'native_compile_timeout')
            self.assertNotIn('private argv', json.dumps(problem.exception.fields))
        with patch.object(self.toolchain, 'compile', return_value={}), \
                patch.object(cuda, 'captured', return_value=completed(stdout='bad result')):
            with self.assertRaises(cuda.CudaProbeError) as problem:
                self.toolchain.compile_and_run([], self.work / 'test.exe', self.work, ptx=False)
            self.assertEqual(problem.exception.fields['error_code'], 'cuda_result_incorrect')

    def test_incompatible_toolchain_and_source_compilation_failure_have_different_states(self):
        tools = self.work / '14.50.0'
        for error, status, code in [
            ('unsupported Microsoft Visual Studio version', 'BLOCKED', 'msvc_incompatible'),
            ('fatal: could not compile source', 'FAIL', 'nvcc_compilation_failed'),
        ]:
            with self.subTest(code=code), patch.object(self.toolchain, 'detect_nvcc'), \
                    patch.object(self.toolchain, 'candidates', return_value=iter([(tools, '10.0.1.0', {})])), \
                    patch.object(cuda, 'captured', return_value=completed(2, stderr=error)):
                with self.assertRaises(cuda.CudaProbeError) as problem:
                    self.toolchain.compile([self.toolchain.nvcc], self.work, ptx=False)
                self.assertEqual(problem.exception.fields['status'], status)
                self.assertEqual(problem.exception.fields['error_code'], code)
                self.assertEqual(self.toolchain.report['msvc']['version'], tools.name)

    @unittest.skipUnless(os.name == 'nt', 'Windows process-tree cancellation requires a Job Object')
    def test_captured_timeout_reaps_descendants(self):
        marker = self.work / 'descendant-survived'
        started = self.work / 'descendant-started'
        descendant = ("import sys,time; from pathlib import Path; Path(sys.argv[1]).touch(); "
                      "time.sleep(4); Path(sys.argv[2]).touch()")
        command = [sys.executable, '-IBS', '-c', 'import subprocess,sys; subprocess.call(sys.argv[1:])',
                   sys.executable, '-IBS', '-c', descendant, started, marker]
        with self.assertRaises(subprocess.TimeoutExpired):
            cuda.captured(command, cwd=self.work, env=os.environ.copy(), timeout=2)
        self.assertTrue(started.exists())
        time.sleep(2.5)
        self.assertFalse(marker.exists())

    @unittest.skipUnless(importlib.util.find_spec('packaging'), 'Windows runtime probe requires packaging')
    def test_profiles_keep_cuda_runtime_independent_and_continue_after_blocked_development(self):
        config = self.work / 'ScientificPython/science-release.json'
        config.parent.mkdir()
        for requests, quick, blocked in [([], False, False), (['pytorch-cpu'], False, False),
                                          (['pytorch-gpu'], True, False), (['pytorch-gpu'], False, True)]:
            with self.subTest(requests=requests, quick=quick):
                config.write_text(json.dumps({'ScientificPackages': requests}), encoding='utf-8')
                with patch.dict(os.environ, {'LOCALAPPDATA': str(self.work)}):
                    runtime = runpy.run_path(str(ROOT / 'windows/science-runtime-check.py'))
                packages = runtime['_package_report']
                with patch.object(packages, 'pytorch_probe', return_value={'compute_capability': [8, 6]}) as torch, \
                        patch.object(packages, 'windows_cuda_tools', return_value=cuda) as discover, \
                        patch.object(packages, 'cuda_compiler_probe', side_effect=cuda.sdk_missing()) as probe, \
                        patch.object(packages, 'reporting_probe', return_value={'status': 'PASS'}) as reporting, \
                        patch.object(packages, 'spyder_kernel_probe', return_value=True), \
                        contextlib.redirect_stderr(io.StringIO()), patch('builtins.print'):
                    result = runtime['checks'](self.work, quick=quick, progress=lambda _: None)
                self.assertEqual(torch.called, bool(requests))
                self.assertEqual(discover.called, blocked)
                self.assertEqual(probe.called, blocked)
                self.assertEqual(reporting.called, not quick)
                if blocked:
                    for name in ('cuda_development', 'cuda_ptx_jit'):
                        self.assertEqual(result['checks'][name]['status'], 'BLOCKED')
                    self.assertEqual(result['checks']['pytorch_backend']['status'], 'PASS')
                    self.assertEqual(result['optional']['cuda_toolchain']['stages']['windows_sdk']['status'], 'BLOCKED')
                    self.assertEqual(result['checks']['spyder_kernels_console']['status'], 'PASS')
                else:
                    self.assertNotIn('cuda_development', result['checks'])


if __name__ == '__main__':
    unittest.main()
