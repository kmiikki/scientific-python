#!/usr/bin/python3 -I
"""Run the installed Micromamba for Spyder's local Science kernel."""
import json
import os
from pathlib import Path
import sys


def kernel_environment(environment, root, arguments):
    prefix = str(root / 'envs/science')
    if arguments[:3] != ['run', '--prefix', prefix]:
        return environment

    environment = environment.copy()
    environment['MAMBA_ROOT_PREFIX'] = str(root)
    # A desktop-started Spyder merges its login shell's environment into the
    # kernel's. Micromamba warns on any of these keys during fresh activation,
    # even with identical values. Spyder displays that stderr as a kernel error.
    for name in ('PYTHONHOME', 'PYTHONPATH', 'PYTHONUSERBASE',
                 'PYTHONNOUSERSITE', 'JUPYTER_PREFER_ENV_PATH'):
        environment.pop(name, None)
    if (environment.get('CONDA_PREFIX') == prefix
            and environment.get('CONDA_SHLVL', '0').strip().isdecimal()
            and int(environment['CONDA_SHLVL']) > 0):
        # Same-prefix reactivation does not reapply env_vars.d in Micromamba.
        environment.update(PYTHONNOUSERSITE='1', JUPYTER_PREFER_ENV_PATH='1')
    return environment


def main():
    root = Path(__file__).resolve().parents[2]
    prefix = root / 'envs/science'
    try:
        receipt = json.loads((root / '.science-env-owner.json').read_bytes())
        if (receipt.get('managed_by'), receipt.get('scope'), receipt.get('root'), receipt.get('prefix')) != (
                'scientific-python-ubuntu', 'science-environment', str(root), str(prefix)):
            raise ValueError('The Science ownership receipt does not match the installation.')
        executable = Path(receipt['micromamba_exe'])
        if not executable.is_absolute() or '..' in executable.parts or executable == Path(__file__).resolve():
            raise ValueError('Invalid Micromamba executable in the Science ownership receipt.')
        arguments = sys.argv[1:]
        os.execve(executable, [str(executable), *arguments], kernel_environment(os.environ, root, arguments))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        print(f'Science Spyder Micromamba: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
