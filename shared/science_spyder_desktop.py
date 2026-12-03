"""Run from an activated Science Python in a graphical desktop session.

Uses a private home, Spyder profile, working directory and synthetic script.
The frontend, editor, F5 run action, debugger, QtWebEngine and kernel are real.
"""
import contextlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback

spec = importlib.util.spec_from_file_location('science_graphical', Path(__file__).with_name('science_graphical.py'))
graphical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graphical)


def install_driver(folder, CONF):
    CONF.set('main', 'prompt_on_exit', False)
    CONF.set('main', 'show_internal_errors', False)
    CONF.set('debugger', 'pdb_stop_first_line', True)
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from qtpy.QtWebEngineWidgets import QWebEngineView
    from spyder.app.mainwindow import MainWindow
    from spyder.api.plugins import Plugins
    from spyder.plugins.ipythonconsole.widgets.client import ClientWidget
    if os.name == 'nt':
        from spyder.plugins.ipythonconsole.widgets.mixins import CachedKernelMixin

        get_kernel = CachedKernelMixin.get_cached_kernel

        def start_kernel(console, kernel_spec, cache=True):
            # The private desktop run needs live kernels but no speculative spare.
            # Spyder can block in the spare kernel's synchronous shutdown on Windows.
            return get_kernel(console, kernel_spec, cache=False)

        CachedKernelMixin.get_cached_kernel = start_kernel

    results = {}
    report = folder / 'results.json'
    def record(name, value):
        results[name] = value
        report.write_text(json.dumps(results, indent=2))
    show_error = ClientWidget.show_kernel_error
    def report_kernel_error(client, error):
        record('kernel_start_error', str(error))
        print('Spyder reported a kernel start error.', flush=True)
        return show_error(client, error)
    ClientWidget.show_kernel_error = report_kernel_error
    original = MainWindow.__init__
    def initialize(window, *args, **kwargs):
        original(window, *args, **kwargs)
        def steps():
            assert window.isVisible() and not window.is_setting_up
            record('startup', 'PASS')
            script = folder / 'example.py'
            ran = folder / 'executed'
            console_file = folder / 'console'
            restarted = folder / 'restarted'
            script.write_text('from pathlib import Path\na = 20\nb = 22\ntotal = a + b\n'
                              + f'Path({str(ran)!r}).write_text(str(total))\n')
            editor = window.get_plugin(Plugins.Editor)
            ipy = window.get_plugin(Plugins.IPythonConsole)
            help_plugin = window.get_plugin(Plugins.Help)
            executor = window.get_plugin(Plugins.Run).get_container()
            def shell():
                return ipy.get_current_shellwidget()
            yield 'kernel ready', lambda: shell() is not None and shell().spyder_kernel_ready
            def command_file(path):
                return ("import os; from pathlib import Path; "
                        + f"Path({str(path)!r}).write_text(str(os.getpid()) + ':42')")
            shell().execute(command_file(console_file))
            yield 'command in console', console_file.is_file
            assert console_file.read_text().endswith(':42')
            record('console', 'PASS')
            editor.load(str(script))
            yield 'editor opened file', lambda: editor.get_current_filename() == str(script)
            assert 'total = a + b' in editor.get_current_editor().toPlainText()
            editor.get_current_editor().setFocus()
            executor.run_action.trigger()
            yield 'editor Run file / F5 and return to the prompt', lambda: ran.is_file() and not shell()._executing
            assert ran.read_text() == '42'
            record('editor_run', 'PASS')
            ran.unlink()
            manager = editor.get_current_editor().breakpoints_manager
            manager.toogle_breakpoint(line_number=3)
            assert (3, None) in manager.get_breakpoints()
            editor.get_current_editor().setFocus()
            executor.run_file(selected_executor=Plugins.Debugger)
            def stopped_at(line):
                filename, actual_line = shell().get_pdb_last_step()
                return (shell().is_waiting_pdb_input() and filename is not None
                        and Path(filename).resolve() == script.resolve() and actual_line == line)
            yield 'debugger starts in the editor script', lambda: stopped_at(1) or stopped_at(3)
            if stopped_at(1):
                shell().pdb_execute_command('continue')
            yield 'debugger breakpoint at line 3', lambda: stopped_at(3)
            shell().pdb_execute_command('next')
            yield 'debugger next at line 4', lambda: stopped_at(4)
            shell().pdb_execute_command('continue')
            yield 'debugger continue', lambda: ran.is_file() and not shell().is_debugging()
            assert ran.read_text() == '42'
            record('debugger_breakpoint_step_continue', 'PASS')
            help_plugin.show_rich_text('Science acceptance documentation\n================================\n\nSynthetic help page.')
            view = help_plugin.get_widget().rich_text.webview.web_widget
            assert isinstance(view, QWebEngineView)
            content = []
            def html_ready():
                view.page().toPlainText(lambda value: content.append(value))
                return bool(content and 'Synthetic help page' in content[-1] and view.isVisible())
            yield 'QtWebEngine rich Help', html_ready
            record('qtwebengine_help', 'PASS')
            before_restart = folder / 'before-restart'
            shell().execute(command_file(before_restart))
            yield 'command before restart', before_restart.is_file
            previous = shell().kernel_handler
            ipy.get_widget().restart_kernel(ask_before_restart=False)
            yield 'replacement kernel ready', lambda: shell().kernel_handler is not previous and shell().spyder_kernel_ready
            shell().execute(command_file(restarted))
            yield 'command after restart', restarted.is_file
            assert restarted.read_text().endswith(':42') and restarted.read_text() != before_restart.read_text()
            record('kernel_restart', 'PASS')
        def start():
            iterator = steps()
            timer = QTimer(window)
            active = [None]
            def advance():
                try:
                    if active[0] is not None:
                        name, condition, start_time = active[0]
                        if not condition():
                            if time.monotonic() - start_time > 60:
                                raise TimeoutError(name)
                            return
                    name, condition = next(iterator)
                    print('Waiting for', name, flush=True)
                    active[0] = (name, condition, time.monotonic())
                except StopIteration:
                    timer.stop()
                    if window.close():
                        record('graceful_close', 'PASS')
                    QApplication.instance().quit()
                except Exception as error:
                    timer.stop()
                    if active[0] is not None:
                        record('last_step', active[0][0])
                        if active[0][0].startswith('debugger'):
                            with contextlib.suppress(AttributeError, TypeError):
                                shell = window.get_plugin(Plugins.IPythonConsole).get_current_shellwidget()
                                _, line = shell.get_pdb_last_step()
                                record('debugger_state', {'waiting': shell.is_waiting_pdb_input(), 'line': line})
                    record('error_type', type(error).__name__)
                    record('failure', traceback.format_exc())
                    window.close()
                    QApplication.instance().quit()
            timer.timeout.connect(advance)
            timer.start(150)
        def wait_for_window():
            if window.is_setting_up or not window.isVisible():
                QTimer.singleShot(200, wait_for_window)
            else:
                start()
        QTimer.singleShot(1000, wait_for_window)
    MainWindow.__init__ = initialize


def drive(folder, worker_args):
    if worker_args:
        configure = graphical.configure_spyder

        def configure_with_driver():
            conf = configure()
            install_driver(folder, conf)
            return conf

        graphical.configure_spyder = configure_with_driver
        sys.argv = [str(graphical.__file__), '--worker', 'spyder', *worker_args[1:]]
        return graphical.main()
    sys.argv = ['spyder', '--new-instance']
    install_driver(folder, graphical.configure_spyder())
    from spyder.app.start import main

    return main()


def desktop_available():
    if os.environ.get('QT_QPA_PLATFORM', '').split(':')[0] in ('offscreen', 'minimal'):
        return False
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        user = ctypes.WinDLL('user32', use_last_error=True)
        user.GetProcessWindowStation.restype = wintypes.HANDLE
        user.GetUserObjectInformationW.argtypes = (
            wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
        flags = (wintypes.DWORD * 3)()
        needed = wintypes.DWORD()
        station = user.GetProcessWindowStation()
        return bool(station and user.GetUserObjectInformationW(station, 1, flags, ctypes.sizeof(flags),
                                                               ctypes.byref(needed)) and flags[2] & 1)
    return bool(os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))


def desktop_run(work, worker_args, checkpoint):
    prefix = Path(sys.prefix)
    windows = os.name == 'nt'
    if not (prefix / ('Scripts/spyder.exe' if windows else 'bin/spyder')).is_file():
        raise RuntimeError('The selected Science prefix lacks a Spyder launcher.')
    code = None
    try:
        home = work / 'home'
        home.mkdir()
        env = graphical.isolated_environment(home)
        if not windows:
            import resource
            source_cache = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'fontconfig'
            copied = Path(env['XDG_CACHE_HOME']) / 'fontconfig'
            copied.mkdir()
            inventory = hashlib.sha256()
            for source in sorted(source_cache.glob('*.cache-*')):
                destination = copied / source.name
                if source.is_symlink():
                    link = os.readlink(source)
                    if Path(link).name != link or '.cache-' not in link:
                        raise RuntimeError('External cache symlink in the input snapshot.')
                    destination.symlink_to(link)
                elif source.is_file():
                    shutil.copy2(source, destination)
                    inventory.update(source.name.encode() + b'\0' + destination.read_bytes())
            print('Copied user Fontconfig snapshot:', len(list(copied.iterdir())), inventory.hexdigest(), flush=True)
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        bin_paths = (prefix, prefix / 'Scripts', prefix / 'Library/bin') if windows else (prefix / 'bin',)
        env.update(CONDA_PREFIX=str(prefix), PYTHONDONTWRITEBYTECODE='1', QT_API='pyqt5',
                   PATH=os.pathsep.join([*map(str, bin_paths), env['PATH']]))
        env.pop('FONTCONFIG_FILE', None)
        env.pop('FONTCONFIG_PATH', None)
        with graphical.windows_job() if windows else contextlib.nullcontext() as job:
            command = [sys.executable, '-IBS' if windows else '-IB', str(Path(__file__).resolve()),
                       '--child', str(work), *worker_args]
            process = subprocess.Popen(command, cwd=work, env=env, start_new_session=not windows,
                                       stdin=subprocess.PIPE if windows else subprocess.DEVNULL)
            try:
                if job:
                    with process.stdin:
                        job[0](process)
                        process.stdin.write(b'1')
                deadline = time.monotonic() + 195
                while True:
                    try:
                        code = process.wait(.5)
                        break
                    except subprocess.TimeoutExpired:
                        if time.monotonic() >= deadline:
                            raise
                        with contextlib.suppress(OSError, ValueError):
                            checkpoint(json.loads((work / 'results.json').read_text()))
            except subprocess.TimeoutExpired:
                print('Spyder desktop regression timed out.', flush=True)
                code = 1
            finally:
                if windows and process.poll() is None:
                    process.kill()
                if not windows:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGTERM)
                process.wait(10)
    finally:
        path = work / 'results.json'
        results = json.loads(path.read_text()) if path.exists() else {}
    return code, results


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--child':
        if os.name == 'nt':
            if sys.stdin.buffer.read(1) != b'1':
                return 1
            import site

            site.main()
        return drive(Path(sys.argv[2]), sys.argv[3:])
    output = None
    worker_args = sys.argv[1:]
    if len(worker_args) == 2 and worker_args[0] == '--output':
        output = Path(worker_args[1]).absolute()
        worker_args = []
    elif worker_args and worker_args[0] != '--graphical-worker':
        raise SystemExit('Usage: science_spyder_desktop.py [--output PATH | --graphical-worker [--browser PATH]]')
    report = {'status': 'SKIP', 'reason': 'No graphical desktop session', 'checks': {}, 'cleanup': 'NOT TESTED'}
    if desktop_available():
        print('Spyder automated desktop: a private window will open and close automatically. No input is needed.',
              flush=True)
        report.update(status='FAIL', reason=None)
        work = Path(tempfile.mkdtemp(prefix='science-desktop-acceptance-'))

        def checkpoint(results):
            completed = {name: result for name, result in results.items() if result == 'PASS'}
            if completed != report['checks']:
                for name in completed.keys() - report['checks'].keys():
                    print(f'  Spyder {name}: PASS', flush=True)
                report['checks'] = completed
                graphical.write_report(output, {**report, 'status': 'RUNNING'})

        try:
            code, results = desktop_run(work, worker_args, checkpoint)
            checkpoint(results)
            if code == 0 and len(report['checks']) == 7 and results.get('graceful_close') == 'PASS':
                report['status'] = 'PASS'
            elif 'failure' in results or 'kernel_start_error' in results:
                report['reason'] = 'Spyder desktop check failed'
                report['last_step'] = results.get('last_step')
                report['error_type'] = results.get('error_type')
                if 'debugger_state' in results:
                    report['debugger_state'] = results['debugger_state']
                if output is None:
                    print(results.get('failure') or results.get('kernel_start_error'), file=sys.stderr, flush=True)
            else:
                report['reason'] = 'Spyder desktop did not complete'
        except KeyboardInterrupt:
            report.update(status='INTERRUPTED', reason='Cancelled')
        except (OSError, ValueError, RuntimeError) as error:
            report['reason'] = type(error).__name__
        finally:
            if report['status'] == 'INTERRUPTED' and (work / 'results.json').is_file():
                with contextlib.suppress(OSError, ValueError):
                    report['checks'] = {name: value for name, value in json.loads(
                        (work / 'results.json').read_text()).items() if value == 'PASS'}
            try:
                graphical.remove_workspace(work)
                report['cleanup'] = 'PASS'
            except OSError:
                report.update(status='FAIL', cleanup='FAIL', remaining_directory=str(work))
    graphical.write_report(output, report)
    print(json.dumps(report, indent=2), flush=True)
    return {'PASS': 0, 'SKIP': 2, 'INTERRUPTED': 130, 'FAIL': 1}[report['status']]


if __name__ == '__main__':
    sys.exit(main())
