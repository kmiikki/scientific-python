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
import time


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
BROWSER_CASES = ('plotly', 'pdf', 'html')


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
            try:
                if cv2.getWindowProperty(title, cv2.WND_PROP_VISIBLE) < 1:
                    break
            except cv2.error:  # Some builds remove the window before querying its visibility.
                break
            if video:
                pos = int((time.monotonic() - start) * 110) % 310
                frame = image.copy()
                cv2.rectangle(frame, (33 + pos, 103), (64 + pos, 187), (60, 200, 245), -1)
                cv2.imshow(title, frame)
            if cv2.waitKey(30) == 27:
                break
        return {'version': cv2.__version__, 'backend': backend, 'shown': True}
    finally:
        cv2.destroyAllWindows()
        cv2.waitKey(1)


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


def configure_spyder(*, cache_kernels=True):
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
    if not cache_kernels:
        from spyder.plugins.ipythonconsole.widgets.mixins import CachedKernelMixin

        get_kernel = CachedKernelMixin.get_cached_kernel

        def start_kernel(console, kernel_spec, cache=True):
            # Use live kernels without a spare that can block in synchronous shutdown.
            return get_kernel(console, kernel_spec, cache=False)

        CachedKernelMixin.get_cached_kernel = start_kernel
    return CONF


def spyder(folder):
    example = folder / 'science_example.py'
    example.write_text('a = 20\nb = 22\ntotal = a + b\nprint(total)\n', encoding='utf-8')
    previous_args = sys.argv
    sys.argv = ['spyder', '--new-instance', str(example)]
    try:
        configure_spyder(cache_kernels=False)
        from spyder.app.start import main

        return main()
    finally:
        sys.argv = previous_args


def browser_executable():
    candidates = ['chromium', 'chromium-browser', 'google-chrome', 'microsoft-edge']
    if os.name != 'nt':
        candidates.insert(0, 'firefox')
        if shutil.which('xdg-settings'):
            try:
                result = subprocess.run(['xdg-settings', 'get', 'default-web-browser'],
                                        capture_output=True, text=True, timeout=3)
                desktop = result.stdout.strip()
                for name in candidates:
                    if desktop in (name + '.desktop', f'{name}_{name}.desktop', name + '-stable.desktop'):
                        candidates.remove(name)
                        candidates.insert(0, name)
                        break
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
        for name in candidates:
            snap = Path('/snap/bin') / name
            found = shutil.which(str(snap)) or shutil.which(name)
            if found:
                return found
        return None
    else:
        for key in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'):
            if os.environ.get(key):
                base = Path(os.environ[key])
                candidates.extend(str(base / name) for name in ('Microsoft/Edge/Application/msedge.exe',
                                                                 'Google/Chrome/Application/chrome.exe'))
    return next((found for name in candidates if (found := shutil.which(name))), None)


def browser_workspace(executable):
    if os.name != 'nt' and executable and Path(executable).parent == Path('/snap/bin'):
        common = Path.home() / 'snap' / Path(executable).name / 'common'
        # Snap's private /tmp cannot see files created by the host. A first-run
        # snap may not yet have a common directory. Its home interface can read
        # a non-hidden temporary directory in the user's home.
        return common if common.is_dir() else Path.home()
    return None


def browser_example(case, folder, executable):
    progress = {'document': 'FAIL', 'browser': 'NOT TESTED'}
    stage_file = folder / 'browser-stages.json'
    write_report(stage_file, progress)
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
    progress['document'] = 'PASS'
    if not executable:
        progress['browser'] = 'SKIP'
        write_report(stage_file, progress)
        raise Unavailable('No supported browser for a private window was found.')
    profile = folder / 'browser'
    if Path(executable).name == 'firefox':
        profile.mkdir()
        (profile / 'user.js').write_text('user_pref("browser.shell.checkDefaultBrowser", false);\n'
                                         'user_pref("browser.aboutwelcome.enabled", false);\n', encoding='utf-8')
        command = [executable, '--no-remote', '--profile', str(profile), path.as_uri()]
    else:
        command = [executable, '--user-data-dir=' + str(profile), '--no-first-run',
                   '--no-default-browser-check', '--disable-sync', '--disable-extensions',
                   '--disable-background-networking', '--disable-component-update', '--disable-background-mode',
                   '--app=' + path.as_uri()]
        if os.name != 'nt':
            command.append('--password-store=basic')  # Private profile. No desktop keyring prompt.
    progress['browser'] = 'FAIL'
    write_report(stage_file, progress)
    started = time.monotonic()
    browser = subprocess.Popen(command)
    progress['browser'] = 'STARTED'
    write_report(stage_file, progress)
    if os.name == 'nt':
        # The supervisor follows the visible window across launcher handoff.
        return 0
    code = browser.wait()
    if time.monotonic() - started < 1:
        raise RuntimeError(f'The private browser exited at startup (code {browser.returncode}).')
    return code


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
        if key.startswith(('SPYDER_', 'QT_')) or key in ('QT_API', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONUSERBASE', 'MPLBACKEND'):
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
    api.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                              wintypes.DWORD, ctypes.c_void_p)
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

        def process_ids():
            capacity = 32
            while True:
                class ProcessList(ctypes.Structure):
                    _fields_ = [('assigned', wintypes.DWORD), ('listed', wintypes.DWORD),
                                ('ids', ctypes.c_size_t * capacity)]

                processes = ProcessList()
                if api.QueryInformationJobObject(job, 3, ctypes.byref(processes), ctypes.sizeof(processes), None):
                    return set(processes.ids[:processes.listed])
                error = ctypes.get_last_error()
                if error != 234:  # ERROR_MORE_DATA: the members grew beyond the buffer.
                    raise ctypes.WinError(error)
                capacity = max(capacity * 2, processes.assigned)

        yield attach, process_ids
    finally:
        api.CloseHandle(job)


def browser_windows(process_ids):
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL('user32', use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    api.EnumWindows.argtypes = (callback, wintypes.LPARAM)
    api.IsWindowVisible.argtypes = (wintypes.HWND,)
    api.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    api.GetClassNameW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    windows = []

    @callback
    def collect(window, data):
        pid = wintypes.DWORD()
        api.GetWindowThreadProcessId(window, ctypes.byref(pid))
        if pid.value in process_ids and api.IsWindowVisible(window):
            window_class = ctypes.create_unicode_buffer(128)
            api.GetClassNameW(window, window_class, len(window_class))
            if window_class.value == 'Chrome_WidgetWin_1':
                windows.append(window)
        return True

    if not api.EnumWindows(collect, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return windows


def wait_for_browser(child, process_ids, timeout=240, startup_timeout=30):
    deadline = time.monotonic() + timeout
    startup_deadline = deadline
    seen = False
    closed_since = None
    ready = False
    while (now := time.monotonic()) < deadline:
        code = child.poll()
        if code not in (None, 0):
            return code
        if code == 0 and not ready:
            ready = True
            startup_deadline = min(deadline, now + startup_timeout)
        if browser_windows(process_ids()):
            seen = True
            closed_since = None
        elif seen:
            if closed_since is None:
                closed_since = now
            elif now - closed_since >= .5 and code == 0:
                return code
        elif now >= startup_deadline:
            raise RuntimeError('No visible window opened in the private browser session.')
        time.sleep(.1)
    raise subprocess.TimeoutExpired('private browser window', timeout)


def run_worker(case, folder, browser):
    windows = os.name == 'nt'
    command = [sys.executable, '-IBS' if windows else '-IB', str(Path(__file__).resolve()),
               '--worker', case, '--supervised']
    if browser and case in BROWSER_CASES:
        command.extend(('--browser', browser))
    if windows:
        command.append('--wait-for-parent')
    env = None if not windows and case in BROWSER_CASES else isolated_environment(folder)
    with windows_job() if windows else contextlib.nullcontext() as job:
        child = subprocess.Popen(command, cwd=folder, env=env,
                                 stdin=subprocess.PIPE if windows else subprocess.DEVNULL,
                                 start_new_session=not windows)
        try:
            if windows:
                attach, process_ids = job
                with child.stdin:
                    attach(child)
                    child.stdin.write(b'1')
                if case in BROWSER_CASES:
                    return wait_for_browser(child, process_ids)
            return child.wait(timeout=600 if case == 'spyder' else 240)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            error.worker_return_code = child.poll()
            raise
        finally:
            if windows:
                if child.poll() is None:
                    child.kill()
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait()


def error_details(error):
    return {'type': type(error).__name__, 'message': str(error)}


def remove_workspace(folder):
    delays = (.1, .2, .4, .8, 1.6, 3.2) if os.name == 'nt' else ()
    for delay in (*delays, None):
        try:
            shutil.rmtree(folder)
            return
        except FileNotFoundError:
            if not folder.exists():
                return
            raise
        except OSError as error:
            if delay is None or getattr(error, 'winerror', None) not in (5, 32, 33, 145):
                raise
            time.sleep(delay)


def write_report(output, report):
    if output is None:
        return
    stage = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=output.parent, delete=False) as stream:
            stage = Path(stream.name)
            stream.write(json.dumps(report, indent=2) + '\n')
        stage.replace(output)
    finally:
        if stage is not None:
            stage.unlink(missing_ok=True)


def review(output):
    results = {label: {'automatic': 'SKIP', 'visual': 'SKIP'} for items in CASES.values() for label in items}
    workers = {case: {'status': 'NOT TESTED', 'return_code': None, 'error': None} for case in CASES}
    cleanup = {'status': 'NOT TESTED', 'remaining_directory': None, 'error': None}
    report = {'status': 'MANUAL VERIFICATION REQUIRED', 'worker_runs': workers, 'checks': results,
              'cleanup': cleanup, 'interrupted': False, 'error': None}

    def save():
        if (report['error'] or cleanup['status'] == 'FAIL'
                or any(result['status'] == 'FAIL' for result in workers.values())
                or any('FAIL' in row.values() for row in results.values())):
            report['status'] = 'FAIL'
        elif (cleanup['status'] == 'PASS' and not report['interrupted']
              and all(row['visual'] == 'PASS' for row in results.values())):
            report['status'] = 'PASS'
        write_report(output, report)

    root = browser_root = None
    active_worker = None
    save()
    try:
        if (sys.stdin.isatty() and sys.stdout.isatty()
                and (os.name == 'nt' or os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY'))):
            root = Path(tempfile.mkdtemp(prefix='science-graphical-'))
            browser = browser_executable()
            browser_base = browser_workspace(browser)
            for case, items in CASES.items():
                for label, instruction in items.items():
                    print(f'{label}. {instruction}', flush=True)
                if input('Press Enter to open the test or type s to skip. ').strip().lower() == 's':
                    workers[case]['status'] = 'SKIP'
                    save()
                    continue
                active_worker = workers[case]
                if case in BROWSER_CASES and browser_base is not None and browser_root is None:
                    browser_root = Path(tempfile.mkdtemp(prefix='science-graphical-', dir=browser_base))
                folder = (browser_root if case in BROWSER_CASES and browser_root else root) / case
                code = None
                details = None
                try:
                    folder.mkdir()
                    print('Waiting for the test window to close. Press Ctrl+C to stop the review.', flush=True)
                    code = run_worker(case, folder, browser)
                    if code:
                        diagnostic = folder / 'worker-error.json'
                        details = (json.loads(diagnostic.read_text(encoding='utf-8')) if diagnostic.exists()
                                   else {'type': 'WorkerExit', 'message': f'Worker exited with code {code}.'})
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                    code = getattr(error, 'worker_return_code', code)
                    details = error_details(error)
                    status = 'FAIL'
                else:
                    status = {0: 'PASS', 2: 'SKIP'}.get(code, 'FAIL')
                finally:
                    if case in BROWSER_CASES:
                        with contextlib.suppress(OSError, ValueError):
                            active_worker.update(json.loads((folder / 'browser-stages.json').read_text(encoding='utf-8')))
                active_worker.update(status=status, return_code=code, error=details)
                if active_worker.get('browser') == 'STARTED' and status == 'PASS':
                    active_worker['browser'] = 'CLOSED'
                active_worker = None
                for label in items:
                    results[label]['automatic'] = ('NOT TESTED' if (case == 'spyder' or case in BROWSER_CASES)
                                                   and status == 'PASS' else status)
                save()
                if status != 'PASS':
                    if details:
                        print(f'{case} {status} ({details["type"]}): {details["message"]}', flush=True)
                    continue
                for label in items:
                    prompt = f'Waiting for your answer.\nDid {label} pass? [y/n/s, Enter leaves unconfirmed] '
                    while (answer := input(prompt).strip().lower()) not in ('y', 'n', 's', ''):
                        print('Enter y for pass, n for fail, or s to skip.')
                    results[label]['visual'] = {'y': 'PASS', 'n': 'FAIL'}.get(answer, 'SKIP')
                    save()
        else:
            print('Graphical validation requires an interactive desktop terminal.')
    except (KeyboardInterrupt, EOFError) as error:
        report['interrupted'] = True
        if active_worker is not None:
            active_worker.update(status='SKIP', error=error_details(error))
        print('\nGraphical validation stopped. Unconfirmed checks were skipped.')
    except OSError as error:
        report['error'] = error_details(error)
    finally:
        if root is not None:
            cleanup['status'] = 'PASS'
        for workspace in (browser_root, root):
            if workspace is None:
                continue
            try:
                remove_workspace(workspace)
            except (OSError, KeyboardInterrupt) as error:
                cleanup.update(status='FAIL', remaining_directory=str(workspace), error=error_details(error))
                print(f'Graphical validation could not remove its temporary directory: {workspace}', flush=True)
        save()
    print(f'\nGraphical validation: {report["status"]}')
    print(f'{"Check":<27} {"Automatic":<12} Visual')
    for label, row in results.items():
        print(f'{label:<27} {row["automatic"]:<12} {row["visual"]}')
    print(f'Workspace cleanup: {cleanup["status"]}')
    if report['error']:
        print(f'{report["error"]["type"]}: {report["error"]["message"]}')
    if output:
        print(f'Report: {output}')
    return {'FAIL': 1, 'PASS': 0, 'MANUAL VERIFICATION REQUIRED': 2}[report['status']]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--worker', choices=CASES, help=argparse.SUPPRESS)
    parser.add_argument('--browser', help=argparse.SUPPRESS)
    parser.add_argument('--supervised', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--wait-for-parent', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        if args.wait_for_parent:
            if sys.stdin.buffer.read(1) != b'1':
                return 1
            import site

            site.main()
        try:
            return worker(args.worker, Path.cwd(), args.browser)
        except Exception as error:
            if args.supervised:
                Path('worker-error.json').write_text(json.dumps(error_details(error)), encoding='utf-8')
            if isinstance(error, Unavailable):
                print(error)
                return 2
            raise
    if args.prefix is None or Path(sys.prefix).resolve() != args.prefix.resolve():
        parser.error('Run graphical validation with the selected Science interpreter.')
    return review(args.output)


if __name__ == '__main__':
    sys.exit(main())
