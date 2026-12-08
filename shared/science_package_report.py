"""Shared package coverage and functional probes for the Science runtime checks."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

RELEASE_IMPORTS={'shap':'shap','pywavelets':'pywt','optuna':'optuna','plotly':'plotly',
                 'hypothesis':'hypothesis','polars':'polars','xgboost':'xgboost',
                 'reportlab':'reportlab','pypdf':'pypdf','jinja2':'jinja2','structlog':'structlog'}


def package_name(spec):
    # The platform validator admits named MatchSpecs. Versions/builds/attributes
    # do not change the identity; final MatchSpec semantics remain Micromamba's.
    match=re.match(r'^(?:[^\s]+::)?([A-Za-z0-9_][A-Za-z0-9_.-]*)(?=[\[=<>!~ ]|$)',spec)
    if not match:raise ValueError('Invalid named package request: '+str(spec))
    return match[1].lower()


def managed_requests():
    schema = Path(__file__).with_name('science-release.schema.json')
    return frozenset(json.loads(schema.read_text(encoding='utf-8-sig'))['x-managed-requests'])


def ordinary_requests(path, identify=package_name):
    managed = managed_requests()
    for number, line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(), 1):
        spec = line.strip()
        if not spec or spec.startswith('#'):
            continue
        try:
            if identify(spec) in managed:
                raise ValueError('This request is managed by the installer. Use menu O for PyTorch.')
        except ValueError as error:
            raise ValueError(f'{path}:{number}: {error}') from error
        yield spec


def coverage(configuration,defaults,records,import_checks=()):
    required={package_name(s) for s in configuration['ScientificPackages']}
    release={package_name(s) for s in defaults['ScientificPackages']}
    installed={r['name'].lower() for r in records}
    checks=list(import_checks);groups={}
    for check in checks:groups.setdefault(check['package'],[]).append(check['status'])
    return {'scope':'effective-user-configuration','status':'FAIL' if required-installed or any(c['status']=='FAIL' for c in checks) else 'PASS',
            'effective_requested':sorted(required),'release_defaults':sorted(release),'installed':sorted(installed),
            'release_default_coverage':'COMPLETE' if release<=installed else 'INCOMPLETE',
            'release_default_requests':'ALL_REQUESTED' if release<=required else 'DIFFERS',
            'missing_effective':sorted(required-installed),'release_not_requested':sorted(release-required),
            'release_not_installed':sorted(release-installed),'user_extra_requests':sorted(required-release),
            'verified_imports':sorted(p for p,statuses in groups.items() if all(s=='PASS' for s in statuses)),
            'imports_not_checked':sorted(required-set(groups)),'import_checks':checks}


def reporting_probe(requested):
    """Run only formats covered by the active requests, in a clean Python process."""
    requirements = {'pdf': {'reportlab', 'pypdf', 'matplotlib'}, 'html': {'jinja2', 'plotly'}}
    details = {}
    selected = []
    for name, packages in requirements.items():
        missing = packages - requested
        if missing:
            details[name] = {'status': 'SKIP', 'missing_requests': sorted(missing)}
        else:
            selected.append(name)
    if not selected:
        return {'status': 'SKIP', 'details': details}

    script = Path(__file__).with_name('science_reporting.py')
    try:
        # The parent can remove partial files even if the child times out.
        with tempfile.TemporaryDirectory(prefix='science-reporting-probe-') as temporary:
            env = dict(os.environ, TMPDIR=temporary, TMP=temporary, TEMP=temporary)
            child = subprocess.run([sys.executable, '-IB', str(script), '--checks', *selected],
                                   env=env, capture_output=True, text=True, encoding='utf-8', timeout=90)
        results = json.loads(child.stdout)
        if set(results) != set(selected) or any(results[n]['status'] not in ('PASS', 'FAIL') for n in selected):
            raise ValueError('Incomplete reporting result')
        details.update(results)
        failed = child.returncode != 0 or any(results[n]['status'] == 'FAIL' for n in selected)
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as error:
        for name in selected:
            details[name] = {'status': 'FAIL', 'reason': type(error).__name__}
        failed = True
    return {'status': 'FAIL' if failed else 'PASS', 'details': details}


PYTORCH_REQUESTS = frozenset({'pytorch', 'pytorch-cpu', 'pytorch-gpu'})
PYTORCH_BUILD_ATTRIBUTE = re.compile(
    r'''(?:\[|,)\s*build\s*=\s*(?P<quote>['"]?)(?P<build>[\w.*+-]+)(?P=quote)\s*(?=[,\]])'''
)
PYTORCH_POSITIONAL_BUILD = re.compile(r'^(?:[^\s]+::)?pytorch(?:==?[\w.*+!-]+=|\s+[^\s\[]+\s+)([\w.*+-]+)\s*$', re.I)


def pytorch_backend(specs):
    # Describe the request independently of what is installed.
    backends = set()
    for spec in specs:
        name = package_name(spec)
        if name in ('pytorch-cpu', 'pytorch-gpu'):
            backends.add('cpu' if name == 'pytorch-cpu' else 'cuda')
        elif name == 'pytorch':
            attr = PYTORCH_BUILD_ATTRIBUTE.search(spec)
            positional = PYTORCH_POSITIONAL_BUILD.search(spec)
            build = attr['build'] if attr else positional[1] if positional else ''
            backends.add(next((backend for backend in ('cpu', 'cuda') if build.startswith(backend)), 'automatic'))
    if len(backends) > 1:
        backends.discard('automatic')
    if len(backends) > 1:
        return 'conflicting'
    return next(iter(backends), 'none')


CUDA = r"""#include <cuda_runtime.h>
#include <cstdio>
__global__ void add(int *v) { v[threadIdx.x] = 3 * threadIdx.x + 1; }
bool checked(cudaError_t result) {
    if (result == cudaSuccess) return true;
    std::fprintf(stderr, "%s (%d)\n", cudaGetErrorString(result), int(result));
    return false;
}
int main() {
    int *d, h[16];
    if (!checked(cudaMalloc(&d, sizeof h))) return 1;
    add<<<1,16>>>(d);
    if (!checked(cudaGetLastError())) return 2;
    if (!checked(cudaDeviceSynchronize()) || !checked(cudaMemcpy(h, d, sizeof h, cudaMemcpyDeviceToHost))) return 2;
    if (!checked(cudaFree(d))) return 3;
    for (int i=0; i<16; ++i) if (h[i] != 3*i+1) return 4;
    std::puts("verified 16 GPU values");
}
"""


def windows_cuda_tools():
    spec = importlib.util.spec_from_file_location('science_cuda_windows', Path(__file__).with_name('science_cuda_windows.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cuda_compiler_probe(prefix, capability=None, *, ptx=False, toolchain=None):
    """Compile a synthetic kernel with this prefix and validate its results on the GPU."""
    prefix = Path(prefix).resolve()
    windows = os.name == 'nt'
    if windows and toolchain is None:
        toolchain = windows_cuda_tools().WindowsCudaToolchain(prefix)
    nvcc = toolchain.nvcc if windows else prefix / 'bin/nvcc'
    architecture = 'sm_' + ''.join(str(v) for v in capability) if capability else 'native'
    if ptx and not capability:
        raise ValueError('PTX JIT validation needs the detected GPU compute capability.')
    host = prefix / 'bin/x86_64-conda-linux-gnu-c++'
    cuda_129 = os.name != 'nt' and any((prefix / 'conda-meta').glob('cuda-version-12.9-*.json'))
    if cuda_129 and not host.is_file():
        raise RuntimeError('The CUDA 12.9 host compiler is missing from this prefix.')
    with tempfile.TemporaryDirectory(prefix='science-cuda-') as temporary:
        root = Path(temporary)
        source = root / 'acceptance.cu'
        executable = root / ('cuda-check.exe' if windows else 'cuda-check')
        source.write_text(CUDA, encoding='ascii')
        if capability:
            virtual = architecture.replace('sm_', 'compute_')
            target = virtual if ptx else architecture
            cmd = [nvcc, f'--generate-code=arch={virtual},code={target}']
        else:
            cmd = [nvcc, '-arch=' + architecture]
        if cuda_129:
            cmd.extend(('-ccbin', host))
        cmd.extend((source, '-o', executable))
        if windows:
            toolchain.compile_and_run(cmd, executable, root, ptx)
        else:
            result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, errors='replace', timeout=100)
            if result.returncode:
                reason = next((line for line in (result.stdout + result.stderr).splitlines()
                               if 'error' in line.lower() or 'fatal' in line.lower()), 'compiler failed')
                raise RuntimeError(reason[:240])
            execution = subprocess.run([executable], cwd=root, capture_output=True, text=True, timeout=30)
            if execution.returncode:
                raise RuntimeError(execution.stderr.strip()[:240] or f'GPU probe exited {execution.returncode}.')
            if execution.stdout.strip() != 'verified 16 GPU values':
                raise RuntimeError('Incorrect CUDA result')
    return {'compiled': True, 'kernel_executed': True, 'checked_values': 16,
            'architecture': target if ptx else architecture, 'ptx_jit': ptx}


def pytorch_probe(requested, backend=None):
    """Verify the actual backend when the user explicitly requests PyTorch."""
    if not PYTORCH_REQUESTS.intersection(requested):
        return None
    import torch

    if (backend == 'cpu' or 'pytorch-cpu' in requested) and torch.version.cuda is not None:
        raise RuntimeError('The requested CPU-only PyTorch is a CUDA build.')
    matrix = torch.tensor([[1.0, 2.0], [3.0, 4.0]], device='cpu', requires_grad=True)
    product = matrix @ matrix
    expected = [[7.0, 10.0], [15.0, 22.0]]
    if product.tolist() != expected:
        raise RuntimeError('PyTorch CPU matrix multiplication failed.')
    product.sum().backward()
    if matrix.grad is None or matrix.grad.tolist() != [[7.0, 11.0], [9.0, 13.0]]:
        raise RuntimeError('PyTorch CPU autograd failed.')

    available = torch.cuda.is_available()
    if (backend == 'cuda' or 'pytorch-gpu' in requested) and not available:
        raise RuntimeError('PyTorch cannot access a compatible NVIDIA CUDA device.')
    report = {'version': str(torch.__version__), 'backend': 'cpu',
              'compiled_cuda': torch.version.cuda, 'cuda_available': available,
              'cpu_matrix_multiplication': True, 'autograd': True}
    if available:
        gpu = matrix.detach().to('cuda')
        gpu_product = gpu @ gpu
        torch.cuda.synchronize(gpu.device)
        if gpu_product.cpu().tolist() != expected:
            raise RuntimeError('PyTorch CUDA computation or transfer failed.')
        report.update(backend='cuda', device_name=torch.cuda.get_device_name(gpu.device),
                      compute_capability=list(torch.cuda.get_device_capability(gpu.device)),
                      cuda_matrix_multiplication=True, cpu_gpu_transfers=True, cuda_synchronized=True)
    return report
def opencv_opencl(cv2, prefix, build_info=None):
    """Keep the build flag separate from the current driver's availability and enable state."""
    info = cv2.getBuildInformation() if build_info is None else build_info
    flags = re.search(r'^\s*OpenCL:\s*(YES|NO)\b', info, re.MULTILINE)
    compiled = flags.group(1) == 'YES' if flags else None
    if compiled is None:
        include = Path(prefix) / ('Library/include' if os.name == 'nt' else 'include')
        for relative in ('opencv4/opencv2/cvconfig.h', 'opencv2/cvconfig.h'):
            try:
                header = (include / relative).read_text(encoding='ascii', errors='replace')
            except OSError:
                continue
            flags = re.search(r'^\s*(?:/\*\s*)?#(define|undef)\s+HAVE_OPENCL\b', header, re.MULTILINE)
            if flags:
                compiled = flags.group(1) == 'define'
                break
    return {'compiled': compiled, 'available': bool(cv2.ocl.haveOpenCL()), 'enabled': bool(cv2.ocl.useOpenCL())}


def spyder_kernel_probe(prefix, graphical_source=None):
    from jupyter_client import KernelManager

    windows = os.name == 'nt'
    python = prefix / ('python.exe' if windows else 'bin/python')
    tools = prefix / ('Library/bin' if windows else 'bin')
    suffix = '.exe' if windows else ''
    code = (
        'import sys, os, shutil, pathlib, numpy, cv2\n'
        'p = pathlib.Path(sys.prefix).resolve()\n'
        f'assert p == pathlib.Path({str(prefix)!r}).resolve()\n'
        "assert pathlib.Path(os.environ['CONDA_PREFIX']).resolve() == p\n"
        f"assert pathlib.Path(shutil.which('ffmpeg')).resolve() == pathlib.Path({str(tools / ('ffmpeg' + suffix))!r}).resolve()\n"
        f"assert pathlib.Path(shutil.which('ffprobe')).resolve() == pathlib.Path({str(tools / ('ffprobe' + suffix))!r}).resolve()\n"
        "assert cv2.__version__.startswith('5.')\n"
        "assert int(numpy.arange(5).sum()) == 10"
    )
    if graphical_source is not None:
        code += (
            '\nimport importlib.util\n'
            f"s = importlib.util.spec_from_file_location('science_probe', {str(graphical_source)!r})\n"
            "r = importlib.util.module_from_spec(s)\ns.loader.exec_module(r)\n"
            "assert r.gui(p)['opencv_highgui_window']"
        )
    with tempfile.TemporaryDirectory(prefix='science-kernel-') as tmp:
        env = dict(os.environ, IPYTHONDIR=tmp, JUPYTER_CONFIG_DIR=tmp, JUPYTER_RUNTIME_DIR=tmp,
                   MPLCONFIGDIR=tmp, PYTHONNOUSERSITE='1')
        if windows:
            env.update(CONDA_PREFIX=str(prefix), PYTHON_KEYRING_BACKEND='keyring.backends.null.Keyring')
        manager = KernelManager(connection_file=str(Path(tmp) / 'connection.json'))
        manager.kernel_spec.argv = [str(python), '-IB', '-m', 'spyder_kernels.console', '-f', '{connection_file}']
        client = None

        def execute_checked(source):
            message_id = client.execute(source)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                reply = client.get_shell_msg(timeout=max(.1, deadline - time.monotonic()))
                if reply['parent_header'].get('msg_id') == message_id:
                    if reply['content'].get('status') != 'ok':
                        raise RuntimeError('Kernel execution failed.')
                    return
            raise RuntimeError('Kernel execution timed out.')

        try:
            manager.start_kernel(env=env, cwd=tmp, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            client = manager.client()
            client.start_channels()
            client.wait_for_ready(timeout=80)
            execute_checked(code + '\nscience_restart_marker = True')
            manager.restart_kernel(now=True)
            client.wait_for_ready(timeout=80)
            execute_checked("assert 'science_restart_marker' not in globals()\n" + code)
        finally:
            if client is not None:
                client.stop_channels()
            if manager.has_kernel:
                manager.shutdown_kernel(now=True)
    return {'first_start': True, 'python_in_science': True, 'ffmpeg_in_science': True, 'ffprobe_in_science': True,
            'spyder_kernels_console': True, 'restart_and_execute': True, 'combined_gui_tested': graphical_source is not None}
