"""Focused tests for the CUDA fallback trust boundary and lifecycle."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bridge = load('bridge_test', 'shared/science_conda_bridge.py')
manager = load('cuda_manager_test', 'linux/science-manager.py')


class CudaFallbackTests(unittest.TestCase):
    def test_virtual_packages_attest_both_hardware_values(self):
        packages = {'virtual_pkgs': [['__cuda', '13.2', '0'], ['__cuda_arch', '12.0', '0']]}
        bridge.verify_hardware(packages, '13.2', '12.0')
        for driver, arch in (('13.4', '12.0'), ('13.2', '12.1')):
            with self.assertRaises(ValueError):
                bridge.verify_hardware(packages, driver, arch)
        with self.assertRaises(ValueError):
            bridge.verify_hardware({'virtual_pkgs': packages['virtual_pkgs'][:1]}, '13.2', '12.0')

    def test_native_rows_must_match_verified_link_and_unlink_metadata(self):
        prefix = Path('/tmp/test-science')
        channel = 'https://conda.anaconda.org/conda-forge'
        old = dict(name='sample', version='1.0', build='0', subdir='linux-64', sha256='0'*64)
        new = dict(old, version='2.0', sha256='1'*64, url=channel+'/linux-64/sample-2.0-0.conda')
        action = dict(name='sample', version='2.0', build_string='0', platform='linux-64',
                      base_url=channel, dist_name='sample-2.0-0')
        plan = dict(success=True, prefix=str(prefix), actions={'LINK':[action], 'FETCH':[new],
                    'UNLINK':[dict(action, version='1.0')]})
        actual = bridge.normalize(plan, prefix, [old])
        self.assertEqual(actual['actions']['LINK'], [new])
        self.assertEqual(actual['actions']['UNLINK'], [old])
        with self.assertRaises(ValueError):
            bridge.normalize(plan, prefix, [], [new])
        with self.assertRaises(ValueError):
            bridge.normalize(plan, prefix, [old], [dict(new, sha256='2'*64)])
        action['base_url'] = 'https://other.invalid/channel'
        with self.assertRaises(ValueError):
            bridge.normalize(plan, prefix, [old])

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

    def test_conda_noarch_paths_preserve_installed_inventory_and_digests(self):
        for root in ('lib/python3.14', 'Lib'):
            installed=f'{root}/site-packages/sample/a.py'
            digest='f'*64
            row={'noarch':'python','files':[installed], 'paths_data':{'paths':[
                {'_path':'site-packages/sample/a.py','path_type':'hardlink','sha256_in_prefix':digest}]}}
            result=bridge.canonical_installed_paths(row)
            self.assertEqual(result['paths_data']['paths'],[
                {'_path':installed,'path_type':'hardlink','sha256_in_prefix':digest}])
            self.assertIs(bridge.canonical_installed_paths(result),result)
            with self.assertRaises(ValueError):
                bridge.canonical_installed_paths({**row,'files':['bin/unrelated']})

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
