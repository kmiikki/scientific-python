#!/usr/bin/env python3
"""Run visible acceptance checks in an activated Science environment."""
import argparse
import contextlib
import importlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile


CASES = {
    'qtagg': {'Matplotlib QtAgg': 'Zoom or pan the sine curve and close the window.'},
    'highgui': {'OpenCV HighGUI': 'Check the image and toolbar, then close the window normally.'},
    'video': {'OpenCV Video': 'Watch the synthetic bar move, then close the window.'},
    'PyQt5': {'PyQt5': 'Check that the test window and its Close button respond.'},
    'PySide6': {'PySide6': 'Check that the test window and its Close button respond.'},
    'webengine': {'QtWebEngine': 'Check that the HTML heading and text rendered and close the window.'},
    'plotly': {'Plotly': 'Rotate the 3D surface and close its browser window.'},
    'spyder': {
        'Spyder editor and IPython': 'Run the open script with F5. The IPython console should print 42.',
        'Spyder Help': 'Inspect str.upper in Help and check the rendered documentation.',
        'Spyder Debugger': 'Set a breakpoint at line 3, start debugging, continue to the breakpoint, step once and continue to 42.',
    },
    'pdf': {'ReportLab and pypdf': 'Review the generated PDF with its chart and table, then close it.'},
    'html': {'Jinja2': 'Review the synthetic HTML report and interact with its chart, then close it.'},
}


class Unavailable(Exception):
    pass


def load_neighbor(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def qtagg(interactive=False):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
    from matplotlib.backends.qt_compat import QtCore, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = QtWidgets.QMainWindow()
    window.setWindowTitle('Matplotlib QtAgg – synthetic sine curve')
    figure = Figure(figsize=(7, 4))
    canvas = FigureCanvasQTAgg(figure)
    window.setCentralWidget(canvas)
    window.addToolBar(NavigationToolbar2QT(canvas, window))
    x = [index / 20 for index in range(126)]
    figure.subplots().plot(x, [math.sin(value) for value in x])
    window.show()
    canvas.draw()
    app.processEvents()
    try:
        if not window.isVisible() or canvas.grab().isNull():
            raise RuntimeError('QtAgg canvas did not render.')
        if interactive:
            app.exec()
        return {'qt': QtCore.qVersion(), 'platform': app.platformName(), 'rendered': True}
    finally:
        window.close()


def highgui(interactive=False, video=False):
    import time
    import cv2
    import numpy as np

    backend = cv2.currentUIFramework()
    if 'QT' not in backend:
        raise RuntimeError('Expected the Qt HighGUI backend.')
    title = 'OpenCV – synthetic video' if video else 'OpenCV – synthetic test image'
    image = np.zeros((240, 400, 3), dtype=np.uint8)
    cv2.namedWindow(title, cv2.WINDOW_NORMAL | cv2.WINDOW_GUI_EXPANDED)
    try:
        cv2.rectangle(image, (18, 18), (381, 221), (240, 190, 60), 3)
        cv2.putText(image, title.split('– ')[1], (34, 64), cv2.FONT_HERSHEY_SIMPLEX, .7, (235, 235, 235), 2)
        cv2.imshow(title, image)
        cv2.waitKey(100)
        if cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
            raise RuntimeError('HighGUI window did not appear.')
        start = time.monotonic()
        while interactive:
            if video:
                pos = int((time.monotonic() - start) * 110) % 310
                frame = image.copy()
                cv2.rectangle(frame, (33 + pos, 103), (64 + pos, 187), (60, 200, 245), -1)
                cv2.imshow(title, frame)
            if cv2.waitKey(30) == 27:
                break
            try:
                if cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except cv2.error:  # Some builds remove the window before querying its visibility.
                break
        return {'version': cv2.__version__, 'backend': backend, 'shown': True}
    finally:
        cv2.destroyAllWindows()


def qt_window(binding):
    if importlib.util.find_spec(binding) is None:
        raise Unavailable(f'{binding} is absent from this prefix.')
    widgets = importlib.import_module(binding + '.QtWidgets')
    app = widgets.QApplication([])
    window = widgets.QWidget()
    window.setWindowTitle(binding + ' test')
    layout = widgets.QVBoxLayout(window)
    layout.addWidget(widgets.QLabel(binding + ' rendered successfully.'))
    close = widgets.QPushButton('Close')
    close.clicked.connect(window.close)
    layout.addWidget(close)
    window.show()
    app.processEvents()
    if not window.isVisible():
        raise RuntimeError(f'{binding} window did not appear.')
    return app.exec()


def webengine():
    for binding in ('PyQt5', 'PySide6'):
        if (importlib.util.find_spec(binding) is not None
                and importlib.util.find_spec(binding + '.QtWebEngineWidgets') is not None):
            break
    else:
        raise Unavailable('QtWebEngine is absent from this prefix.')
    engine = importlib.import_module(binding + '.QtWebEngineWidgets')
    widgets = importlib.import_module(binding + '.QtWidgets')
    app = widgets.QApplication([])
    view = engine.QWebEngineView()
    rendered = []

    def loaded(ok):
        if ok:
            view.page().runJavaScript("document.querySelector('h1').textContent", rendered.append)

    view.loadFinished.connect(loaded)
    view.resize(600, 320)
    view.setWindowTitle('QtWebEngine test')
    view.setHtml('<h1>Scientific Python</h1><p>Synthetic HTML for QtWebEngine validation.</p>')
    view.show()
    if app.exec() or rendered != ['Scientific Python']:
        raise RuntimeError('QtWebEngine did not verify the rendered HTML.')


def configure_spyder():
    from spyder.config.manager import CONF
    from spyder.api.asyncdispatcher import AsyncDispatcher
    from spyder.plugins.ipythonconsole.widgets import main_widget

    CONF.set('main', 'check_updates_on_startup', False)
    CONF.set('main', 'single_instance', False)
    CONF.set('main_interpreter', 'default', True)
    CONF.set('main_interpreter', 'custom', False)

    @AsyncDispatcher()
    async def private_kernel_environment():
        # Spyder uses the worker process environment as its fallback. Keep the
        # real Windows registry and Linux login shell out of the test kernel.
        return {}

    main_widget.get_user_environment_variables = private_kernel_environment
    return CONF


def spyder(folder):
    example = folder / 'science_example.py'
    example.write_text('a = 20\nb = 22\ntotal = a + b\nprint(total)\n', encoding='utf-8')
    configure_spyder()
    from spyder.app.start import main
    sys.argv = ['spyder', '--new-instance', str(example)]
    return main()


def browser_executable():
    candidates = ['chromium', 'chromium-browser', 'google-chrome', 'microsoft-edge']
    if os.name == 'nt':
        for key in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            if os.environ.get(key):
                base = Path(os.environ[key])
                candidates.extend(str(base / name) for name in ('Microsoft/Edge/Application/msedge.exe',
                                                                 'Google/Chrome/Application/chrome.exe'))
    return next((found for name in candidates if (found := shutil.which(name))), None)


def browser_example(case, folder, executable):
    if not executable:
        raise Unavailable('Chromium, Chrome or Edge is required for the isolated browser window.')
    if case == 'plotly':
        import plotly.graph_objects as go
        path = folder / 'surface.html'
        x = [-2, -1, 0, 1, 2]
        figure = go.Figure(go.Surface(x=x, y=x, z=[[math.cos(a * b) for a in x] for b in x]))
        figure.write_html(path, include_plotlyjs=True)
    else:
        reporting = load_neighbor('science_reporting')
        (reporting.pdf_report if case == 'pdf' else reporting.html_report)(folder)
        path = folder / ('report.' + case)
    return subprocess.call([executable, '--user-data-dir=' + str(folder / 'browser'), '--no-first-run',
                            '--no-default-browser-check', '--disable-sync', '--disable-extensions',
                            '--disable-background-networking', '--app=' + path.as_uri()])


def worker(case, folder, browser):
    if case == 'qtagg':
        qtagg(interactive=True)
    elif case in ('highgui', 'video'):
        highgui(interactive=True, video=case == 'video')
    elif case in ('PyQt5', 'PySide6'):
        return qt_window(case)
    elif case == 'webengine':
        webengine()
    elif case == 'spyder':
        return spyder(folder)
    else:
        return browser_example(case, folder, browser)
    return 0


def isolated_environment(folder):
    env = os.environ.copy()
    for key in tuple(env):
        if key.startswith(('SPYDER_', 'QT_')) or key in ('QT_API', 'PYTHONPATH', 'PYTHONHOME', 'MPLBACKEND'):
            env.pop(key)
    if os.name != 'nt' and 'XAUTHORITY' not in env and (Path.home() / '.Xauthority').is_file():
        env['XAUTHORITY'] = str(Path.home() / '.Xauthority')
    temporary = folder
    if os.name == 'nt':
        # Spyder expands the registry's usual %USERPROFILE%\AppData\Local\Temp
        # for its kernel and asks Windows for the path's short form.
        local = folder / 'AppData/Local'
        roaming = folder / 'AppData/Roaming'
        temporary = local / 'Temp'
        temporary.mkdir(parents=True)
        roaming.mkdir()
        env.update(LOCALAPPDATA=str(local), APPDATA=str(roaming))
    env.update(HOME=str(folder), USERPROFILE=str(folder), TMPDIR=str(temporary), TMP=str(temporary), TEMP=str(temporary),
               PYTHONNOUSERSITE='1', PYTHON_KEYRING_BACKEND='keyring.backends.null.Keyring')
    for key in ('XDG_CONFIG_HOME', 'XDG_CACHE_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME',
                'SPYDER_CONFDIR', 'MPLCONFIGDIR', 'IPYTHONDIR', 'JUPYTER_CONFIG_DIR', 'JUPYTER_RUNTIME_DIR'):
        value = folder / key.lower()
        value.mkdir()
        env[key] = str(value)
    return env


@contextlib.contextmanager
def windows_job():
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):
        _fields_ = [('process_time', ctypes.c_int64), ('job_time', ctypes.c_int64), ('flags', wintypes.DWORD),
                    ('working_min', ctypes.c_size_t), ('working_max', ctypes.c_size_t), ('active', wintypes.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', wintypes.DWORD), ('schedule', wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [('limits', Limits), ('io_counters', ctypes.c_uint64 * 6), ('memory', ctypes.c_size_t * 4)]

    api = ctypes.WinDLL('kernel32', use_last_error=True)
    api.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    api.CreateJobObjectW.restype = wintypes.HANDLE
    api.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    api.CloseHandle.argtypes = (wintypes.HANDLE,)
    job = api.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        limits = Extended()
        limits.limits.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not api.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())

        def attach(child):
            if not api.AssignProcessToJobObject(job, int(child._handle)):
                raise ctypes.WinError(ctypes.get_last_error())

        yield attach
    finally:
        api.CloseHandle(job)


def run_worker(case, folder, browser):
    command = [sys.executable, '-IB', str(Path(__file__).resolve()), '--worker', case]
    if browser:
        command.extend(('--browser', browser))
    env = isolated_environment(folder)
    windows = os.name == 'nt'
    with windows_job() if windows else contextlib.nullcontext() as attach:
        child = subprocess.Popen(command, cwd=folder, env=env, stdin=subprocess.DEVNULL,
                                 start_new_session=not windows)
        try:
            if attach:
                attach(child)
            return child.wait(timeout=600 if case == 'spyder' else 240)
        finally:
            if windows:
                if child.poll() is None:
                    child.kill()
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait()


def review(output):
    results = {label: {'automatic': 'SKIP', 'visual': 'SKIP'} for items in CASES.values() for label in items}
    workers = {}
    if (sys.stdin.isatty() and sys.stdout.isatty()
            and (os.name == 'nt' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))):
        browser = browser_executable()
        try:
            with tempfile.TemporaryDirectory(prefix='science-graphical-') as name:
                for case, items in CASES.items():
                    for label, instruction in items.items():
                        print(f'{label}. {instruction}', flush=True)
                    if input('Press Enter to open the test or type s to skip. ').strip().lower() == 's':
                        continue
                    folder = Path(name) / case
                    folder.mkdir()
                    try:
                        code = run_worker(case, folder, browser)
                    except (OSError, subprocess.TimeoutExpired) as error:
                        print(f'Graphical test failed ({type(error).__name__}).')
                        code = 1
                    worker_status = 'PASS' if code == 0 else 'SKIP' if code == 2 else 'FAIL'
                    workers[case] = worker_status
                    for label in items:
                        automatic = 'NOT TESTED' if case == 'spyder' and code == 0 else worker_status
                        results[label] = {'automatic': automatic, 'visual': 'SKIP'}
                        if code == 0:
                            while (answer := input(f'Did {label} pass? [y/n/s] ').strip().lower()) not in ('y', 'n', 's', ''):
                                print('Enter y, n or s.')
                            results[label]['visual'] = {'y': 'PASS', 'n': 'FAIL'}.get(answer, 'SKIP')
        except (KeyboardInterrupt, EOFError):
            print('\nGraphical validation stopped. Unconfirmed checks were skipped.')
    else:
        print('Graphical validation requires an interactive desktop terminal.')
    statuses = {value for row in results.values() for value in row.values()}
    status = 'FAIL' if 'FAIL' in statuses else 'MANUAL VERIFICATION REQUIRED' if 'SKIP' in statuses else 'PASS'
    report = json.dumps({'status': status, 'worker_runs': workers, 'checks': results}, indent=2)
    if output:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, delete=False) as stream:
            stage = Path(stream.name)
            stream.write(report + '\n')
        try:
            stage.replace(output)
        finally:
            stage.unlink(missing_ok=True)
    print(report)
    return {'FAIL': 1, 'PASS': 0, 'MANUAL VERIFICATION REQUIRED': 2}[status]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--worker', choices=CASES, help=argparse.SUPPRESS)
    parser.add_argument('--browser', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        try:
            return worker(args.worker, Path.cwd(), args.browser)
        except Unavailable as error:
            print(error)
            return 2
    if args.prefix is None or Path(sys.prefix).resolve() != args.prefix.resolve():
        parser.error('Run graphical validation with the selected Science interpreter.')
    return review(args.output)


if __name__ == '__main__':
    sys.exit(main())
