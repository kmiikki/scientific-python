"""Shared package coverage and functional probes for the Science runtime checks."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

RELEASE_IMPORTS={'shap':'shap','pywavelets':'pywt','optuna':'optuna','plotly':'plotly',
                 'hypothesis':'hypothesis','polars':'polars','xgboost':'xgboost',
                 'reportlab':'reportlab','pypdf':'pypdf','jinja2':'jinja2'}


def package_name(spec):
    # The platform validator admits named MatchSpecs. Versions/builds/attributes
    # do not change the identity; final MatchSpec semantics remain Micromamba's.
    match=re.match(r'^(?:[^\s]+::)?([A-Za-z0-9_][A-Za-z0-9_.-]*)(?=[\[=<>!~ ]|$)',spec)
    if not match:raise ValueError('Invalid named package request: '+str(spec))
    return match[1].lower()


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


CUDA = """#include <cuda_runtime.h>
#include <cstdio>
__global__ void add(int *v) { v[threadIdx.x] = 3 * threadIdx.x + 1; }
int main() {
    int *d, h[16];
    if (cudaMalloc(&d, sizeof h) != cudaSuccess) return 1;
    add<<<1,16>>>(d);
    if (cudaDeviceSynchronize() != cudaSuccess || cudaMemcpy(h, d, sizeof h, cudaMemcpyDeviceToHost) != cudaSuccess) return 2;
    if (cudaFree(d) != cudaSuccess) return 3;
    for (int i=0; i<16; ++i) if (h[i] != 3*i+1) return 4;
    std::puts("verified 16 GPU values");
}
"""


def cuda_compiler_probe(prefix, capability=None):
    """Compile a synthetic kernel with this prefix and validate its results on the GPU."""
    prefix = Path(prefix).resolve()
    nvcc = prefix / ('Library/bin/nvcc.exe' if os.name == 'nt' else 'bin/nvcc')
    architecture = 'sm_' + ''.join(str(v) for v in capability) if capability else 'native'
    host = prefix / 'bin/x86_64-conda-linux-gnu-c++'
    cuda_129 = os.name != 'nt' and any((prefix / 'conda-meta').glob('cuda-version-12.9-*.json'))
    if cuda_129 and not host.is_file():
        raise RuntimeError('The CUDA 12.9 host compiler is missing from this prefix.')
    with tempfile.TemporaryDirectory(prefix='science-cuda-') as temporary:
        root = Path(temporary)
        source = root / 'acceptance.cu'
        executable = root / ('cuda-check.exe' if os.name == 'nt' else 'cuda-check')
        source.write_text(CUDA, encoding='ascii')
        cmd = [nvcc, '-arch=' + architecture]
        if cuda_129:
            cmd.extend(('-ccbin', host))
        cmd.extend((source, '-o', executable))
        result = subprocess.run(cmd, cwd=root, capture_output=True, text=True, errors='replace', timeout=100)
        if result.returncode:
            reason = next((line for line in (result.stdout + result.stderr).splitlines()
                           if 'error' in line.lower() or 'fatal' in line.lower()), 'compiler failed')
            raise RuntimeError(reason[:240])
        output = subprocess.check_output([executable], cwd=root, text=True, timeout=30)
        if output.strip() != 'verified 16 GPU values':
            raise RuntimeError('Incorrect CUDA result')
    return {'compiled': True, 'kernel_executed': True, 'checked_values': 16, 'architecture': architecture}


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
