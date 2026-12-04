"""Run Validation probes in a process scope owned by the installer."""
import argparse
import contextlib
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time


_spec = importlib.util.spec_from_file_location('science_graphical', Path(__file__).with_name('science_graphical.py'))
graphical = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(graphical)
write_report = graphical.write_report


@contextlib.contextmanager
def waiting(label):
    """Keep the caller's native subprocess handling while a captured solve runs."""
    stopped = threading.Event()
    started = time.monotonic()
    print(f'{label}. No user input is required.', flush=True)

    def report_elapsed():
        while not stopped.wait(2):
            print(f'  {label} | elapsed {time.monotonic() - started:.0f} s', flush=True)

    reporter = threading.Thread(target=report_elapsed, daemon=True)
    reporter.start()
    try:
        yield
    finally:
        stopped.set()
        reporter.join()


def run_probe(command, *, cwd=None, env=None, pulse=lambda: None, timeout=None, interactive=False):
    """Stream native output and stop only processes created for this probe."""
    windows = os.name == 'nt'
    with graphical.windows_job() if windows else contextlib.nullcontext() as job:
        stdin = subprocess.PIPE if windows else (None if interactive else subprocess.DEVNULL)
        child = subprocess.Popen(command, cwd=cwd, env=env, start_new_session=not windows, stdin=stdin)
        try:
            if windows:
                with child.stdin:
                    job[0](child)
                    child.stdin.write(b'1')
            started = time.monotonic()
            while True:
                pulse()
                try:
                    return child.wait(.2)
                except subprocess.TimeoutExpired:
                    if timeout is not None and time.monotonic() - started >= timeout:
                        raise subprocess.TimeoutExpired(command[0], timeout)
        except (KeyboardInterrupt, subprocess.TimeoutExpired):
            if not windows:
                # The activated Python catches SIGINT and can close its own
                # worker sessions and checkpoint its report before reaping.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGINT)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    child.wait(10)
            raise
        finally:
            if windows:
                if child.poll() is None:
                    child.kill()
            else:
                if child.poll() is None:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGTERM)
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        child.wait(1)
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGKILL)
            child.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cancel-file', type=Path, required=True)
    parser.add_argument('--timeout', type=int, required=True)
    parser.add_argument('command', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    script, *arguments = args.command
    gate = ("import sys\n"
            "if sys.stdin.buffer.read(1) != b'1': sys.exit(1)\n"
            "import runpy, site\n"
            "site.main()\n"
            "sys.argv = sys.argv[1:]\n"
            "runpy.run_path(sys.argv[0], run_name='__main__')")

    def cancel():
        if args.cancel_file.is_file():
            raise KeyboardInterrupt

    try:
        return run_probe([sys.executable, '-IBS', '-c', gate, script, *arguments],
                         pulse=cancel, timeout=args.timeout)
    except KeyboardInterrupt:
        return 130
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f'Validation probe failed ({type(error).__name__}).', flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
