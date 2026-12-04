"""Exercise the Linux Validation launcher with the real Micromamba run command."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import select
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


BUNDLE = Path(__file__).resolve().parents[1] / 'linux'
spec = importlib.util.spec_from_file_location('linux_validation_installer', BUNDLE / 'science-install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


@unittest.skipUnless(sys.platform.startswith('linux'), 'Linux activation wrapper')
class LinuxValidationTests(unittest.TestCase):
    def setUp(self):
        mm = shutil.which('micromamba')
        if not mm:
            self.skipTest('Micromamba executable unavailable')
        if subprocess.check_output([mm, '--version'], text=True).strip() != '2.10.0':
            self.skipTest('Set PATH to Micromamba 2.10.0 for the native launcher regression')
        self.mm = Path(mm)
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.root = self.work / 'root with spaces'
        self.prefix = self.root / 'envs/science'
        (self.prefix / 'conda-meta').mkdir(parents=True)
        (self.prefix / 'conda-meta/history').touch()
        (self.prefix / 'bin').mkdir()
        python = self.prefix / 'bin/python'
        python.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' "$@"\n')
        python.chmod(0o700)
        self.env = installer.m.isolated_env(self.root, self.mm, home=self.work)
        self.env.update(TMPDIR=str(self.work), XDG_CACHE_HOME=str(self.work / 'cache'))

    def script(self, name, source):
        path = self.work / name
        path.write_text(source)
        return path

    def command(self, script, *args):
        return installer.validation_command(self.mm, self.root, self.prefix, script, *args)

    def test_native_activation_live_output_and_input(self):
        hook = self.prefix / 'etc/conda/activate.d'
        hook.mkdir(parents=True)
        (hook / 'fixture.sh').write_text('export SCIENCE_TEST_ACTIVATED=1\n')
        script = self.script('stream test.py', '''
import os
from pathlib import Path
import sys
assert Path(os.environ['CONDA_PREFIX']) == Path(sys.argv[1])
assert Path(os.environ['PATH'].split(os.pathsep)[0]) == Path(sys.argv[1]) / 'bin'
assert os.environ['SCIENCE_TEST_ACTIVATED'] == '1'
print('ready')
assert input() == 'continue'
print('completed', file=sys.stderr)
''')
        with subprocess.Popen(self.command(script, self.prefix), env=self.env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0], 'Output was buffered until exit')
                self.assertEqual(child.stdout.readline().strip(), 'ready')
                _, error = child.communicate('continue\n', timeout=5)
                self.assertEqual(child.returncode, 0, error)
                self.assertIn('completed', error)
            finally:
                if child.poll() is None:
                    child.kill()

    def test_headless_skip_and_rc5_wrapper_failure_on_v(self):
        runtime = {name: {'status': 'PASS'} for name in
                   ('identity', 'packages', 'reporting', 'video_capabilities', 'videos', 'opencl', 'kernel')}
        self.script('science-runtime-check.py', '''
import json, sys
from pathlib import Path
Path(sys.argv[sys.argv.index('--output') + 1]).write_text(%r)
''' % json.dumps({'status': 'PASS', 'checks': runtime}))
        shutil.copyfile(BUNDLE.parent / 'shared/science_spyder_desktop.py', self.work / 'science_spyder_desktop.py')
        shutil.copyfile(BUNDLE.parent / 'shared/science_graphical.py', self.work / 'science_graphical.py')
        inventory = {'counts': {}, 'status': 'PASS', 'payload_audit': {},
                     'timings': {'metadata_seconds': 0, 'payload_seconds': 0}}
        report_path = self.work / 'validation.json'
        with (patch.object(installer, 'BUNDLE', self.work),
              patch.object(installer.m, 'guard_science'),
              patch.object(installer.m.science_config, 'shared', return_value=self.work),
              patch.object(installer.m.record_check, 'scan', return_value=inventory),
              patch.object(installer.tempfile, 'tempdir', self.work),
              patch.object(installer.m, 'isolated_env', return_value={
                  k: v for k, v in self.env.items() if k not in ('DISPLAY', 'WAYLAND_DISPLAY')}),
              contextlib.redirect_stdout(io.StringIO())):
            self.assertEqual(installer.validate_science(self.root, self.mm, {}, report_path, time.monotonic()), 2)
            result = json.loads(report_path.read_text())
            self.assertEqual(result['validation']['stages']['Runtime validation']['status'], 'PASS')
            self.assertEqual(result['validation']['stages']['Spyder automated desktop']['status'], 'SKIP')

            correct = installer.validation_command

            def failing_command(*args):
                command = correct(*args)
                command.insert(3, '--no-capture-output')
                return command

            with patch.object(installer, 'validation_command', side_effect=failing_command):
                self.assertEqual(installer.validate_science(self.root, self.mm, {}, report_path, time.monotonic()), 1)
        result = json.loads(report_path.read_text())
        self.assertEqual(result['validation']['stages']['Spyder automated desktop']['status'], 'FAIL')
        self.assertEqual(result['spyder_desktop']['exit_code'], 2)
        self.assertIn('launch_error', result['spyder_desktop'])
        self.assertEqual(json.loads((self.root / 'science-runtime.json').read_text()), result['runtime'])
        self.assertFalse(list(self.work.glob('science-validation-*')))

    def test_graphical_launcher_failure_replaces_previous_report(self):
        path = self.work / 'graphical.json'
        path.write_text('{"status":"PASS","old":true}')
        for code, worker in ((2, 'raise SystemExit(2)'), (0, """
import sys
from pathlib import Path
Path(sys.argv[-1]).write_text(
    '{"status":"PASS","checks":{},"worker_runs":{},"cleanup":{"status":"PASS"}}')
""")):
            with (self.subTest(code=code),
                  patch.object(installer.m.science_config, 'shared', return_value=self.work),
                  patch.object(installer.m, 'guard_science'),
                  patch.object(installer.m, 'isolated_env', return_value=self.env),
                  contextlib.redirect_stdout(io.StringIO()) as terminal):
                self.script('science_graphical.py', worker)
                self.assertEqual(installer.graphical_validation(self.root, self.mm, path), 1)
                report = json.loads(path.read_text())
                self.assertEqual(report['status'], 'FAIL')
                self.assertEqual(report['exit_code'], code)
                self.assertNotIn('old', report)
                self.assertIn('startup or report failed', terminal.getvalue())

    def test_missing_and_incomplete_probe_reports_are_failures(self):
        path = self.work / 'probe.json'
        for text, code in ((None, 0), ('{"status":"RUNNING"}', 0), ('{"status":"PASS"}', 2)):
            with self.subTest(text=text, code=code):
                if text is not None:
                    path.write_text(text)
                status, result = installer.validation_report(path, code, {0: 'PASS', 2: 'SKIP'})
                self.assertEqual(status, 'FAIL')
                self.assertEqual(result['exit_code'], code)

    def test_interrupt_allows_activated_process_to_clean_up(self):
        script = self.script('cancel.py', '''
import sys
import time
from pathlib import Path
try:
    Path(sys.argv[1]).touch()
    time.sleep(20)
except KeyboardInterrupt:
    Path(sys.argv[2]).touch()
    sys.exit(130)
''')
        ready, clean = self.work / 'ready', self.work / 'clean'
        deadline = time.monotonic() + 8
        def pulse():
            if ready.exists():
                raise KeyboardInterrupt
            self.assertLess(time.monotonic(), deadline, 'Native process did not start')
        with self.assertRaises(KeyboardInterrupt):
            installer.m.validation.run_probe(self.command(script, ready, clean), env=self.env, pulse=pulse)
        self.assertTrue(clean.is_file())


if __name__ == '__main__':
    unittest.main()
