#!/usr/bin/env python3
"""Bounded, non-hardware Ubuntu acceptance probes. Reports contain no raw logs."""
import argparse
import importlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import tempfile
import traceback

BUNDLE = Path(__file__).resolve().parent


def command(argv, timeout=45):
    result = subprocess.run([str(a) for a in argv], capture_output=True, text=True,
                            encoding='utf-8', errors='replace', timeout=timeout)
    if result.returncode:
        raise RuntimeError('Command failed, exit ' + str(result.returncode))
    return result.stdout + result.stderr


def require(value, reason):
    if not value:
        raise AssertionError(reason)


def metadata(prefix):
    installed = {}
    for file in (prefix / 'conda-meta').glob('*.json'):
        row = json.loads(file.read_text(encoding='utf-8'))
        name = row['name']
        if name in installed:
            raise ValueError('Duplicate installed package records: ' + name)
        installed[name] = row
    return installed


def identity(prefix):
    require(Path(sys.prefix).resolve() == prefix.resolve(), 'Wrong Python prefix')
    require(Path(os.environ.get('CONDA_PREFIX', '/missing')).resolve() == prefix.resolve(), 'Environment was not activated')
    require(python_acceptance_tools().user_site_disabled(), 'User Python site is enabled or on sys.path')
    for name in ['ffmpeg', 'ffprobe']:
        resolved = shutil.which(name)
        require(resolved and Path(resolved).resolve() == (prefix / 'bin' / name).resolve(), 'Wrong executable: ' + name)
    return {'python_in_science': True, 'conda_prefix_matches': True, 'ffmpeg_in_science': True, 'ffprobe_in_science': True}


def frontend_receipt(prefix):
    launch_id = os.environ.get('SCIENCE_SPYDER_LAUNCH_ID', '')
    require(bool(re.fullmatch('[0-9a-f]{32}', launch_id)), 'Kernel did not inherit a managed Spyder launch')
    receipt = prefix.parent.parent / '.science-launch' / (launch_id + '.json')
    require(receipt.is_file(), 'Matching frontend launch receipt is missing')
    value = json.loads(receipt.read_text(encoding='utf-8'))
    require(value.get('launch_id') == launch_id and value.get('status') == 'PASS', 'Frontend launch receipt does not match this kernel')
    require(all(value.get(key) is True for key in ['python_in_science', 'conda_prefix_matches', 'ffmpeg_in_science', 'ffprobe_in_science']), 'Frontend activation was not verified')
    return {'status': 'PASS', 'same_launch_as_kernel': True, 'python_in_science': True, 'ffmpeg_in_science': True, 'ffprobe_in_science': True}


def policy_manager():
    # This module is also loaded by path from a Spyder kernel outside BUNDLE.
    spec = importlib.util.spec_from_file_location('science_policy_runtime', BUNDLE / 'science-manager.py')
    manager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(manager)
    return manager


def package_report_tools():
    shared=BUNDLE/'shared' if (BUNDLE/'shared').is_dir() else BUNDLE.parent/'shared'
    spec=importlib.util.spec_from_file_location('science_package_report',shared/'science_package_report.py')
    tools=importlib.util.module_from_spec(spec);spec.loader.exec_module(tools)
    return tools


def python_acceptance_tools():
    shared = BUNDLE / 'shared' if (BUNDLE / 'shared').is_dir() else BUNDLE.parent / 'shared'
    spec = importlib.util.spec_from_file_location('science_python_acceptance', shared / 'science_python_acceptance.py')
    tools = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tools)
    return tools


def package_selection(prefix):
    manager=policy_manager()
    return package_report_tools().coverage(manager.release(),manager.science_config.defaults(BUNDLE),metadata(prefix).values())


def packages(prefix, quick=False):
    manager = policy_manager()
    config = manager.release()
    installed = metadata(prefix)
    tools = package_report_tools()
    defaults = manager.science_config.defaults(BUNDLE)
    imports = []
    manager.require_installed_requests(installed, config)
    require(sys.version_info[:2] == (3, 14), 'Python 3.14 is required')
    require(not hasattr(sys, '_is_gil_enabled') or sys._is_gil_enabled(), 'GIL must be enabled')
    modules = ['numpy', 'scipy', 'pandas', 'matplotlib', 'seaborn', 'sympy', 'statsmodels', 'sklearn',
               'skimage', 'cv2', 'PIL', 'imageio', 'xarray', 'h5py', 'netCDF4', 'pyarrow', 'openpyxl',
               'xlsxwriter', 'jupyterlab', 'ipykernel', 'IPython', 'spyder', 'spyder_kernels', 'numba',
               'tqdm', 'pint', 'uncertainties', 'serial', 'pip', 'shapely', 'exifread', 'imageio_ffmpeg']
    package_names = {manager.spec_name(s) for s in config['ScientificPackages']}
    aliases = {'sklearn':'scikit-learn','skimage':'scikit-image','cv2':'opencv','PIL':'pillow','netCDF4':'netcdf4','IPython':'ipython','serial':'pyserial','imageio_ffmpeg':'imageio-ffmpeg','spyder_kernels':'spyder'}
    aliases.update({module: package for package, module in tools.RELEASE_IMPORTS.items()})
    modules = [name for name in modules if aliases.get(name, name) in package_names]
    for package, module in tools.RELEASE_IMPORTS.items():
        if package in package_names: modules.append(module)
    if quick:
        quick_modules = {'numpy', 'scipy', 'pandas', 'cv2', 'matplotlib', 'IPython', 'ipykernel', 'spyder',
                         'spyder_kernels', 'reportlab', 'pypdf', 'jinja2', 'h5py', 'structlog'}
        modules = [name for name in modules if name in quick_modules]
        command([prefix / 'bin/ffmpeg', '-version'], timeout=15)
    provenance = python_acceptance_tools() if Path(sys.prefix).resolve() == prefix.resolve() else None
    for name in modules:
        item={'package':aliases.get(name,name).lower(),'module':name,'status':'PASS'}
        try:
            if provenance is None:
                importlib.import_module(name)
            else:
                provenance.managed_import(name, prefix)
        except Exception as exc:
            item['status']='FAIL';imports.append(item)
            failure=AssertionError('Import failed: ' + name + ' (' + type(exc).__name__ + ')')
            failure.package_selection=tools.coverage(config,defaults,installed.values(),imports)
            raise failure from exc
        imports.append(item)
    probes = {}
    if not quick and {'numpy','numba'} <= package_names:
        import numpy as np
        import numba
        @numba.njit
        def total(values): return values.sum()
        require(total(np.arange(5)) == 10, 'Numba JIT failed');probes['numba_jit']=True
    if not quick and 'pyarrow' in package_names:
        import pyarrow as pa
        require(pa.array([1,2,3]).to_pylist()==[1,2,3], 'Arrow failed');probes['arrow_cpu']=True
    if not quick and 'shapely' in package_names:
        import shapely.geometry
        require(shapely.geometry.Point(0,0).buffer(1).area>3, 'GEOS failed');probes['geos']=True
    torch_requests = tools.PYTORCH_REQUESTS & package_names
    if torch_requests:
        backend = tools.pytorch_backend(config['ScientificPackages'])
        probes['pytorch'] = tools.pytorch_probe(torch_requests, backend)
        if backend == 'cuda' and not quick:
            probes['cuda_development'] = tools.cuda_compiler_probe(prefix, probes['pytorch']['compute_capability'])
        imports.extend({'package': name, 'module': 'torch', 'status': 'PASS'} for name in sorted(torch_requests))
    return dict(probes, imports=len(modules), package_selection=tools.coverage(config,defaults,installed.values(),imports), versions={name: installed[name]['version'] for name in ['python','opencv','ffmpeg','spyder']})


def reporting(prefix):
    require(Path(sys.prefix).resolve() == prefix.resolve(), 'Wrong Python prefix for reporting')
    manager = policy_manager()
    names = {manager.spec_name(s) for s in manager.release()['ScientificPackages']}
    return package_report_tools().reporting_probe(names)


def video_capabilities(prefix):
    import cv2
    info = cv2.getBuildInformation()
    require(re.search(r'^\s*GUI:\s+QT6\b', info, re.I | re.M) is not None, 'Qt6 HighGUI build required')
    require(re.search(r'FFMPEG:\s+YES', info), 'OpenCV FFmpeg I/O disabled')
    backends = [cv2.videoio_registry.getBackendName(b) for b in cv2.videoio_registry.getBackends()]
    require('V4L2' in backends and 'FFMPEG' in backends, 'V4L2/FFMPEG backends missing')
    ffmpeg = prefix / 'bin/ffmpeg'
    versions = command([ffmpeg, '-version'])
    require('--enable-gpl' in versions, 'GPL build required')
    for option, names in [('-devices', ['video4linux2', 'lavfi']), ('-encoders', ['ffv1', 'libx264']),
                          ('-muxers', ['matroska', 'tee', 'fifo', 'nut'])]:
        output = command([ffmpeg, '-hide_banner', option])
        for name in names:
            require(name in output, option + ' missing ' + name)
    libraries = json.loads(command([prefix / 'bin/ffprobe', '-v', 'error', '-show_library_versions', '-of', 'json']))
    return {'opencv': cv2.__version__, 'qt6_highgui': True, 'v4l2_compiled': True, 'backends': backends,
            'ffmpeg_gpl9': True, 'libraries': {r['name']: r['major'] for r in libraries['library_versions']}}


def probe_video(prefix, file, expected):
    data = json.loads(command([prefix / 'bin/ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames',
                               '-show_streams', '-show_frames', '-of', 'json', file]))
    stream = data['streams'][0]
    require(stream['codec_name'] == 'ffv1', 'FFV1 required')
    require(int(stream['nb_read_frames']) == expected, 'Wrong frame count')
    pts = [float(frame['best_effort_timestamp_time']) for frame in data['frames']]
    require(len(pts) == expected and all(b > a for a, b in zip(pts, pts[1:])), 'Nonmonotonic PTS')
    return {'frames': expected, 'codec': 'ffv1', 'monotonic_pts': True}


def videos(prefix):
    import cv2
    import numpy as np
    with tempfile.TemporaryDirectory(prefix='science-video-') as tmp:
        first = Path(tmp) / 'ffmpeg.mkv'
        command([prefix / 'bin/ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=64x48:rate=10',
                 '-frames:v', '3', '-c:v', 'ffv1', '-pix_fmt', 'bgr0', '-y', first])
        second = Path(tmp) / 'opencv.mkv'
        writer = cv2.VideoWriter(str(second), cv2.CAP_FFMPEG, cv2.VideoWriter_fourcc(*'FFV1'), 10, (64, 48))
        try:
            require(writer.isOpened(), 'VideoWriter failed to open')
            for frame in range(5):
                writer.write(np.full((48, 64, 3), frame * 40, dtype=np.uint8))
        finally:
            writer.release()
        results = {}
        for file, count in [(first, 3), (second, 5)]:
            results[file.stem] = probe_video(prefix, file, count)
            capture = cv2.VideoCapture(str(file), cv2.CAP_FFMPEG)
            read = 0
            try:
                require(capture.isOpened(), 'VideoCapture failed to open')
                while True:
                    ok, image = capture.read()
                    if not ok:
                        break
                    require(image.shape[:2] == (48, 64), 'Wrong dimensions')
                    if file == second:
                        require(int(np.abs(image.astype(np.int16) - read * 40).max()) == 0, 'FFV1 lossless pixel check failed')
                    read += 1
            finally:
                capture.release()
            require(read == count, 'OpenCV read-back frame count mismatch')
        return results


def kernel(prefix, graphical=False):
    source = Path(__file__).resolve() if graphical else None
    return package_report_tools().spyder_kernel_probe(prefix, graphical_source=source)


def gui(prefix):
    # Preserve the combined Qt5/Qt6 probe when Matplotlib is explicitly requested.
    from qtpy.QtWidgets import QApplication
    manager = policy_manager()
    requested={manager.spec_name(s) for s in manager.release()['ScientificPackages']}
    import cv2
    import numpy as np
    application = QApplication.instance() or QApplication([])
    figure = None
    if 'matplotlib' in requested:
        import matplotlib
        matplotlib.use('QtAgg')
        import matplotlib.pyplot as plt
        figure = plt.figure()
    try:
        if figure is not None:
            plt.plot([0, 1], [0, 1]); plt.show(block=False)
        cv2.namedWindow('Scientific Python automatic HighGUI check', cv2.WINDOW_NORMAL)
        cv2.imshow('Scientific Python automatic HighGUI check', np.zeros((80, 100, 3), np.uint8))
        for _ in range(12):
            application.processEvents(); cv2.waitKey(20)
    finally:
        cv2.destroyAllWindows()
        if figure is not None: plt.close(figure)
        application.processEvents()
    return {'qt_matplotlib': True if figure is not None else 'SKIP: not requested', 'opencv_highgui_window': True, 'platform_forced': False}


def opencl(prefix):
    import cv2
    return package_report_tools().opencv_opencl(cv2, prefix)


STAGES = {'identity': identity, 'packages': packages, 'reporting': reporting, 'video_capabilities': video_capabilities,
          'videos': videos, 'kernel': kernel, 'gui': gui, 'opencl': opencl}


def startup_report(prefix):
    spec = importlib.util.spec_from_file_location('runtime_startup_test', BUNDLE / 'science_startup.py')
    startup = importlib.util.module_from_spec(spec); spec.loader.exec_module(startup)
    return startup.run(prefix, Path.home() / '.local/bin/science-spyder')


def run_checks(prefix, use_kernel=False, gui_auto=False, quick=False, progress=None):
    report = {'schema': 4, 'checks': {}, 'hardware_camera': {'status': 'SKIP', 'reason': 'No hardware access requested'}}
    report['external_tools'] = {name: bool(shutil.which(name)) for name in ['v4l2-ctl', 'udevadm', 'mkvmerge', 'fuser', 'lsusb', 'strace', 'xrandr']}
    report['external_tools']['gnu_time'] = Path('/usr/bin/time').is_file()
    selected = ['identity', 'packages'] if quick else ['identity', 'packages', 'reporting', 'video_capabilities', 'videos', 'opencl']
    if use_kernel:
        selected.append('kernel')
    startup = importlib.util.module_from_spec(startup_spec := importlib.util.spec_from_file_location('runtime_spyder_startup', BUNDLE / 'science_startup.py'))
    startup_spec.loader.exec_module(startup)
    if gui_auto and startup.graphical_session(os.environ):
        selected.append('gui')
    else:
        report['checks']['gui'] = {'status': 'SKIP', 'reason': 'No desktop display or GUI check not requested'}
    for stage in selected:
        if progress:
            print(f'  {stage}: RUNNING', flush=True)
            started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix='science-probe-') as tmp:
                env = os.environ.copy()
                env.update(MPLCONFIGDIR=tmp, JUPYTER_CONFIG_DIR=tmp, IPYTHONDIR=tmp)
                args = [sys.executable, str(Path(__file__).resolve()), '--prefix', str(prefix), '--stage', stage]
                if quick:
                    args.append('--quick')
                result = subprocess.run(args, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                        timeout=180 if stage in ['packages', 'reporting', 'kernel'] else 90)
                if result.stderr:
                    print('[' + stage + '] ' + result.stderr, file=sys.stderr, end='', flush=True)
                if result.returncode and 'SCIENCE_RESULT=' not in result.stdout:
                    print('[' + stage + '] ' + result.stdout, file=sys.stderr, end='', flush=True)
                if result.returncode:
                    value = {'status': 'FAIL', 'reason': 'Probe process failed', 'exit_code': result.returncode}
                    try:
                        value = json.loads(result.stdout.split('SCIENCE_RESULT=')[-1])
                    except ValueError:
                        pass
                else:
                    value = json.loads(result.stdout.split('SCIENCE_RESULT=')[-1])
                report['checks'][stage] = value
        except subprocess.TimeoutExpired:
            report['checks'][stage] = {'status': 'FAIL', 'reason': 'Probe timed out'}
        row = report['checks'][stage]
        if progress:
            row['elapsed_seconds'] = round(time.monotonic() - started, 3)
            print(f'  {stage}: {row["status"]} ({row["elapsed_seconds"]:.1f} s)', flush=True)
            progress(report)
        else:
            print(stage + ': ' + row['status'], flush=True)
        if stage == 'opencl' and report['checks'][stage]['status'] == 'PASS':
            print('OpenCV OpenCL: ' + json.dumps(report['checks'][stage]['details']), flush=True)
    if gui_auto:
        try:
            value = startup_report(prefix)
        except Exception as error:
            value = {'status': 'FAIL', 'reason': str(error), 'fontconfig_validation': {'status': 'PENDING'}}
    else:
        value = {'status': 'SKIP', 'reason': 'Graphical startup check not requested', 'fontconfig_validation': {'status': 'SKIP'}}
    report['checks']['spyder_startup'] = value
    report['checks']['fontconfig_validation'] = value.get('fontconfig_validation', {'status': 'PENDING'})
    print('spyder_startup: ' + value['status'], flush=True)
    report['status'] = 'FAIL' if any(v['status'] in ['FAIL', 'BLOCKED'] for v in report['checks'].values()) else 'PENDING' if any(v['status'] == 'PENDING' for v in report['checks'].values()) else 'PASS'
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--prefix', type=Path, required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--kernel', action='store_true')
    parser.add_argument('--gui-auto', action='store_true')
    parser.add_argument('--quick', action='store_true')
    parser.add_argument('--progress', action='store_true', help='Show and save completed runtime checks.')
    parser.add_argument('--stage', choices=STAGES)
    args = parser.parse_args()
    if args.stage:
        try:
            details = packages(args.prefix, quick=args.quick) if args.stage == 'packages' else STAGES[args.stage](args.prefix)
            result = details if args.stage == 'reporting' else {'status': 'PASS', 'details': details}
        except Exception as exc:
            traceback.print_exc(file=sys.stderr)
            result = {'status': 'FAIL', 'error_type': type(exc).__name__, 'reason': str(exc)[:1000]}
            if args.stage == 'packages':
                try:result['details']={'package_selection':getattr(exc,'package_selection',None) or package_selection(args.prefix)}
                except Exception:pass  # Invalid configuration is already reported as failure.
        print('SCIENCE_RESULT=' + json.dumps(result), flush=True)
        # All probes and kernel resources have been explicitly closed above.
        os._exit(0 if result['status'] in ('PASS', 'SKIP') else 1)
    if args.progress:
        shared = BUNDLE / 'shared' if (BUNDLE / 'shared').is_dir() else BUNDLE.parent / 'shared'
        spec = importlib.util.spec_from_file_location('science_validation', shared / 'science_validation.py')
        validation = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validation)

        def checkpoint(result):
            validation.write_report(args.output, {**result, 'status': 'RUNNING'})
    report = run_checks(args.prefix, args.kernel, args.gui_auto, quick=args.quick,
                        progress=checkpoint if args.progress else None)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if args.progress:
            validation.write_report(args.output, report)
        else:
            args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return 0 if report['status'] in ['PASS', 'PENDING'] else 1


if __name__ == '__main__':
    sys.exit(main())
