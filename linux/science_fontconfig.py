"""Diagnose Qt font fallback and repair a verified Linux user cache."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import sys
import signal
import xml.etree.ElementTree as ET

CACHE_NAME=re.compile(r'^[0-9a-fA-F]{32}-[A-Za-z0-9_-]+\.cache-[0-9]+$')


def probe(prefix):
    from qtpy import QtGui, QtCore
    # Load the selected platform plugin's ELF dependencies without constructing
    # QApplication or reading the possibly corrupt font caches.
    plugins=Path(QtCore.QLibraryInfo.location(QtCore.QLibraryInfo.PluginsPath))
    platform=os.environ.get('QT_QPA_PLATFORM') or ('xcb' if os.environ.get('DISPLAY') or not os.environ.get('WAYLAND_DISPLAY') else 'wayland')
    filename='libqoffscreen.so' if platform=='offscreen' else 'libqxcb.so' if platform=='xcb' else 'libqwayland-generic.so' if platform.startswith('wayland') else None
    if filename is None:raise RuntimeError('Unsupported platform for safe fontconfig discovery: '+platform)
    ctypes.CDLL(str(plugins/'platforms'/filename))
    loaded={Path(line.split(maxsplit=5)[-1]).resolve() for line in Path('/proc/self/maps').read_text().splitlines() if len(line.split(maxsplit=5))==6 and 'libfontconfig.so' in line}
    if len(loaded)!=1:raise RuntimeError('Cannot identify the unique fontconfig library loaded by Spyder Qt: '+repr(loaded))
    library=loaded.pop()
    fc=ctypes.CDLL(str(library));fc.FcInitLoadConfig.restype=ctypes.c_void_p
    fc.FcConfigGetCacheDirs.argtypes=[ctypes.c_void_p];fc.FcConfigGetCacheDirs.restype=ctypes.c_void_p
    fc.FcConfigGetFontDirs.argtypes=[ctypes.c_void_p];fc.FcConfigGetFontDirs.restype=ctypes.c_void_p
    fc.FcStrListNext.argtypes=[ctypes.c_void_p];fc.FcStrListNext.restype=ctypes.c_char_p
    fc.FcStrListDone.argtypes=[ctypes.c_void_p];fc.FcConfigDestroy.argtypes=[ctypes.c_void_p]
    config=fc.FcInitLoadConfig()
    if not config:raise RuntimeError('Fontconfig initialization failed.')
    def values(method):
        iterator=method(config);result=[]
        if not iterator:return result
        try:
            while True:
                value=fc.FcStrListNext(iterator)
                if value is None:break
                result.append(os.fsdecode(value))
        finally:fc.FcStrListDone(iterator)
        return result
    try:return {'library':str(library.resolve()),'qt_platform_plugin':str(plugins/'platforms'/filename),'version':fc.FcGetVersion(),'cache_dirs':values(fc.FcConfigGetCacheDirs),'font_dirs':values(fc.FcConfigGetFontDirs)}
    finally:fc.FcConfigDestroy(config)


def supported_crash(value):
    text='\n'.join(str(value.get(key,'')) for key in ['stderr','stdout','native_backtrace','reason'])
    return value.get('segmentation_fault') is True and bool(re.search(r'FcCharSetHasChar|\bFc[A-Z]\w*\s*\(|libfontconfig[^\n]*(?:at|from|\+)|#[0-9]+[^\n]*fontconfig',text,re.I))


def plain_owned_directory(path,home,create=False):
    path=Path(path).absolute();home=Path(home).absolute()
    if path==home or not path.is_relative_to(home):raise RuntimeError('Repair target is outside the user home.')
    for part in [path,*path.parents]:
        if part.is_symlink():raise RuntimeError('Symlinked fontconfig cache/backup directory refused.')
        if part==home:break
    if create:path.mkdir(parents=True,exist_ok=True)
    if not path.is_dir() or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o002 or (path.stat().st_mode&0o020 and path.stat().st_gid!=os.getgid()):raise RuntimeError('Cache/backup directory ownership or permissions are unsafe.')
    return path


def cache_directory(path,home,prefix,create=False):
    path=Path(path);home=Path(home);prefix=Path(prefix)
    if path==prefix/'var/cache/fontconfig':
        owner=prefix/'.science-owner.json'
        if owner.is_symlink() or not owner.is_file():raise RuntimeError('Science cache needs an owned environment.')
        value=json.loads(owner.read_text())
        if value.get('managed_by')!='scientific-python-ubuntu' or value.get('root')!=str(prefix.parent.parent):raise RuntimeError('Science font cache ownership does not match.')
        return plain_owned_directory(path,prefix,create=create)
    return plain_owned_directory(path,home,create=create)


def restore(backup,home,approved=False):
    home=Path(home).absolute();backup=plain_owned_directory(backup,home)
    base=home/'.local/state/scientific-python/fontconfig-backups'
    if backup.parent!=base:raise RuntimeError('Backup is outside the managed font-cache backup directory.')
    manifest=backup/'manifest.json'
    if manifest.is_symlink() or manifest.stat().st_uid!=os.getuid():raise RuntimeError('Foreign backup manifest.')
    state=json.loads(manifest.read_text())
    if state.get('managed_by')!='scientific-python-ubuntu' or state.get('scope')!='fontconfig-cache-repair' or state.get('home')!=str(home):raise RuntimeError('Backup ownership does not match the selected home.')
    caches=[cache_directory(name,home,Path(state['prefix'])) for name in state['cache_dirs']]
    if state.get('atomic_single_cache'):
        if len(caches) != 1 or len(state['manifest']) != 1 or len(state['generated_records']) != 1:
            raise RuntimeError('Invalid single-cache rollback manifest.')
        original = state['manifest'][0]
        installed = state['generated_records'][0]
        target = Path(original['path'])
        saved = Path(original['backup'])
        if (target.parent != caches[0] or not CACHE_NAME.fullmatch(target.name)
                or installed['path'] != str(target) or saved != backup / 'original' / target.name
                or saved.parent.is_symlink() or saved.is_symlink() or target.is_symlink()):
            raise RuntimeError('Unsafe single-cache rollback path.')
        data = saved.read_bytes()
        if digest(data) != original['sha256']:
            raise RuntimeError('Backup SHA-256 differs.')
        current = digest(target.read_bytes())
        if current == original['sha256']:
            return {'status': 'PASS', 'changed': False, 'reason': 'Original cache is already present.'}
        if current != installed['sha256']:
            raise RuntimeError('The cache changed after repair. Automatic restore is unavailable.')
        result = {'status': 'PENDING', 'changed': False, 'targets': [str(target)]}
        if approved:
            replace_leaf(target, data, stat.S_IMODE(saved.stat().st_mode))
            if digest(target.read_bytes()) != original['sha256']:
                raise RuntimeError('Restored cache failed SHA-256 verification.')
            result.update(status='PASS', changed=True)
        return result
    generated={}
    for record in state.get('generated_records',[]):
        path=Path(record['path'])
        if path.parent not in caches or not CACHE_NAME.fullmatch(path.name):raise RuntimeError('Generated cache path escapes its owned directory.')
        if path.exists() or path.is_symlink():
            if path.is_symlink() or not path.is_file() or path.stat().st_uid!=os.getuid() or hashlib.sha256(path.read_bytes()).hexdigest()!=record['sha256']:raise RuntimeError('A rebuilt cache changed after repair; automatic restoration refuses to overwrite another application.')
            generated[path]=record['sha256']
    for record in state['manifest']:
        path=Path(record['path']);saved=Path(record['backup'])
        if path.parent not in caches or not CACHE_NAME.fullmatch(path.name) or saved.parent.parent!=backup or saved.name!=path.name:raise RuntimeError('Backup path escapes its recorded cache.')
        if 'symlink'in record:
            if not saved.is_symlink() or os.readlink(saved)!=record['symlink']:raise RuntimeError('Backup symlink differs from its recorded value.')
        elif saved.is_symlink() or hashlib.sha256(saved.read_bytes()).hexdigest()!=record['sha256']:raise RuntimeError('Backup SHA-256 differs.')
        if (path.exists() or path.is_symlink()) and path not in generated:
            same=(path.is_symlink() and 'symlink'in record and os.readlink(path)==record['symlink']) or (not path.is_symlink() and path.is_file() and 'sha256'in record and hashlib.sha256(path.read_bytes()).hexdigest()==record['sha256'])
            if not same:raise RuntimeError('An original cache path is now used by another cache; no restoration has started.')
    if not approved:return {'status':'PENDING','targets':[r['path'] for r in state['manifest']],'instruction':'Confirm restoration only after closing font-using applications. No system cache is a target.'}
    for path in generated:path.unlink()
    for record in state['manifest']:
        path=Path(record['path'])
        if path.exists() or path.is_symlink():continue
        if 'symlink'in record:path.symlink_to(record['symlink'])
        else:shutil.copy2(record['backup'],path,follow_symlinks=False)
    state['restore_status']='PASS';manifest.write_text(json.dumps(state,indent=2)+'\n')
    return {'status':'PASS','reason':'Original user-cache leaves restored from verified backups. Unrelated files and system caches were preserved.'}


def glyph_probe():
    """Exercise the fallback character in the Spyder debugger's empty pane."""
    import faulthandler
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    faulthandler.enable()
    from qtpy.QtWidgets import QApplication, QLabel
    app = QApplication([])
    for text in ('Start a debugging session with the button',
                 'Start a debugging session with the ⏯ button'):
        label = QLabel(text)
        label.setWordWrap(True)
        if label.minimumSizeHint().width() <= 0:
            raise RuntimeError('Qt did not lay out the label.')
    app.quit()


def check_cache(prefix, candidate, directory):
    """Prove the cache is necessary and sufficient using private caches."""
    cache = directory / 'fontconfig'
    cache.mkdir()
    home = directory / 'home'
    home.mkdir()
    rules = prefix / 'etc/fonts'
    source = ET.parse(rules / 'fonts.conf')
    root = source.getroot()
    for entry in list(root.findall('cachedir')):
        root.remove(entry)
    for entry in root.findall('include'):
        name = (entry.text or '').strip()
        if name and not Path(name).is_absolute() and entry.get('prefix') in (None, 'relative'):
            entry.text = str(rules / name)
            entry.attrib.pop('prefix', None)
    ET.SubElement(root, 'cachedir').text = str(cache)
    conf = directory / 'fonts.conf'
    source.write(conf, encoding='utf-8', xml_declaration=True)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(home / '.config'),
               XDG_CACHE_HOME=str(home / '.cache'), XDG_DATA_HOME=str(home / '.local/share'),
               XDG_RUNTIME_DIR=str(directory), FONTCONFIG_PATH=str(rules), FONTCONFIG_FILE=str(conf),
               PYTHONDONTWRITEBYTECODE='1', QT_API='pyqt5', QT_QPA_PLATFORM='offscreen')
    env.pop('FONTCONFIG_SYSROOT', None)
    command = [str(prefix / 'bin/python'), '-I', '-B', str(Path(__file__).resolve())]
    def run(arguments, **options):
        return subprocess.run(command + arguments, cwd=directory, env=env,
                              capture_output=True, text=True, timeout=60, **options)
    diagnostic = json.loads(run(['--probe', str(prefix)], check=True).stdout)
    library = Path(diagnostic['library'])
    if diagnostic['cache_dirs'] != [str(cache)] or not library.is_relative_to(prefix):
        raise RuntimeError('Fontconfig isolation or selection of the Science library failed.')
    if run(['--glyph-probe']).returncode:
        raise RuntimeError('Qt glyph fallback also failed using fresh caches. No repair is justified.')
    fresh = cache / candidate.name
    if fresh.is_symlink() or not fresh.is_file():
        raise RuntimeError('Science did not generate a native cache with this filename.')
    replacement = fresh.read_bytes()
    shutil.copy2(candidate, fresh)
    trial = run(['--glyph-probe'])
    if trial.returncode == 0:
        return None, diagnostic
    if trial.returncode != -signal.SIGSEGV or 'FcCharSetHasChar' not in trial.stderr:
        raise RuntimeError('Candidate failed without the supported native character-set signature.')
    fresh.write_bytes(replacement)
    if run(['--glyph-probe']).returncode:
        raise RuntimeError('Replacing the selected cache did not restore Qt glyph fallback.')
    return replacement, diagnostic


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace_leaf(target, data, mode):
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.science-font-', delete=False) as stream:
        temporary = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, target)
        fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temporary.unlink(missing_ok=True)


def cache_repair(prefix, candidate, home, expected=None, apply=False):
    prefix = prefix.absolute()
    candidate = candidate.absolute()
    home = home.absolute()
    operator_cache = Path(os.environ.get('XDG_CACHE_HOME', str(home / '.cache'))) / 'fontconfig'
    if candidate.parent not in (operator_cache, home / '.fontconfig'):
        raise RuntimeError('Select a cache in the current user Fontconfig cache directory.')
    plain_owned_directory(candidate.parent, home)
    if not CACHE_NAME.fullmatch(candidate.name) or candidate.is_symlink():
        raise RuntimeError('Select a regular native Fontconfig cache.')
    info = candidate.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise RuntimeError('The selected cache must be a regular file owned by the current user.')
    original = candidate.read_bytes()
    original_sha = digest(original)
    if apply and original_sha != expected:
        raise RuntimeError('Approval must match the current cache SHA-256. Run the preview again.')
    with tempfile.TemporaryDirectory(prefix='science-qt-cache-') as tmp:
        replacement, diagnostic = check_cache(prefix, candidate, Path(tmp))
    if replacement is None:
        return {'status': 'PASS', 'changed': False, 'reason': 'The selected cache passed the glyph probe.'}
    def unchanged():
        current = candidate.lstat()
        if (current.st_dev, current.st_ino, current.st_mtime_ns) != (info.st_dev, info.st_ino, info.st_mtime_ns) or digest(candidate.read_bytes()) != original_sha:
            raise RuntimeError('The selected cache changed during verification.')
    unchanged()
    plan = {'status': 'PENDING', 'changed': False, 'target': str(candidate),
            'original_sha256': original_sha, 'replacement_sha256': digest(replacement),
            'fontconfig_library': diagnostic['library'], 'fontconfig_version': diagnostic['version'],
            'tests': {'fresh_cache': 'PASS', 'candidate': 'SIGSEGV FcCharSetHasChar', 'replacement': 'PASS'}}
    if not apply:
        return plan
    base = home / '.local/state/scientific-python/fontconfig-backups'
    plain_owned_directory(base, home, create=True)
    backup = Path(tempfile.mkdtemp(dir=base, prefix='cache-'))
    (backup / 'original').mkdir(mode=0o700)
    saved = backup / 'original' / candidate.name
    replace_leaf(saved, original, stat.S_IMODE(info.st_mode))
    if digest(saved.read_bytes()) != original_sha:
        raise RuntimeError('Font cache rollback copy failed verification.')
    manifest = {'managed_by': 'scientific-python-ubuntu', 'scope': 'fontconfig-cache-repair',
                'home': str(home), 'prefix': str(prefix), 'cache_dirs': [str(candidate.parent)],
                'manifest': [{'path': str(candidate), 'backup': str(saved), 'sha256': original_sha}],
                'generated_records': [{'path': str(candidate), 'sha256': digest(replacement)}],
                'atomic_single_cache': True}
    replace_leaf(backup / 'manifest.json', (json.dumps(manifest, indent=2) + '\n').encode(), 0o600)
    unchanged()
    replace_leaf(candidate, replacement, stat.S_IMODE(info.st_mode))
    if digest(candidate.read_bytes()) != digest(replacement):
        raise RuntimeError('Replacement verification failed. Rollback copy: ' + str(backup))
    return dict(plan, status='PASS', changed=True, backup=str(backup))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--probe', type=Path)
    action.add_argument('--restore-backup', type=Path)
    action.add_argument('--cache-file', type=Path)
    action.add_argument('--glyph-probe', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--prefix', type=Path)
    parser.add_argument('--expect-sha256')
    parser.add_argument('--home', type=Path, default=Path.home())
    parser.add_argument('--yes', action='store_true', help='Apply the reviewed change.')
    args = parser.parse_args()
    if args.probe:
        result = probe(args.probe)
    elif args.glyph_probe:
        glyph_probe()
        return
    elif args.cache_file:
        if not args.prefix:
            parser.error('--cache-file requires --prefix')
        result = cache_repair(args.prefix, args.cache_file, args.home, args.expect_sha256, args.yes)
    else:
        plan = restore(args.restore_backup, args.home)
        print(json.dumps(plan, indent=2))
        if not args.yes and input('Restore these verified font caches? [y/N]: ').strip().lower() != 'y':
            return
        result = restore(args.restore_backup, args.home, approved=True)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        sys.exit('Fontconfig: ' + str(error))
