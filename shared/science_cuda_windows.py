"""Discover and isolate a Windows host compiler for the selected Science NVCC."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys


VERSION = re.compile(r'[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}')
FLAGS = {'CL', '_CL_', 'LINK', '_LINK_', 'NVCC_PREPEND_FLAGS', 'NVCC_APPEND_FLAGS', 'NVCC_CCBIN'}
INSTALLER = Path('Microsoft Visual Studio/Installer/vswhere.exe')
TOOLS = Path('VC/Tools/MSVC')
VCVARS = Path('VC/Auxiliary/Build/vcvars64.bat')
EDITIONS = {'Community', 'Professional', 'Enterprise', 'BuildTools'}
INCOMPATIBLE = re.compile(r'unsupported Microsoft Visual Studio version|unsupported host compiler', re.I)


class CudaProbeError(RuntimeError):
    """Keep local process diagnostics separate from shareable report fields."""

    def __init__(self, stage, code, message, *, status='FAIL', return_code=None, detail=None):
        super().__init__(f'{message}\n{detail}' if detail else message)
        self.fields = {'status': status, 'stage': stage, 'error_code': code, 'reason': message}
        if return_code is not None:
            self.fields['return_code'] = return_code


def version(value):
    return value if isinstance(value, str) and VERSION.fullmatch(value) else None


def path_key(path):
    return os.path.normcase(os.path.normpath(path))


def absolute(value):
    if not isinstance(value, str) or not value:
        return None
    result = Path(value)
    return result if result.is_absolute() else None


def parse_environment(output):
    values = {}
    for line in output.splitlines():
        key, _, value = line.partition('=')
        if key and value:
            values[key.upper()] = value
    return values


def diagnostic_text(result):
    # This is used only for the local console. Report fields use fixed messages.
    lines = (result.stdout + '\n' + result.stderr).splitlines()
    errors = [line.strip() for line in lines if re.search(r'\berror\b|\bfatal\b|unsupported', line, re.I)]
    return '\n'.join(errors or [line.strip() for line in lines if line.strip()])[:1200]


def captured(command, *, cwd, env, timeout, executable=None, encoding='utf-8'):
    """Close the job before returning so timed-out compiler children release their files."""
    spec = importlib.util.spec_from_file_location('science_graphical', Path(__file__).with_name('science_graphical.py'))
    graphical = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(graphical)
    gate = ("import json, subprocess, sys\n"
            "if sys.stdin.buffer.read(1) != b'1': sys.exit(1)\n"
            "argv, executable = json.loads(sys.argv[1])\n"
            "sys.exit(subprocess.call(argv, executable=executable, stdin=subprocess.DEVNULL))")
    argv = command if isinstance(command, str) else list(map(str, command))
    child = None
    try:
        with graphical.windows_job() as (attach, _):
            child = subprocess.Popen([sys.executable, '-IBS', '-c', gate, json.dumps([argv, executable])],
                                     cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE)
            attach(child)
            stdout, stderr = child.communicate(b'1', timeout=timeout)
            return subprocess.CompletedProcess(command, child.returncode,
                                               stdout.decode(encoding, 'replace'), stderr.decode(encoding, 'replace'))
    finally:
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()
            for pipe in (child.stdin, child.stdout, child.stderr):
                pipe.close()


class WindowsCudaToolchain:
    def __init__(self, prefix, *, progress=None):
        self.prefix = prefix.resolve()
        self.nvcc = self.prefix / 'Library/bin/nvcc.exe'
        self.progress = progress or (lambda stage, status: None)
        self.report = {}
        self._selected = None

    def mark(self, stage, status, **details):
        self.report[stage] = {'status': status, **details}
        self.progress(stage, status)

    def run(self, stage, command, folder, env, timeout, *, executable=None, encoding='utf-8'):
        self.mark(stage, 'RUNNING')
        try:
            return captured(command, cwd=folder, env=env, timeout=timeout,
                            executable=executable, encoding=encoding)
        except subprocess.TimeoutExpired as error:
            raise CudaProbeError(stage, stage + '_timeout', f'{stage} timed out.') from error
        except OSError as error:
            raise CudaProbeError(stage, stage + '_launch_failed', f'{stage} could not start.',
                                 detail=str(error)) from error

    def child_env(self, values, compiler=None):
        result = {key.upper(): value for key, value in values.items() if key.upper() not in FLAGS}
        library = self.prefix / 'Library'
        path = [str(library / 'bin'), str(self.prefix / 'Scripts'), str(self.prefix)]
        if compiler is not None:
            path.append(str(compiler / 'bin/Hostx64/x64'))
        entries = path + result.get('PATH', '').split(os.pathsep)
        unique = {}
        for item in entries:
            if item:
                unique.setdefault(path_key(item), item)
        result['PATH'] = os.pathsep.join(unique.values())
        result['CUDA_PATH'] = str(library)
        return result

    def detect_nvcc(self, folder):
        if not self.nvcc.is_file() or self.nvcc.resolve() != self.nvcc:
            raise CudaProbeError('nvcc', 'nvcc_missing',
                                 'The selected Science prefix lacks its regular Library/bin/nvcc.exe.',
                                 status='BLOCKED')
        result = self.run('nvcc', [self.nvcc, '--version'], folder, self.child_env(os.environ), 20)
        match = re.search(r'\bV(\d+\.\d+\.\d+)\b', result.stdout)
        if result.returncode or not match:
            raise CudaProbeError('nvcc', 'nvcc_version_failed', 'The selected NVCC did not report its version.',
                                 return_code=result.returncode, detail=diagnostic_text(result))
        self.mark('nvcc', 'PASS', version=match[1])

    def install_paths(self, folder):
        for key in ('ProgramFiles(x86)', 'ProgramFiles'):
            base = absolute(os.environ.get(key))
            if base is not None and (base / INSTALLER).is_file():
                installer = base / INSTALLER
                break
        else:
            raise CudaProbeError('visual_studio', 'visual_studio_missing',
                                 'Visual Studio or Visual Studio Build Tools discovery is unavailable.',
                                 status='BLOCKED')
        result = self.run('visual_studio', [installer, '-all', '-products', '*', '-format', 'json', '-utf8'],
                          folder, os.environ.copy(), 25)
        try:
            rows = json.loads(result.stdout.lstrip('\ufeff'))
            if result.returncode or not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
                raise ValueError
        except ValueError as error:
            raise CudaProbeError('visual_studio', 'visual_studio_discovery_failed',
                                 'Visual Studio installation discovery failed.',
                                 return_code=result.returncode, detail=diagnostic_text(result)) from error
        if not rows:
            raise CudaProbeError('visual_studio', 'visual_studio_missing',
                                 'Visual Studio or Visual Studio Build Tools is not installed.', status='BLOCKED')
        installations = []
        for row in rows:
            path = absolute(row.get('installationPath'))
            release = version(row.get('installationVersion'))
            edition = str(row.get('productId', '')).split('.')[-1]
            if path and path.is_dir() and release and row.get('isComplete', True):
                installations.append((path, release, edition if edition in EDITIONS else 'Other'))
        if not installations:
            raise CudaProbeError('visual_studio', 'visual_studio_installation_invalid',
                                 'Detected Visual Studio installations are incomplete or invalid.')
        self.mark('visual_studio', 'PASS')
        return sorted(installations, key=lambda row: tuple(map(int, row[1].split('.'))), reverse=True)

    def candidates(self, folder):
        ambient = {key.upper(): val for key, val in os.environ.items()}
        tools, sdk = developer_tools(ambient)
        if tools and sdk:
            self.mark('visual_studio', 'PASS', source='initialized')
            yield tools, sdk, self.child_env(ambient, tools)
        failure = None
        for root, release, edition in self.install_paths(folder):
            vcvars = root / VCVARS
            tool_dir = root / TOOLS
            binaries = sorted((p for p in tool_dir.iterdir()
                               if version(p.name) and (p / 'bin/Hostx64/x64/cl.exe').is_file()),
                              key=lambda p: tuple(map(int, p.name.split('.'))), reverse=True) if tool_dir.is_dir() else []
            if not binaries:
                continue
            if not vcvars.is_file():
                failure = CudaProbeError('compiler_environment', 'visual_studio_installation_invalid',
                                         'The installed MSVC toolset has no x64 developer setup script.')
                continue
            self.mark('visual_studio', 'PASS', version=release, edition=edition)
            for binary in binaries:
                try:
                    env = self.initialize(vcvars, binary.name, folder, ambient)
                    tools, sdk = developer_tools(env)
                    if tools is None or tools.name != binary.name or tools.resolve() != binary.resolve():
                        raise CudaProbeError('compiler_environment', 'msvc_environment_invalid',
                                             'Visual Studio setup did not initialize the requested x64 MSVC toolset.')
                    if sdk is None:
                        raise sdk_missing()
                except CudaProbeError as error:
                    failure = error
                    continue
                yield tools, sdk, self.child_env(env, tools)
        if failure is not None:
            raise failure

    def initialize(self, vcvars, toolset, folder, ambient):
        # A fresh x64 developer environment avoids mixing SDK or MSVC search paths.
        env = {key: value for key, value in ambient.items()
               if not key.startswith(('VSCMD', '__VSCMD', 'VC', 'VSINSTALL', 'WINDOWSSDK', 'UCRT',
                                       'UNIVERSALCRT', 'NETFXSDK', 'FRAMEWORK'))
               and key not in (FLAGS | {'INCLUDE', 'LIB', 'LIBPATH', 'DEVENVDIR'})}
        env['PATH'] = ambient.get('__VSCMD_PREINIT_PATH', ambient.get('PATH', ''))
        env.update(VSCMD_SKIP_SENDTELEMETRY='1', SCIENCE_VCVARS=str(vcvars))
        cmd = str(Path(ambient['SYSTEMROOT']) / 'System32/cmd.exe')
        # The path is expanded once inside quotes. The sole option comes from a numeric toolset directory.
        command = f'"{cmd}" /d /q /u /v:off /s /c ""%SCIENCE_VCVARS%" -vcvars_ver={toolset} && set"'
        result = self.run('compiler_environment', command, folder, env, 45, executable=cmd, encoding='utf-16-le')
        values = parse_environment(result.stdout)
        if result.returncode:
            description = result.stdout + '\n' + result.stderr
            if re.search(r'(?:not find|unable to determine).+windows sdk|windows sdk.+(?:not found|not installed)',
                         description, re.I):
                raise sdk_missing()
            raise CudaProbeError('compiler_environment', 'compiler_environment_failed',
                                 'Visual Studio failed to initialize its x64 compiler environment.',
                                 return_code=result.returncode, detail=diagnostic_text(result))
        values.pop('SCIENCE_VCVARS', None)
        return values

    def compile(self, command, folder, ptx):
        stage = 'ptx_compile' if ptx else 'native_compile'
        if self._selected is None:
            self.detect_nvcc(folder)
            candidates = self.candidates(folder)
        else:
            candidates = iter((self._selected,))
        rejected = None
        while True:
            try:
                tools, sdk, env = next(candidates)
            except StopIteration:
                break
            except CudaProbeError:
                if rejected is None:
                    raise
                break
            if self._selected is None:
                self.mark('msvc', 'RUNNING', version=tools.name)
            self.mark('windows_sdk', 'PASS', version=sdk)
            self.mark('compiler_environment', 'PASS')
            compiler = tools / 'bin/Hostx64/x64/cl.exe'
            try:
                result = self.run(stage, [command[0], '-ccbin', compiler, *command[1:]], folder, env, 100)
            except CudaProbeError:
                if self._selected is None:
                    self.mark('msvc', 'NOT TESTED', version=tools.name)
                raise
            if result.returncode and INCOMPATIBLE.search(result.stdout + result.stderr):
                rejected = result
                self.mark('msvc', 'BLOCKED', version=tools.name)
                continue
            if result.returncode:
                if self._selected is None:
                    self.mark('msvc', 'NOT TESTED', version=tools.name)
                raise CudaProbeError(stage, 'nvcc_compilation_failed', 'NVCC compilation failed.',
                                     return_code=result.returncode, detail=diagnostic_text(result))
            self._selected = (tools, sdk, env)
            self.mark('msvc', 'PASS', version=tools.name)
            self.mark(stage, 'PASS')
            return env
        if rejected is not None:
            raise CudaProbeError('msvc', 'msvc_incompatible', 'The selected NVCC rejected the installed MSVC versions.',
                                 status='BLOCKED', return_code=rejected.returncode, detail=diagnostic_text(rejected))
        raise CudaProbeError('msvc', 'msvc_missing',
                             'Install the Visual Studio Build Tools x64/x86 C++ toolset compatible with the selected NVCC.',
                             status='BLOCKED')

    def compile_and_run(self, command, executable, folder, ptx):
        stage = 'ptx_execution' if ptx else 'native_execution'
        env = self.compile(command, folder, ptx)
        cache = folder / 'jit-cache'
        cache.mkdir()
        result = self.run(stage, [executable], folder, {**env, 'CUDA_CACHE_PATH': str(cache)}, 30)
        if result.returncode:
            if ptx and re.search(r'\(222\)', result.stderr):
                raise CudaProbeError(stage, 'ptx_unsupported_by_driver',
                                     'The NVIDIA driver rejected the generated PTX (CUDA error 222).',
                                     return_code=result.returncode, detail=diagnostic_text(result))
            raise CudaProbeError(stage, 'cuda_execution_failed', 'The compiled CUDA test failed to run.',
                                 return_code=result.returncode, detail=diagnostic_text(result))
        if result.stdout.strip() != 'verified 16 GPU values':
            raise CudaProbeError(stage, 'cuda_result_incorrect', 'The CUDA kernel returned incorrect values.',
                                 return_code=result.returncode)
        self.mark(stage, 'PASS')


def sdk_missing():
    return CudaProbeError('windows_sdk', 'windows_sdk_missing',
                          'The Windows SDK x64 headers and libraries are missing from the compiler environment.',
                          status='BLOCKED')


def developer_tools(env):
    tools = absolute(env.get('VCTOOLSINSTALLDIR'))
    if (tools is None or not version(tools.name)
            or not all((tools / part).is_file() for part in
                       ('bin/Hostx64/x64/cl.exe', 'bin/Hostx64/x64/link.exe', 'include/vcruntime.h',
                        'lib/x64/libcmt.lib'))):
        return None, None
    sdk = absolute(env.get('WINDOWSSDKDIR'))
    release = version(env.get('WINDOWSSDKVERSION', '').rstrip('/\\'))
    ucrt = absolute(env.get('UNIVERSALCRTSDKDIR')) or sdk
    crt_release = version(env.get('UCRTVERSION', '').rstrip('/\\')) or release
    if not sdk or not release:
        return tools, None
    include = (tools / 'include', sdk / 'Include' / release / 'um', sdk / 'Include' / release / 'shared',
               ucrt / 'Include' / crt_release / 'ucrt')
    library = (tools / 'lib/x64', sdk / 'Lib' / release / 'um/x64', ucrt / 'Lib' / crt_release / 'ucrt/x64')
    if (not all((base / name).is_file() for base, name in zip(include, ('vcruntime.h', 'Windows.h', 'sdkddkver.h', 'corecrt.h')))
            or not all((base / name).is_file() for base, name in zip(library, ('libcmt.lib', 'kernel32.lib', 'ucrt.lib')))):
        return tools, None
    for key, paths in (('INCLUDE', include), ('LIB', library)):
        installed = {path_key(item) for item in env.get(key, '').split(os.pathsep) if item}
        if not all(path_key(str(path)) in installed for path in paths):
            return (None, None) if path_key(str(paths[0])) not in installed else (tools, None)
    return tools, release
