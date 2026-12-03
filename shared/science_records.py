"""Inspect a Conda prefix using only the host Python standard library."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time

IDENTITY = ('name', 'version', 'build', 'subdir', 'sha256')
TOKEN = re.compile(r'[A-Za-z0-9_.+!-]+')
HASH = re.compile(r'[0-9a-f]{64}')
GENERATED = {'pyc_file'}
PATH_TYPES = {'hardlink', 'softlink', 'directory', 'unix_python_entry_point',
              'windows_python_entry_point_script', 'windows_python_entry_point_exe', *GENERATED}


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def read_object(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 128 * 1024 * 1024:
        raise ValueError('expected a bounded regular metadata file')
    with path.open('rb') as stream:
        value = json.load(stream, object_pairs_hook=unique_keys)
    if not isinstance(value, dict):
        raise ValueError('expected a JSON object')
    return value


def relative_name(name):
    if not isinstance(name, str) or not name or any(ord(c) < 32 for c in name):
        raise ValueError('invalid package path')
    if '\\' in name or re.match(r'^[A-Za-z]:', name):
        raise ValueError('non-relative package manifest path')
    parts = name.split('/')
    if any(p in ('', '.', '..') for p in parts) or parts[0] == 'conda-meta':
        raise ValueError('unsafe package path')
    return name


def installed_noarch_paths(files, entries):
    """Match archive-relative paths to Conda's installed inventory in memory."""
    installed = set(files)
    aliases = {}
    for path in files:
        module = re.fullmatch(r'(?:lib/python\d+\.\d+|Lib)/site-packages/(.+)', path)
        script = re.fullmatch(r'(?:bin|Scripts)/(.+)', path)
        if module:
            aliases.setdefault('site-packages/' + module[1], []).append(path)
        if script:
            aliases.setdefault('python-scripts/' + script[1], []).append(path)
    resolved = []
    for entry in entries:
        name = entry['_path']
        candidates = [name] if name in installed else aliases.get(name, [])
        if len(candidates) != 1:
            raise ValueError('Conda archive path has no unique installed path')
        resolved.append({**entry, '_path': candidates[0]})
    return resolved


def metadata(path, subdirs):
    record = read_object(path)
    for key in ('name', 'version', 'build', 'subdir'):
        if not isinstance(record.get(key), str) or not TOKEN.fullmatch(record[key]):
            raise ValueError('invalid ' + key)
    if record.get('subdir') not in subdirs or not HASH.fullmatch(str(record.get('sha256', ''))):
        raise ValueError('invalid platform or archive checksum')
    if path.name != '{name}-{version}-{build}.json'.format(**record):
        raise ValueError('record filename and identity disagree')
    files = record.get('files')
    paths = record.get('paths_data', {})
    if not isinstance(paths, dict) or ('paths_data' in record and not isinstance(paths.get('paths'), list)):
        raise ValueError('invalid paths_data')
    entries = paths.get('paths')
    if files is not None:
        if not isinstance(files, list) or len({relative_name(f) for f in files}) != len(files):
            raise ValueError('invalid files list')
    if entries is None:
        if files is None:
            raise ValueError('missing installed file inventory')
        entries = [{'_path': f, 'path_type': 'legacy'} for f in files]
    else:
        for entry in entries:
            if not isinstance(entry, dict) or entry.get('path_type') not in PATH_TYPES:
                raise ValueError('invalid path type')
            relative_name(entry.get('_path'))
            for field in ('sha256', 'sha256_in_prefix'):
                if field in entry and not HASH.fullmatch(str(entry[field])):
                    raise ValueError('invalid payload checksum')
        names = {e['_path'] for e in entries}
        if files is not None and names != set(files) and record.get('noarch') == 'python':
            entries = installed_noarch_paths(files, entries)
            names = {e['_path'] for e in entries}
        if len(names) != len(entries) or files is not None and names != set(files):
            raise ValueError('installed file manifests disagree')
    return record, entries


def sha(path, counters=None):
    with path.open('rb') as stream:
        observed = hashlib.file_digest(stream, 'sha256').hexdigest()
        if counters is not None:
            counters['hashes_read'] += 1
            counters['bytes_read'] += stream.tell()
        return observed


def inspect_entry(prefix, entry, parents, deep, package, counters=None):
    name = entry['_path']
    path = prefix / name
    kind = entry['path_type']
    if kind in GENERATED or name.endswith(('.pyc', '.pyo')):
        return None
    if path.parent not in parents:
        parents[path.parent] = path.parent.resolve().is_relative_to(prefix)
    if not parents[path.parent]:
        return 'redirected_parent'
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        # spyder-base's post-link deliberately disables its menuinst entry on
        # older/absent menuinst installations. Verify the preserved bytes.
        if sys.platform.startswith('linux') and package == 'spyder-base' and name == 'Menu/spyder-menu.json':
            saved = path.with_suffix('.json.bak')
            if not saved.is_symlink() and saved.is_file() and sha(saved, counters) == entry.get('sha256_in_prefix'):
                return None
        return 'missing'
    if kind == 'legacy':
        return None if stat.S_ISREG(mode) or stat.S_ISLNK(mode) else 'wrong_type'
    if kind == 'softlink':
        if not stat.S_ISLNK(mode):
            return 'wrong_type'
        # Follow a link only within this prefix. A recorded non-empty target
        # digest distinguishes an installed target from an optional dangling link.
        if deep and entry.get('sha256_in_prefix') not in (None, hashlib.sha256(b'').hexdigest()):
            target = path.resolve()
            if target.is_relative_to(prefix) and not target.exists():
                return 'missing_link_target'
        return None
    if kind == 'directory':
        return None if stat.S_ISDIR(mode) else 'wrong_type'
    if not stat.S_ISREG(mode):
        return 'wrong_type'
    # Conda archive hashes precede prefix rewriting. Only an installed digest
    # can prove installed content; pyc and entry points can be regenerated.
    digest = entry.get('sha256_in_prefix')
    if deep and digest and kind == 'hardlink' and sha(path, counters) != digest:
        return 'modified'
    return None


def scan(prefix, deep=False, *, subdirs=('linux-64', 'noarch'), progress=None):
    prefix = Path(prefix).absolute()
    report = {'status': 'PASS', 'deep': deep, 'packages': [], 'findings': [], 'counts': {}}
    counts = Counter()
    parents = {}
    names = Counter()
    counters = dict(packages_processed=0, package_count=0, hashes_read=0, unverified_entries=0,
                    differences=0, bytes_read=0)
    if deep:
        report['payload_audit'] = counters
        report['timings'] = {'metadata_seconds': 0., 'payload_seconds': 0.}

    def finding(reason, **details):
        counts[reason] += 1
        counters['differences'] += 1
        if len(report['findings']) < 200:
            report['findings'].append({'reason': reason, **details})

    try:
        if prefix.resolve() != prefix:
            raise ValueError('redirected prefix')
        folder = prefix / 'conda-meta'
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError('missing or redirected conda-meta')
        history = folder / 'history'
        if history.is_symlink() or not history.is_file():
            finding('invalid_history')
        paths = sorted(folder.glob('*.json'))
        counters['package_count'] = len(paths)
        for path in paths:
            if progress:
                progress('Package metadata', None, counters)
            started = time.monotonic()
            try:
                record, entries = metadata(path, subdirs)
            except (OSError, ValueError, RecursionError):
                finding('invalid_record', record=path.name)
                counters['packages_processed'] += 1
                continue
            finally:
                if deep:
                    report['timings']['metadata_seconds'] += time.monotonic() - started
            names[record['name']] += 1
            report['packages'].append({k: record[k] for k in IDENTITY})
            started = time.monotonic()
            try:
                for index, entry in enumerate(entries):
                    if progress and index % 128 == 0:
                        progress('Payload integrity', record['name'], counters)
                    checked = counters['hashes_read']
                    try:
                        reason = inspect_entry(prefix, entry, parents, deep, record['name'], counters)
                    except (OSError, RuntimeError):
                        reason = 'unreadable'
                    if reason:
                        finding(reason, record=path.name, path=entry['_path'])
                    elif deep and counters['hashes_read'] == checked:
                        counters['unverified_entries'] += 1
            finally:
                if deep:
                    report['timings']['payload_seconds'] += time.monotonic() - started
            counters['packages_processed'] += 1
    except KeyboardInterrupt:
        if progress is None:
            raise
        report['interrupted'] = True
    except (OSError, ValueError, RuntimeError):
        finding('invalid_prefix')
    if not report['packages'] and not counts:
        finding('empty_inventory')
    for name, count in sorted(names.items()):
        if count > 1:
            finding('duplicate', name=name, count=count)
    report['counts'] = dict(counts)
    report['record_count'] = len(report['packages'])
    report['status'] = 'INTERRUPTED' if report.get('interrupted') else 'FAIL' if counts else 'PASS'
    return report


def require_clean(prefix, deep=False):
    result = scan(prefix, deep)
    if result['status'] != 'PASS':
        raise ValueError('Package integrity check failed: ' + json.dumps(result['counts']) +
                         '. Review Diagnostics and Repair before updating.')
    return result
