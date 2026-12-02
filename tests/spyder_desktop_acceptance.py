"""Run from an activated Linux Science Python in a graphical desktop session.

Uses a private home, Spyder profile, working directory and synthetic script.
The frontend, editor, F5 run action, debugger, QtWebEngine and kernel are real.
"""
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import traceback


def drive(folder):
    sys.argv = [str(Path(sys.prefix) / 'bin/spyder'), '--new-instance']
    from spyder.config.manager import CONF
    CONF.set('main', 'prompt_on_exit', False)
    CONF.set('main', 'check_updates_on_startup', False)
    CONF.set('main', 'show_internal_errors', False)
    CONF.set('main', 'single_instance', False)
    from qtpy.QtCore import QTimer
    from qtpy.QtWidgets import QApplication
    from qtpy.QtWebEngineWidgets import QWebEngineView
    from spyder.app.mainwindow import MainWindow
    from spyder.app.start import main
    from spyder.api.plugins import Plugins
    results = {}
    report = folder / 'results.json'
    def record(name, value):
        results[name] = value
        report.write_text(json.dumps(results, indent=2))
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
            yield 'editor Run file / F5', ran.is_file
            assert ran.read_text() == '42'
            record('editor_run', 'PASS')
            ran.unlink()
            manager = editor.get_current_editor().breakpoints_manager
            manager.toogle_breakpoint(line_number=3)
            assert (3, None) in manager.get_breakpoints()
            editor.get_current_editor().setFocus()
            executor.run_file(selected_executor=Plugins.Debugger)
            def stopped_at(line):
                return shell().is_waiting_pdb_input() and shell().get_pdb_last_step() == (str(script), line)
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
        window.sig_setup_finished.connect(lambda: QTimer.singleShot(1000, start))
    MainWindow.__init__ = initialize
    sys.argv = [str(Path(sys.prefix) / 'bin/spyder'), '--new-instance']
    main()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--child':
        drive(Path(sys.argv[2]))
        return 0
    prefix = Path(sys.prefix)
    if not (prefix / 'bin/spyder').is_file():
        raise SystemExit('Run with the Science Python interpreter.')
    with tempfile.TemporaryDirectory(prefix='science-desktop-acceptance-') as name:
        work = Path(name)
        home = work / 'home'
        home.mkdir()
        source_cache = Path(os.environ.get('XDG_CACHE_HOME', Path.home() / '.cache')) / 'fontconfig'
        copied = home / '.cache/fontconfig'
        copied.mkdir(parents=True)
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
        env = dict(os.environ, HOME=str(home), SPYDER_CONFDIR=str(home / 'profile'),
                   XDG_CONFIG_HOME=str(home / '.config'), XDG_CACHE_HOME=str(home / '.cache'),
                   XDG_DATA_HOME=str(home / '.local/share'), XDG_STATE_HOME=str(home / '.local/state'),
                   TMPDIR=str(work), IPYTHONDIR=str(home / '.ipython'), JUPYTER_CONFIG_DIR=str(home / '.jupyter'),
                   MPLCONFIGDIR=str(home / '.config/matplotlib'), CONDA_PREFIX=str(prefix),
                   PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1', QT_API='pyqt5',
                   PATH=str(prefix / 'bin') + os.pathsep + os.environ['PATH'])
        env.pop('PYTHONPATH', None)
        env.pop('FONTCONFIG_FILE', None)
        env.pop('FONTCONFIG_PATH', None)
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        process = subprocess.Popen([sys.executable, '-B', str(Path(__file__).resolve()), '--child', str(work)],
                                   cwd=work, env=env, start_new_session=True)
        try:
            code = process.wait(160)
        finally:
            try: os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            process.wait(10)
        path = work / 'results.json'
        results = json.loads(path.read_text()) if path.exists() else {}
        print(json.dumps(results, indent=2), flush=True)
        return int(code != 0 or results.get('graceful_close') != 'PASS')


if __name__ == '__main__':
    sys.exit(main())
