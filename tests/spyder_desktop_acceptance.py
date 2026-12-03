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

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('science_graphical', ROOT / 'shared/science_graphical.py')
graphical = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graphical)


def install_driver(folder, CONF):
    CONF.set('main', 'prompt_on_exit', False)
    CONF.set('main', 'show_internal_errors', False)
    CONF.set('debugger', 'pdb_stop_first_line', False)
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from qtpy.QtWebEngineWidgets import QWebEngineView
    from spyder.app.mainwindow import MainWindow
    from spyder.api.plugins import Plugins
    from spyder.plugins.ipythonconsole.widgets.client import ClientWidget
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
            debug = window.get_plugin(Plugins.Debugger)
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
            yield 'debugger breakpoint at line 3', lambda: stopped_at(3)
            debug.get_widget().debug_command('next')
            yield 'debugger next at line 4', lambda: stopped_at(4)
            debug.get_widget().debug_command('continue')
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
                            if time.monotonic() - start_time > 35:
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
                except Exception:
                    timer.stop()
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


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == '--child':
        return drive(Path(sys.argv[2]), sys.argv[3:])
    if sys.argv[1:] and sys.argv[1] != '--graphical-worker':
        raise SystemExit('Usage: spyder_desktop_acceptance.py [--graphical-worker [--browser PATH]]')
    prefix = Path(sys.prefix)
    windows = os.name == 'nt'
    if not (prefix / ('Scripts/spyder.exe' if windows else 'bin/spyder')).is_file():
        raise SystemExit('Run with the Science Python interpreter.')
    with tempfile.TemporaryDirectory(prefix='science-desktop-acceptance-') as name:
        work = Path(name)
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
            command = [sys.executable, '-IB', str(Path(__file__).resolve()), '--child', str(work), *sys.argv[1:]]
            process = subprocess.Popen(command,
                                       cwd=work, env=env, start_new_session=not windows)
            try:
                if job:
                    job[0](process)
                code = process.wait(160)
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
        path = work / 'results.json'
        results = json.loads(path.read_text()) if path.exists() else {}
        print(json.dumps(results, indent=2), flush=True)
        return int(code != 0 or results.get('graceful_close') != 'PASS')


if __name__ == '__main__':
    sys.exit(main())
