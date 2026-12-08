"""Scientific Python runtime and Validation checks on Windows.

Use runpy.run_path(..., run_name='__main__') in a Spyder kernel to check that
kernel's actual executable search path. Output contains no absolute paths.
"""
import argparse
import hashlib
import importlib
import importlib.metadata as md
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from packaging.version import Version

IMPORTS = ('numpy scipy pandas matplotlib seaborn sympy statsmodels sklearn skimage cv2 PIL '
           'imageio xarray h5py netCDF4 pyarrow openpyxl xlsxwriter jupyterlab ipykernel IPython '
           'spyder spyder_kernels numba tqdm pint uncertainties serial pip shapely exifread imageio_ffmpeg').split()
_bundle = Path(__file__).resolve().parent
_shared=_bundle/'shared' if (_bundle/'shared').is_dir() else _bundle.parent/'shared'
_origin_spec=importlib.util.spec_from_file_location('science_python_acceptance',_shared/'science_python_acceptance.py')
_provenance=importlib.util.module_from_spec(_origin_spec)
_origin_spec.loader.exec_module(_provenance)
_spec=importlib.util.spec_from_file_location('science_package_report',_shared/'science_package_report.py')
_package_report=importlib.util.module_from_spec(_spec);_spec.loader.exec_module(_package_report)
_DEFAULTS=json.loads((_shared/'science-release.default.json').read_text(encoding='utf-8-sig'))
RELEASE = json.loads((_bundle/'science-installer-release.json').read_text(encoding='utf-8-sig'))
_user_path = Path(os.environ['LOCALAPPDATA'])/'ScientificPython/science-release.json'
_user = json.loads(_user_path.read_text(encoding='utf-8-sig'))
_list = _user_path.with_name('packages.txt')
if _list.exists():
    if _list.is_symlink() or not _list.is_file():
        raise ValueError('Package list must be a regular file: ' + str(_list))
    _managed = _package_report.managed_requests()
    _user['ScientificPackages'] = [
        spec for spec in _user['ScientificPackages'] if _package_report.package_name(spec) in _managed
    ] + list(_package_report.ordinary_requests(_list))
RELEASE.update(_user)
_names = {_package_report.package_name(s) for s in _user['ScientificPackages']}
_aliases = {'sklearn':'scikit-learn','skimage':'scikit-image','cv2':'opencv','PIL':'pillow','netCDF4':'netcdf4','IPython':'ipython','serial':'pyserial','imageio_ffmpeg':'imageio-ffmpeg','spyder_kernels':'spyder'}
_aliases.update({module: package for package, module in _package_report.RELEASE_IMPORTS.items()})
IMPORTS = [m for m in IMPORTS if _aliases.get(m,m) in _names]
IMPORTS += [m for p,m in _package_report.RELEASE_IMPORTS.items() if p in _names]
QUICK_IMPORTS = {'numpy', 'scipy', 'pandas', 'matplotlib', 'cv2', 'IPython', 'ipykernel',
                 'spyder', 'spyder_kernels', 'reportlab', 'pypdf', 'jinja2', 'h5py', 'structlog'}

CUDA_STAGES = {
    'nvcc': 'Science NVCC detection',
    'visual_studio': 'Visual Studio / Build Tools detection',
    'compiler_environment': 'x64 compiler environment',
    'msvc': 'MSVC host compiler compatibility',
    'windows_sdk': 'Windows SDK',
    'native_compile': 'Native GPU kernel compilation',
    'native_execution': 'Native GPU kernel execution',
    'ptx_compile': 'PTX kernel compilation',
    'ptx_execution': 'PTX JIT execution',
}


def cuda_development_checks(prefix, capability, result, check, progress):
    module = _package_report.windows_cuda_tools()

    def show(stage, status):
        if progress:
            version = toolchain.report[stage].get('version')
            suffix = f' ({version})' if version else ''
            print(f'    {CUDA_STAGES[stage]}: {status}{suffix}', flush=True)
            progress(result)

    toolchain = module.WindowsCudaToolchain(prefix, progress=show)
    toolchain.report.update({stage: {'status': 'NOT TESTED'} for stage in CUDA_STAGES})
    result['optional']['cuda_toolchain'] = {'compute_capability': capability, 'stages': toolchain.report}

    def probe(ptx):
        try:
            return _package_report.cuda_compiler_probe(prefix, capability, ptx=ptx, toolchain=toolchain)
        except module.CudaProbeError as error:
            fields = error.fields.copy()
            stage = fields.pop('stage')
            state = toolchain.report[stage]
            state.update(fields)
            show(stage, state['status'])
            if fields['status'] == 'BLOCKED':
                for step in ('native_compile', 'native_execution', 'ptx_compile', 'ptx_execution'):
                    if toolchain.report[step]['status'] in ('NOT TESTED', 'RUNNING'):
                        toolchain.mark(step, 'BLOCKED', error_code=fields['error_code'])
                if progress and fields['error_code'] in {
                    'visual_studio_missing', 'msvc_missing', 'msvc_incompatible', 'windows_sdk_missing',
                }:
                    print('    Optional CUDA development prerequisites and compatible toolsets:',
                          'https://learn.microsoft.com/visualstudio/install/workload-component-id-vs-build-tools',
                          flush=True)
            raise

    compiled = check('cuda_development', lambda: probe(False), module.CudaProbeError)
    if compiled is not None:
        result['optional']['cuda_development'] = compiled
    native = result['checks']['cuda_development']
    if native['status'] == 'BLOCKED':
        result['checks']['cuda_ptx_jit'] = {key: value for key, value in native.items() if key != 'elapsed_seconds'}
        if progress:
            print('  cuda_ptx_jit: BLOCKED', flush=True)
            progress(result)
    elif compiled is not None or toolchain.report['native_compile']['status'] == 'PASS':
        jit = check('cuda_ptx_jit', lambda: probe(True), module.CudaProbeError)
        if jit is not None:
            result['optional']['cuda_ptx_jit'] = jit
    else:
        result['checks']['cuda_ptx_jit'] = {'status': 'NOT TESTED', 'reason': 'Native NVCC compilation did not pass.'}


def check_pytorch(prefix, quick, result, check, progress):
    requests = _package_report.PYTORCH_REQUESTS & _names
    if not requests:
        return []
    backend = _package_report.pytorch_backend(_user['ScientificPackages'])
    runtime = check('pytorch_backend', lambda: _package_report.pytorch_probe(requests, backend))
    if runtime is not None:
        result['optional']['pytorch'] = runtime
    if backend == 'cuda' and not quick:
        if runtime is not None:
            cuda_development_checks(prefix, runtime['compute_capability'], result, check, progress)
        else:
            for name in ('cuda_development', 'cuda_ptx_jit'):
                result['checks'][name] = {'status': 'BLOCKED', 'reason': 'PyTorch CUDA runtime did not pass.'}
    return [{'package': name, 'module': 'torch', 'status': result['checks']['pytorch_backend']['status']}
            for name in sorted(requests)]


def run(args, timeout=60):
    p = subprocess.run([str(x) for x in args], capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout)
    if p.returncode:
        raise RuntimeError('command_exit_' + str(p.returncode))
    return p.stdout + p.stderr

def package_records(prefix):
    records=[]
    for file in (Path(prefix)/'conda-meta').glob('*.json'):
        try:records.append(json.loads(file.read_text(encoding='utf-8')))
        except (ValueError,OSError):pass
    return records


def package_selection(prefix,imports=(),records=None):
    return _package_report.coverage(_user,_DEFAULTS,package_records(prefix) if records is None else records,imports)


def checks(prefix=None, gui=False, quick=False, inspect_opencl=False, progress=None):
    prefix = Path(prefix or sys.prefix).resolve()
    result = {'schema': 12, 'scope': 'quick' if quick else 'validation',
              'checks': {}, 'versions': {}, 'tools': {}, 'optional': {}}
    def check(name, fn, reported_error=()):
        started = time.monotonic()
        if progress:
            print(f'  {name}: RUNNING', flush=True)
        try:
            value = fn()
            if value is False: raise RuntimeError('unexpected_result')
            result['checks'][name] = {'status': 'PASS'}
            return value
        except Exception as exc:
            # Do not serialize messages, tracebacks, device names or environment values.
            result['checks'][name] = {'status': 'FAIL', 'error_type': type(exc).__name__}
            if isinstance(exc, reported_error):
                result['checks'][name].update(exc.fields)
                print(f'  {name}: {exc}', file=sys.stderr, flush=True)
            return None
        finally:
            if progress:
                row = result['checks'].get(name)
                if row is not None:
                    row['elapsed_seconds'] = round(time.monotonic() - started, 3)
                    print(f'  {name}: {row["status"]} ({row["elapsed_seconds"]:.1f} s)', flush=True)
                    progress(result)
    check('interpreter_prefix', lambda: Path(sys.prefix).resolve() == prefix)
    check('user_site_isolation', _provenance.user_site_disabled)
    check('python_release_gil', lambda: sys.version_info[:2] == tuple(map(int,RELEASE['Python'].split('.'))) and not bool(__import__('sysconfig').get_config_var('Py_GIL_DISABLED')))
    imports=[]
    for name in (name for name in IMPORTS if not quick or name in QUICK_IMPORTS):
        check('import_' + name, lambda name=name: _provenance.managed_import(name, prefix))
        imports.append({'package':_aliases.get(name,name).lower(),'module':name,'status':result['checks']['import_'+name]['status']})
    for name in ['spyder','spyder-kernels','ipykernel','numpy','numba','opencv','shapely','ExifRead','imageio-ffmpeg']:
        try: result['versions'][name] = md.version(name if name != 'opencv' else 'opencv-python')
        except md.PackageNotFoundError: pass
    check('spyder_version', lambda: Version(RELEASE['Spyder']) <= Version(md.version('spyder')) < Version('7'))
    records = package_records(prefix)
    meta = prefix / 'conda-meta'
    names = {record.get('name') for record in records}
    check('package_database', lambda: (meta / 'history').is_file() and bool(records) and None not in names
          and len(names) == len(records) == sum(1 for _ in meta.glob('*.json')))
    imports.extend(check_pytorch(prefix, quick, result, check, progress))
    result['package_selection']=package_selection(prefix,imports,records)
    check('effective_package_names',lambda: not result['package_selection']['missing_effective'])
    def record_ok(name, version=None, build=None):
        return any(r.get('name') == name and (version is None or re.fullmatch(version,r.get('version',''))) and
                   (build is None or re.search(build,r.get('build',''))) for r in records)
    check('arrow_cpu_variant', lambda: record_ok('apache-arrow-proc', build=r'^cpu$'))
    cv2 = check('opencv_import', lambda: _provenance.managed_import('cv2', prefix))
    check('opencv_qt6_variant', lambda: record_ok('opencv', None, r'^qt6') and
          Version(RELEASE['OpenCV']) <= Version(cv2.__version__) < Version(RELEASE['OpenCVMaxExclusive']))
    check('ffmpeg_gpl_variant', lambda: record_ok('ffmpeg',None,r'^gpl') and any(r.get('name')=='ffmpeg' and Version(RELEASE['FFmpeg'])<=Version(r['version'])<Version(RELEASE['FFmpegMaxExclusive']) for r in records))
    info = check('opencv_build_information', lambda: cv2.getBuildInformation()) or ''
    if inspect_opencl or not quick:
        result['opencl'] = (_package_report.opencv_opencl(cv2, prefix, info) if cv2 is not None else
                            dict.fromkeys(('compiled', 'available', 'enabled')))
    check('opencv_highgui_qt6', lambda: bool(re.search(r'GUI:\s+QT6', info)))
    check('opencv_ffmpeg_videoio', lambda: bool(re.search(r'FFMPEG:\s+YES', info)))
    check('opencv_directshow_backend', lambda: cv2.CAP_DSHOW in cv2.videoio_registry.getBackends())
    tools={n:prefix/'Library'/'bin'/(n+'.exe') for n in ['ffmpeg','ffprobe']}
    for name,exe in tools.items():
        check(name+'_present',lambda exe=exe: exe.is_file())
        check(name+'_search_identity',lambda name=name,exe=exe: bool(shutil.which(name)) and Path(shutil.which(name)).resolve() == exe.resolve())
        check(name+'_runs',lambda exe=exe: bool(run([exe,'-version']).strip()))
        if not quick and exe.is_file():
            with exe.open('rb') as f:
                result['tools'][name]={'sha256':hashlib.file_digest(f,'sha256').hexdigest(),'expected_prefix_search':result['checks'][name+'_search_identity']['status']}
    if quick:
        result['success'] = all(check['status'] == 'PASS' for check in result['checks'].values())
        return result

    if progress:
        print('  PDF and HTML reporting: RUNNING', flush=True)
    started = time.monotonic()
    result['checks']['reporting'] = _package_report.reporting_probe(_names)
    if progress:
        row = result['checks']['reporting']
        row['elapsed_seconds'] = round(time.monotonic() - started, 3)
        print(f'  PDF and HTML reporting: {row["status"]} ({row["elapsed_seconds"]:.1f} s)', flush=True)
        progress(result)
    check('spyder_kernels_console', lambda: _package_report.spyder_kernel_probe(prefix))
    ff=tools['ffmpeg']; probe=tools['ffprobe']
    def capabilities():
        for flag,features in [('-devices',['dshow','lavfi']),('-encoders',['ffv1','libx264']),
                              ('-decoders',['ffv1','rawvideo','mjpeg']),('-muxers',['matroska','tee','fifo','nut']),
                              ('-demuxers',['matroska'])]:
            output=run([ff,'-hide_banner',flag])
            if not all(re.search(r'\b'+x+r'\b',output) for x in features): return False
        return '--enable-gpl' in run([ff,'-version'])
    check('ffmpeg_capabilities',capabilities)
    def clip():
        with tempfile.TemporaryDirectory(prefix='science-media-') as tmp:
            file=Path(tmp)/'synthetic.mkv'
            run([ff,'-v','error','-f','lavfi','-i','testsrc2=size=64x48:rate=10','-frames:v','3','-c:v','ffv1',file])
            metadata=json.loads(run([probe,'-v','error','-show_streams','-show_packets','-of','json',file]))
            assert metadata['streams'][0]['codec_name']=='ffv1'
            times=[float(p['pts_time']) for p in metadata['packets'] if p.get('codec_type')=='video']
            assert len(times)==3 and all(b>a for a,b in zip(times,times[1:]))
            run([ff,'-v','error','-i',file,'-f','null','-'])
            cap=cv2.VideoCapture(str(file),cv2.CAP_FFMPEG)
            try:
                assert cap.isOpened()
                assert sum(bool(cap.read()[0]) for _ in range(3))==3
            finally: cap.release()
        return True
    check('ffv1_mkv_roundtrip_pts_opencv',clip)
    def geometry():
        from shapely.geometry import Polygon
        return Polygon([(0,0),(1,0),(1,1)]).area == 0.5
    if 'shapely' in _names: check('shapely_geos',geometry)
    if shutil.which('mkvmerge'):
        result['optional']['mkvtoolnix']='PASS' if check('mkvmerge',lambda: 'mkvmerge' in run(['mkvmerge','--version'])) else 'FAIL'
    else: result['optional']['mkvtoolnix']='NOT_INSTALLED: required for retiming; see EXTERNAL_TOOLS.md'
    if gui:
        def window():
            import numpy as np
            cv2.namedWindow('Scientific Python V12 check')
            try:
                cv2.imshow('Scientific Python V12 check',np.zeros((120,160,3),np.uint8))
                cv2.waitKey(500)
            finally: cv2.destroyAllWindows()
            return True
        check('highgui_window',window)
    result['success']=all(v['status'] == 'PASS' or (name == 'reporting' and v['status'] == 'SKIP')
                          for name, v in result['checks'].items())
    statuses = {row['status'] for row in result['checks'].values()}
    result['status'] = 'PASS' if result['success'] else 'FAIL' if 'FAIL' in statuses else 'BLOCKED'
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--prefix')
    parser.add_argument('--output')
    parser.add_argument('--gui',action='store_true')
    parser.add_argument('--quick', action='store_true', help='Run installation smoke checks without media or compiler validation.')
    parser.add_argument('--opencl', action='store_true', help='Include OpenCV OpenCL status in a diagnostic Quick Check.')
    parser.add_argument('--progress', action='store_true', help='Show and save completed runtime checks.')
    args=parser.parse_args()
    if args.quick and args.gui:
        parser.error('--gui requires the full Validation run.')
    if args.progress:
        spec = importlib.util.spec_from_file_location('science_validation', _shared/'science_validation.py')
        validation = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(validation)
        output = Path(args.output) if args.output else None
        def checkpoint(result):
            validation.write_report(output, {**result, 'success': False, 'status': 'RUNNING'})
    try: result=checks(args.prefix,args.gui,args.quick,args.opencl,checkpoint if args.progress else None)
    except Exception as exc:
        result={'success':False,'error_type':type(exc).__name__,'package_selection':package_selection(Path(args.prefix or sys.prefix))}
    payload=json.dumps(result,ensure_ascii=True,indent=2)
    if args.progress:
        validation.write_report(output, result)
    else:
        if args.output: Path(args.output).write_text(payload+'\n',encoding='utf-8')
        print(payload)
    sys.exit(0 if result['success'] else 1)
