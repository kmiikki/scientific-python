"""Regression coverage for menu G workers and their durable acceptance report."""
import ctypes
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('science_graphical', ROOT / 'shared/science_graphical.py')
graphical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graphical)


class GraphicalValidationTests(unittest.TestCase):
    def test_shipped_spyder_desktop_skips_headless_session(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'spyder-desktop.json'
            env = {**os.environ, 'QT_QPA_PLATFORM': 'offscreen'}
            native = subprocess.run([sys.executable, '-IB', ROOT / 'shared/science_spyder_desktop.py',
                                     '--output', path], capture_output=True, timeout=15, env=env)
            self.assertEqual(native.returncode, 2, native.stderr)
            report = json.loads(path.read_text())
            self.assertEqual(report['status'], 'SKIP')
            self.assertEqual(report['checks'], {})
            self.assertIn('desktop', report['reason'])

    def review(self, root, answers, worker, cleanup=None):
        output = root / 'graphical.json'
        folder = root / 'private-workspace'
        folder.mkdir()
        with (patch.object(graphical.sys.stdin, 'isatty', return_value=True),
              patch.object(graphical.sys.stdout, 'isatty', return_value=True),
              patch.dict(os.environ, {'DISPLAY': ':test'}),
              patch.object(graphical.tempfile, 'mkdtemp', return_value=str(folder)),
              patch.object(graphical, 'browser_executable', return_value=None),
              patch.object(graphical, 'run_worker', side_effect=worker),
              patch.object(graphical, 'remove_workspace', side_effect=cleanup or graphical.remove_workspace),
              patch('builtins.input', side_effect=answers),
              patch('builtins.print')):
            code = graphical.review(output)
        return code, json.loads(output.read_text())

    def test_completed_results_survive_timeout_skip_and_cleanup_failure(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)

            def work(case, folder, browser):
                saved = json.loads((root / 'graphical.json').read_text())
                if case == 'highgui':
                    self.assertEqual(saved['checks']['Matplotlib QtAgg']['visual'], 'PASS')
                    raise subprocess.TimeoutExpired('worker', 1)
                return 0

            code, report = self.review(root, ['', 'y', '', 's', 's', 's', 's', '', '', 's', 's', 's'],
                                       work, PermissionError('synthetic file lock'))
            self.assertEqual(code, 1)
            self.assertEqual(report['status'], 'FAIL')
            self.assertEqual(report['checks']['Matplotlib QtAgg'], {'automatic': 'PASS', 'visual': 'PASS'})
            self.assertEqual(report['checks']['Plotly'], {'automatic': 'NOT TESTED', 'visual': 'SKIP'})
            self.assertEqual(report['worker_runs']['plotly']['return_code'], 0)
            self.assertEqual(report['worker_runs']['highgui']['error']['type'], 'TimeoutExpired')
            self.assertIsNone(report['worker_runs']['highgui']['return_code'])
            self.assertEqual(report['worker_runs']['video']['status'], 'SKIP')
            self.assertEqual(report['cleanup']['status'], 'FAIL')
            self.assertEqual(Path(report['cleanup']['remaining_directory']), root / 'private-workspace')

    def test_interrupt_preserves_completed_checks_and_cleans_up(self):
        with tempfile.TemporaryDirectory() as name:
            code, report = self.review(Path(name), ['', 'y', '', KeyboardInterrupt()], lambda *args: 0)
            self.assertEqual(code, 2)
            self.assertTrue(report['interrupted'])
            self.assertEqual(report['checks']['Matplotlib QtAgg']['visual'], 'PASS')
            self.assertEqual(report['checks']['OpenCV HighGUI']['visual'], 'SKIP')
            self.assertEqual(report['worker_runs']['highgui']['return_code'], 0)
            self.assertEqual(report['worker_runs']['video']['status'], 'NOT TESTED')
            self.assertEqual(report['cleanup']['status'], 'PASS')

    def test_browser_wait_follows_owned_windows_after_launcher_exit(self):
        child = Mock()
        child.poll.return_value = 0
        pids = {101}
        with (patch.object(graphical, 'browser_windows', side_effect=[[], [202], [202], [], []]) as windows,
              patch.object(graphical.time, 'monotonic', side_effect=[0, .1, .2, .3, .4, 1]),
              patch.object(graphical.time, 'sleep')):
            self.assertEqual(graphical.wait_for_browser(child, lambda: pids), 0)
        self.assertEqual(windows.call_count, 5)
        self.assertTrue(all(call.args == (pids,) for call in windows.call_args_list))

    def test_browser_without_a_window_fails_even_on_zero_exit(self):
        child = Mock()
        child.poll.return_value = 0
        with (patch.object(graphical, 'browser_windows', return_value=[]),
              patch.object(graphical.time, 'monotonic', side_effect=[0, .1, 2]),
              patch.object(graphical.time, 'sleep')):
            with self.assertRaisesRegex(RuntimeError, 'No visible window'):
                graphical.wait_for_browser(child, set, startup_timeout=1)

    @unittest.skipIf(os.name == 'nt', 'Linux browser environment')
    def test_linux_snap_workspace_and_native_browser_environment(self):
        with tempfile.TemporaryDirectory() as name:
            home = Path(name)
            common = home / 'snap/firefox/common'
            common.mkdir(parents=True)
            executable = '/snap/bin/firefox'
            with patch.object(graphical.Path, 'home', return_value=home):
                self.assertEqual(graphical.browser_workspace(executable), common)
                self.assertIsNone(graphical.browser_workspace('/usr/bin/chromium'))
            with (patch.object(graphical, 'isolated_environment') as isolated,
                  patch.object(graphical.subprocess, 'Popen') as launch,
                  patch.object(graphical.os, 'killpg')):
                graphical.run_worker('plotly', common, executable)
            isolated.assert_not_called()
            self.assertIsNone(launch.call_args.kwargs['env'])

    @unittest.skipUnless(os.name == 'nt', 'NTFS sharing semantics')
    def test_cleanup_retries_real_windows_file_lock(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name) / 'private-workspace'
            folder.mkdir()
            stream = (folder / 'locked.tmp').open('wb')
            timer = threading.Timer(.35, stream.close)
            try:
                with self.assertRaises(PermissionError) as locked:
                    (folder / 'locked.tmp').unlink()
                self.assertEqual(locked.exception.winerror, 32)
                timer.start()
                graphical.remove_workspace(folder)
                self.assertFalse(folder.exists())
            finally:
                timer.cancel()
                stream.close()

    @unittest.skipUnless(os.name == 'nt' and os.environ.get('SCIENCE_GRAPHICAL_DESKTOP') == '1',
                         'opt-in actual Windows Chromium desktop test')
    def test_native_private_browser_window_lifecycle(self):
        from ctypes import wintypes

        executable = graphical.browser_executable()
        self.assertIsNotNone(executable)
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        with tempfile.TemporaryDirectory(prefix='science-browser-desktop-') as name:
            root = Path(name)
            sentinel = root / 'sentinel'
            sentinel.mkdir()
            command = [executable, '--user-data-dir=' + str(sentinel / 'browser'), '--no-first-run',
                       '--disable-background-networking', '--disable-component-update',
                       '--no-default-browser-check', '--app=data:text/html,Separate%20test%20session']
            with graphical.windows_job() as (attach, process_ids):
                # The sentinel launcher waits for the parent before it can create its browser.
                launcher = subprocess.Popen([sys.executable, '-IBS', '-c',
                                             'import subprocess,sys\n'
                                             'if sys.stdin.buffer.read(1) == b"1":\n'
                                             '    subprocess.Popen(sys.argv[1:])', *command], stdin=subprocess.PIPE)
                with launcher.stdin:
                    attach(launcher)
                    launcher.stdin.write(b'1')
                self.assertEqual(launcher.wait(15), 0)
                deadline = time.monotonic() + 30
                while not (sentinel_windows := graphical.browser_windows(process_ids())):
                    self.assertLess(time.monotonic(), deadline, 'Separate browser window failed to launch')
                    time.sleep(.1)

                observe = graphical.browser_windows
                for case in graphical.BROWSER_CASES:
                    with self.subTest(case=case):
                        folder = root / case
                        folder.mkdir()
                        first_seen = {}

                        def close_window(pids):
                            windows = observe(pids)
                            for window in windows:
                                seen = first_seen.setdefault(window, time.monotonic())
                                if time.monotonic() - seen >= 1:
                                    self.assertTrue(user32.PostMessageW(window, 0x0010, 0, 0))  # WM_CLOSE
                            return windows

                        with patch.object(graphical, 'browser_windows', side_effect=close_window):
                            self.assertEqual(graphical.run_worker(case, folder, executable), 0)
                        self.assertTrue(first_seen)
                        self.assertTrue(set(sentinel_windows).issubset(observe(process_ids())))
                        graphical.remove_workspace(folder)
                for window in observe(process_ids()):
                    self.assertTrue(user32.PostMessageW(window, 0x0010, 0, 0))
            graphical.remove_workspace(sentinel)


if __name__ == '__main__':
    unittest.main()
