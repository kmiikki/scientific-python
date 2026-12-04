"""Show the per-user list and open it in the system editor."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import science_integrity

BUNDLE = Path(__file__).resolve().parent
science_integrity.verify(BUNDLE)
import science_config as config


def main():
    listing = config.package_list()
    print(f'Package list: {listing}')
    print('Add or remove one Conda request per line, then choose Install/update.')
    print('Removing a request preserves any installed package. Use menu O for PyTorch.')
    if not sys.stdin.isatty():
        return
    while True:
        print('\n1  Show package list\n2  Edit package list\n3  Restore default package list\nQ  Back')
        choice = input('Package list selection: ').strip().lower()
        if choice in ('q', ''):
            return
        if choice not in ('1', '2', '3'):
            continue
        try:
            if not listing.exists() and not config.active_path().exists():
                # Do not let C invent preferences over a recoverable old root.
                import importlib.util
                spec = importlib.util.spec_from_file_location('science_package_menu', BUNDLE / 'science-install.py')
                installer = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(installer)
                if installer.detect()['prior']:
                    print('Use Install/update on your existing root first to recover its saved package choices.')
                    continue
            if choice == '3':
                if input('Restore ordinary defaults in this package list? [y/N]: ').strip().lower() in ('y', 'yes'):
                    config.restore_package_list(BUNDLE)
                    print(f'Default ordinary package requests restored in {listing}.')
                continue
            config._plain_path(listing)
            if not listing.exists():
                config.prepare_package_list(BUNDLE)
            if not listing.is_file():
                raise config.ConfigError(f'Package list must be a regular file: {listing}')
            if choice == '1':
                print(listing.read_text(encoding='utf-8-sig'))
                continue
            editor = shlex.split(os.environ.get('VISUAL') or os.environ.get('EDITOR') or '')
            if editor and shutil.which(editor[0]):
                subprocess.run([*editor, listing], check=False)
            elif (os.environ.get('WAYLAND_DISPLAY') or os.environ.get('DISPLAY')) and shutil.which('xdg-open'):
                subprocess.run(['xdg-open', listing], check=False)
            elif terminal_editor := (shutil.which('nano') or shutil.which('vi')):
                subprocess.run([terminal_editor, listing], check=False)
            else:
                print(f'Open {listing} with a text editor.')
        except (OSError, ValueError) as error:
            print(f'Package list unavailable: {error}', file=sys.stderr)


if __name__ == '__main__':
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        pass
