#!/usr/bin/env python3
"""Exercise an existing Science prefix on Ubuntu using synthetic data and a temporary home."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
CASES = ('identity', 'packages', 'numerics', 'reporting', 'video_capabilities', 'videos', 'cpu', 'cuda', 'nvcc',
         'kernel', 'kernel_gui', 'qtagg', 'highgui', 'gui', 'plotly')


def runtime():
    spec = importlib.util.spec_from_file_location('science_checks', HERE / 'science-runtime-check.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def numerical():
    import cv2
    import numpy as np
    import pandas as pd
    from scipy.linalg import solve
    require(sys.version_info[:2] == (3, 14) and sys._is_gil_enabled(), 'Expected CPython 3.14 GIL')
    a = np.array([[3., 1.], [1., 2.]])
    np.testing.assert_array_equal(a @ a.T, [[10., 5.], [5., 5.]])
    np.testing.assert_allclose(solve(a, [9., 8.]), [2., 3.])
    frame = pd.DataFrame({'group': ['a', 'b', 'a'], 'value': [1, 2, 4]})
    require(frame.groupby('group').value.sum().to_dict() == {'a': 5, 'b': 2}, 'DataFrame grouping failed')
    image = np.array([[0, 100], [140, 255]], dtype=np.uint8)
    np.testing.assert_array_equal(cv2.threshold(image, 127, 255, cv2.THRESH_BINARY)[1], [[0, 0], [255, 255]])
    return {'python': sys.version.split()[0], 'numpy': np.__version__, 'pandas': pd.__version__, 'opencv': cv2.__version__}


def torch_check(device):
    import torch
    a = torch.arange(64, dtype=torch.int64, device=device).reshape(8, 8)
    result = a @ torch.ones((8, 1), dtype=torch.int64, device=device) if device == 'cpu' else a.sum(dim=1, keepdim=True)
    if device == 'cuda':
        torch.cuda.synchronize()
    require(result.cpu().flatten().tolist() == [28 + 64 * i for i in range(8)], 'Torch result mismatch')
    return {'version': str(torch.__version__), 'device': str(result.device), 'checked_values': 8}


def qtagg():
    from PyQt5.QtCore import QT_VERSION_STR
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
    from PyQt5.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    figure = Figure()
    canvas = FigureCanvasQTAgg(figure)
    figure.subplots().plot([0, 1, 2], [4, 1, 3])
    canvas.show()
    canvas.draw()
    app.processEvents()
    require(canvas.isVisible() and not canvas.grab().isNull(), 'QtAgg canvas not rendered')
    canvas.close()
    return {'qt': QT_VERSION_STR, 'platform': app.platformName(), 'rendered': True}


def highgui():
    import cv2
    import numpy as np
    image = np.arange(64*64, dtype=np.uint8).reshape(64, 64)
    cv2.namedWindow('Science synthetic grayscale', cv2.WINDOW_NORMAL)
    try:
        cv2.imshow('Science synthetic grayscale', image)
        cv2.waitKey(100)
        require(cv2.getWindowProperty('Science synthetic grayscale', cv2.WND_PROP_VISIBLE) > 0, 'Window not visible')
        require('QT' in cv2.currentUIFramework(), 'Unexpected HighGUI backend')
    finally:
        cv2.destroyAllWindows()
    return {'version': cv2.__version__, 'backend': cv2.currentUIFramework(), 'shown': True}


def plotly():
    import plotly.graph_objects as go
    browser = os.environ.get('SCIENCE_ACCEPT_CHROMIUM') or shutil.which('chromium') or shutil.which('google-chrome')
    if not browser:
        return {'status': 'MANUAL VERIFICATION REQUIRED', 'reason': 'No Chromium browser for offline interaction check'}
    output = Path.cwd() / 'plot.html'
    # Use the chart API after first render and expose its resulting state in the
    # DOM. A static plot or a page with a JavaScript error cannot pass.
    post = """var gd=document.getElementById('{plot_id}');
    Plotly.relayout(gd, {'xaxis.range':[1,2]}).then(function(){
      if(gd._fullLayout.xaxis.range.join(',')==='1,2'){
        document.body.setAttribute('data-science-interaction','passed');
      }
    });"""
    go.Figure(go.Scatter(x=[0, 1, 2], y=[1, 4, 2])).write_html(output, include_plotlyjs=True, post_script=post)
    result = subprocess.run([browser, '--headless', '--disable-gpu', '--disable-background-networking',
                             '--no-first-run', '--disable-sync', '--host-resolver-rules=MAP * ~NOTFOUND',
                             '--user-data-dir=' + str(Path.cwd() / 'browser'), '--virtual-time-budget=10000',
                             '--dump-dom', output.as_uri()], capture_output=True, timeout=45)
    require(result.returncode == 0, 'Browser failed to open the offline chart (exit %s)' % result.returncode)
    require(b'data-science-interaction="passed"' in result.stdout, 'Plotly JavaScript interaction failed')
    return {'offline_browser': True, 'relayout_checked': True}


def worker(case, prefix):
    require(Path(sys.prefix).resolve() == prefix, 'Wrong Python prefix')
    if case == 'kernel_gui':
        return runtime().kernel(prefix, graphical=True)
    if case in ('identity', 'packages', 'reporting', 'video_capabilities', 'videos', 'kernel', 'gui'):
        return getattr(runtime(), case)(prefix)
    if case == 'numerics':
        return numerical()
    if case in ('cpu', 'cuda'):
        return torch_check(case)
    if case == 'nvcc':
        return runtime().package_report_tools().cuda_compiler_probe(prefix)
    if case == 'qtagg':
        return qtagg()
    if case == 'highgui':
        return highgui()
    return plotly()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--configuration', type=Path, help='Use a private copy of this Science configuration')
    parser.add_argument('--font-cache', type=Path, help='Copy regular native font cache files into the private home')
    parser.add_argument('--cases', choices=CASES, nargs='+', default=CASES)
    parser.add_argument('--worker', choices=CASES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    prefix = args.prefix.resolve()
    if args.worker:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        try:
            row = worker(args.worker, prefix)
            result = row if 'status' in row else {'status': 'PASS', 'details': row}
        except Exception as error:
            result = {'status': 'FAIL', 'reason': str(error)[:350]}
        print('SCIENCE_RESULT=' + json.dumps(result), flush=True)
        return 0 if result['status'] != 'FAIL' else 1
    if not args.output:
        parser.error('--output is required')
    rows = {}
    with tempfile.TemporaryDirectory(prefix='science-functional-') as tmp:
        home = Path(tmp)
        # Isolate all settings, package caches and generated reports. Keep the
        # active display/authority solely for the requested short-lived windows.
        if args.configuration:
            target = home / 'config/scientific-python/science-release.json'
            target.parent.mkdir(parents=True)
            shutil.copyfile(args.configuration, target)
        if args.font_cache:
            target = home / 'cache/fontconfig'
            target.mkdir(parents=True)
            for path in args.font_cache.iterdir():
                if path.is_file() and not path.is_symlink() and '.cache-' in path.name:
                    shutil.copyfile(path, target / path.name)
        env = {key: os.environ[key] for key in ('DISPLAY', 'XAUTHORITY', 'WAYLAND_DISPLAY',
               'XDG_SESSION_TYPE', 'XDG_RUNTIME_DIR', 'LANG', 'FONTCONFIG_FILE', 'FONTCONFIG_PATH',
               'SCIENCE_ACCEPT_CHROMIUM') if key in os.environ}
        env.update(HOME=tmp, PATH=str(prefix / 'bin') + os.pathsep + os.defpath, CONDA_PREFIX=str(prefix),
                   XDG_CONFIG_HOME=str(home / 'config'), XDG_CACHE_HOME=str(home / 'cache'),
                   XDG_DATA_HOME=str(home / 'data'), XDG_STATE_HOME=str(home / 'state'),
                   TMPDIR=tmp, PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1',
                   MPLCONFIGDIR=str(home / 'mpl'), CUDA_CACHE_PATH=str(home / 'cuda-cache'),
                   NUMBA_CACHE_DIR=str(home / 'numba-cache'), IPYTHONDIR=str(home / 'ipython'),
                   JUPYTER_RUNTIME_DIR=str(home / 'jupyter-runtime'), QT_API='pyqt5')
        for case in args.cases:
            command = [prefix / 'bin/python', '-IB', Path(__file__).resolve(), '--prefix', prefix, '--worker', case]
            with subprocess.Popen(command, env=env, cwd=home, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  text=True, errors='replace', start_new_session=True) as process:
                try:
                    output, _ = process.communicate(timeout=180)
                    values = [line.removeprefix('SCIENCE_RESULT=') for line in output.splitlines()
                              if line.startswith('SCIENCE_RESULT=')]
                    rows[case] = json.loads(values[-1]) if values else {
                        'status': 'FAIL', 'reason': 'Worker exit ' + str(process.returncode)}
                    if process.returncode and rows[case]['status'] == 'PASS':
                        rows[case] = {'status': 'FAIL', 'reason': 'Worker failed during shutdown, exit '
                                     + str(process.returncode)}
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.communicate()
                    rows[case] = {'status': 'FAIL', 'reason': 'Worker timeout'}
            print(case, rows[case]['status'], flush=True)
            args.output.write_text(json.dumps(rows, indent=2) + '\n')
    return int(any(row['status'] != 'PASS' for row in rows.values()))


if __name__ == '__main__':
    raise SystemExit(main())
