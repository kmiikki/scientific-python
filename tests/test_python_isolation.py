import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(sys.platform.startswith('linux'), 'POSIX interpreter-copy and Bash fixtures')
class PythonIsolation(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.temp = Path(work.name)
        self.prefix = self.temp / 'root/envs/science'
        exe = self.prefix / 'bin/python'
        exe.parent.mkdir(parents=True)
        exe.symlink_to(sys.executable)
        self.exe = exe
        layout = Path('lib') / ('python%d.%d' % sys.version_info[:2]) / 'site-packages'
        self.managed = self.prefix / layout
        self.userbase = self.temp / 'external'
        self.external = self.userbase / layout
        for folder in (self.managed, self.external):
            folder.mkdir(parents=True)
        self.project = self.temp / 'project'
        self.project.mkdir()
        (self.project / 'project_helper.py').write_text('answer = 42\n')
        for module, version in (('same', '1'), ('different', '1')):
            (self.managed / (module + '.py')).write_text(f'__version__={version!r}\n')
        for module, version in (('same', '1'), ('different', '9'), ('outside_only', '1')):
            (self.external / (module + '.py')).write_text(f'__version__={version!r}\n')
        self.env = {'HOME': str(self.temp), 'PATH': os.defpath, 'PYTHONUSERBASE': str(self.userbase),
                    'MAMBA_ROOT_PREFIX': str(self.prefix.parent.parent), 'PYTHONDONTWRITEBYTECODE': '1'}

    def install(self):
        manager = load('isolation_manager', 'linux/science-manager.py')
        for path, data in manager.python_isolation_files(self.prefix):
            if not path.is_file():
                manager.atomic_bytes(path, data, 0o644)

    def probe(self, argv=(), env=None):
        code = ("import importlib.util,json,site; import same,different,project_helper; "
                "print(json.dumps([site.ENABLE_USER_SITE,same.__file__,same.__version__,"
                "different.__file__,different.__version__,importlib.util.find_spec('outside_only') is not None,"
                "project_helper.answer]))")
        return json.loads(subprocess.check_output([*argv, self.exe, '-c', code], cwd=self.project,
                                                  env=self.env if env is None else env, text=True))

    def verify_isolated(self, evidence):
        self.assertEqual(evidence, [False, str(self.managed / 'same.py'), '1',
                                    str(self.managed / 'different.py'), '1', False, 42])

    def test_baseline_and_direct_prefix_startup(self):
        evidence = self.probe()
        self.assertEqual(evidence, [True, str(self.external / 'same.py'), '1',
                                    str(self.external / 'different.py'), '9', True, 42])
        (self.external / 'startup.pth').write_text(
            'import pathlib; pathlib.Path(' + repr(str(self.temp / 'external-code-ran')) + ').touch()\n')
        self.install()
        self.verify_isolated(self.probe())
        self.assertFalse((self.temp / 'external-code-ran').exists())

    def test_actual_micromamba_run_restores_contaminated_environment(self):
        mm = os.environ.get('SCIENCE_TEST_MICROMAMBA') or shutil.which('micromamba')
        if not mm:
            self.skipTest('Micromamba required for native activation and run')
        (self.prefix / 'conda-meta').mkdir()
        (self.prefix / 'conda-meta/history').touch()
        self.install()
        env = self.env | {'PYTHONPATH': str(self.external), 'PYTHONHOME': '/nonexistent-home', 'PYTHONNOUSERSITE': ''}
        self.verify_isolated(self.probe([mm, 'run', '-n', 'science'],env))
        shell = '''
eval "$("$1" shell hook --shell bash --root-prefix "$MAMBA_ROOT_PREFIX")"
micromamba activate science
[[ $PYTHONNOUSERSITE == 1 && -z $PYTHONHOME && -z $PYTHONPATH && -z $PYTHONUSERBASE ]] || exit 31
micromamba deactivate
[[ -v PYTHONNOUSERSITE && -z $PYTHONNOUSERSITE ]] || exit 32
[[ $PYTHONHOME == /nonexistent-home && $PYTHONPATH == "$2" && $PYTHONUSERBASE == "$3" ]] || exit 33
'''
        subprocess.run(['bash','--noprofile','--norc','-c',shell,'test',mm,self.external,self.userbase],
                       env=env,cwd=self.project,check=True,capture_output=True)

    def test_idempotence_and_foreign_policy_guard(self):
        self.install()
        files = [self.prefix / 'pyvenv.cfg', self.prefix / 'etc/conda/env_vars.d/scientific-python.json']
        earlier = [(p.read_bytes(), p.stat().st_mtime_ns) for p in files]
        self.install()
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in files], earlier)
        state = self.prefix / 'conda-meta/state'
        state.parent.mkdir()
        state.write_text('{"env_vars":{"PYTHONPATH":"/foreign"}}')
        with self.assertRaisesRegex(RuntimeError, 'Conflicting Science Python isolation variable'):
            self.install()
        self.assertEqual([(p.read_bytes(), p.stat().st_mtime_ns) for p in files], earlier)

    def test_resolved_origins_and_namespace_members(self):
        acceptance = load('provenance_test', 'shared/science_python_acceptance.py')
        good = self.managed / 'namespace'
        bad = self.external / 'namespace'
        good.mkdir(); bad.mkdir()
        with patch.object(sys, 'path', [str(self.managed), str(self.external), *sys.path]):
            with self.assertRaises(acceptance.ExternalOrigin) as observed:
                acceptance.managed_import('namespace', self.prefix)
        self.assertIn(bad, observed.exception.origins)
