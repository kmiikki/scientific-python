"""Reconcile a committed Ubuntu transaction against its sealed approval."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=True) + '\n').encode()


def selected_path(m, root, name):
    rel = Path(name)
    if rel.is_absolute() or '..' in rel.parts or '.' == name:
        raise ValueError('Unsafe recovery path')
    allowed = {'.science-attempt.json', '.science-env-owner.json', 'science-packages.json'}
    if name not in allowed and not rel.is_relative_to(Path('envs/science')):
        raise ValueError('Recovery target outside the selected environment')
    path = root / rel
    m.safety.plain_path(path, missing=True)
    return path


def validated_lock(m, root):
    plan = m.safety.json_regular(root / '.science-update-plan.json')
    lock_path = Path(plan['lock_file'])
    base = root / '.science-transactions'
    owner = m.safety.json_regular(base / '.owner.json')
    if owner != {'managed_by': m.safety.PRODUCT, 'root': str(root), 'scope': 'locked-transactions'}:
        raise ValueError('Transaction ownership mismatch')
    if lock_path.parent.parent != base or lock_path.name != 'approved-lock.json':
        raise ValueError('Approval belongs to another transaction directory')
    raw = m.safety.read_regular(lock_path)[0]
    lock = json.loads(raw, object_pairs_hook=m.record_check.unique_keys)
    if (digest(raw) != plan.get('lock_sha256') or m.tx.digest(lock) != lock_path.parent.name
            or lock['prefix'] != str(root / 'envs/science') or plan.get('status') != 'approved_locked'):
        raise ValueError('Approved lock or selected prefix differs from its receipt')
    m.tx.assert_transaction(lock['approved_plan'], plan['plan'], 'Recorded approval')
    event = m.safety.json_regular(lock_path.parent / 'committed-plan.json')
    m.tx.assert_prefix(event, root / 'envs/science', 'Committed event')
    m.tx.assert_transaction(lock['approved_plan'], event, 'Committed event')
    return lock, plan['lock_sha256']


def recover_intent(m, history, lock):
    # The offline command may list the entire environment. Read the last
    # installer annotation preceding that final native history block.
    if 'requested_names' in lock:
        return sorted(set(lock['requested_names']))
    sections = re.split(r'^==> .*? <==\s*$', history.decode(), flags=re.M)
    if len(sections) < 2:
        raise ValueError('Package history lacks the final native transaction')
    previous = '\n'.join(sections[:-1])
    annotations = re.findall(r'^# scientific-python requested specs: (.+)$', previous, re.M)
    if not annotations:
        raise ValueError('Prior requested-package intent is unavailable')
    names = ast.literal_eval(annotations[-1])
    if not isinstance(names, list) or not all(isinstance(n, str) and m.spec_name(n) == n for n in names):
        raise ValueError('Invalid previous requested-package annotation')
    return sorted(set(names))


def archive_paths(m, root, record):
    """Prove stale ownership from an independent archive matching the sealed SHA."""
    item = m.tx.artifact(record)
    candidates = m.tx.cache_candidates(root / 'pkgs', item)
    base = root / '.science-transactions'
    for folder in sorted(base.iterdir()):
        if re.fullmatch('[a-f0-9]{64}', folder.name):
            candidates.append(folder / 'channel' / item['subdir'] / item['fn'])
    for path in candidates:
        if path.is_file() and not path.is_symlink():
            m.safety.plain_path(path)
            if m.record_check.sha(path) == item['sha256']:
                break
    else:
        raise ValueError('Verified original archive unavailable for ' + item['name'])
    if path.name.endswith('.conda'):
        with zipfile.ZipFile(path) as archive:
            part = 'info-' + path.name[:-6] + '.tar.zst'
            if archive.getinfo(part).file_size > 64 * 1024 * 1024:
                raise ValueError('Archive information exceeds the recovery bound')
            # GNU tar and zstd on Ubuntu 24.04 also support this container.
            output = subprocess.run(['/usr/bin/tar', '--zstd', '-xOf', '-', 'info/paths.json'],
                                    input=archive.read(part), capture_output=True, timeout=60, check=True,
                                    env={'PATH': os.defpath, 'LC_ALL': 'C'}).stdout
    else:
        with tarfile.open(path, 'r:bz2') as archive:
            metadata = archive.getmember('info/paths.json')
            if not metadata.isfile() or metadata.size > 64 * 1024 * 1024:
                raise ValueError('Invalid archive file inventory')
            output = archive.extractfile(metadata).read()
    return {entry['_path']: entry for entry in json.loads(output)['paths']}


def proposal(m, root):
    m.guard_root(root, existing=True, writable=False)
    m.guard_science(root)
    prefix = root / 'envs/science'
    if not prefix.is_dir():
        raise ValueError('No Science prefix to repair')
    state = m.transaction_state(root)
    if not state['repair_required']:
        m.record_check.require_clean(prefix, deep=True)
        return {}, None
    lock, lock_sha = validated_lock(m, root)
    after = m.tx.indexed(lock['after'])
    unlinked = m.tx.signature(lock['approved_plan'])['UNLINK']
    linked = {r['name']: r for r in lock['approved_plan']['actions'].get('LINK', [])}
    actual = {}
    keep_paths = set()
    stale = {}
    changes = {}

    def add(path, new):
        key = str(path.relative_to(root))
        target = selected_path(m, root, key)
        if os.path.lexists(target):
            old, _, mode = m.safety.read_regular(target)
        else:
            old, mode = None, 0o600
        if new != old:
            changes[key] = (old, new, mode)

    for path in sorted((prefix / 'conda-meta').glob('*.json')):
        record, entries = m.record_check.metadata(path, ('linux-64', 'noarch'))
        name = record['name']
        identity = m.tx.identity(record)
        if identity == after.get(name):
            if name in actual:
                raise ValueError('Ambiguous final record for ' + name)
            actual[name] = record
            keep_paths.update(e['_path'] for e in entries)
            if name in linked:
                updated = m.approved_metadata(record, linked[name])
                if updated != record:
                    add(path, json_bytes(updated))
        elif identity == unlinked.get(name):
            stale[path] = (record, entries)
        else:
            raise ValueError('Unapproved installed identity: ' + name)
    m.tx.assert_installed(lock['after'], actual.values())
    result = m.record_check.scan(prefix, deep=True, omit={p.name for p in stale})
    if result['status'] != 'PASS':
        raise ValueError('Final package payload needs independent recovery: ' + json.dumps(result['findings'][:5]))
    for path, (record, entries) in stale.items():
        archived = archive_paths(m, root, record)
        add(path, None)
        for entry in entries:
            name = entry['_path']
            if name in keep_paths or not os.path.lexists(prefix / name):
                continue
            target = selected_path(m, root, str((prefix / name).relative_to(root)))
            if entry['path_type'] != 'hardlink' or not entry.get('sha256_in_prefix'):
                raise ValueError('Cannot prove obsolete payload ownership: ' + name)
            source = archived.get(name, {})
            if (source.get('path_type') != 'hardlink' or source.get('prefix_placeholder')
                    or source.get('sha256') != entry['sha256_in_prefix']):
                raise ValueError('Original archive does not prove obsolete payload ownership: ' + name)
            if m.record_check.sha(target) != entry['sha256_in_prefix']:
                raise ValueError('Obsolete payload has local changes: ' + name)
            add(target, None)

    history = prefix / 'conda-meta/history'
    content = m.safety.read_regular(history)[0]
    intent = recover_intent(m, content, lock)
    annotation = ('# scientific-python requested specs: ' + repr(intent)).encode()
    if not content.rstrip().endswith(annotation):
        add(history, content.rstrip(b'\n') + b'\n' + annotation + b'\n')
    m.check_plan({'success': True}, actual, m.release(), set(intent))
    add(root / 'science-packages.json', json_bytes([m.public_record(actual[n]) for n in sorted(actual)]))
    owner = m.safety.json_regular(root / '.science-env-owner.json')
    add(root / '.science-env-owner.json', json_bytes(dict(owner, phase='installed')))
    add(root / '.science-attempt.json', json_bytes({
        'status': 'recovered', 'transaction_state': 'completed', 'observed_packages': 'after',
        'package_changes_started': True, 'environment_changed': 'yes', 'postcheck': 'passed',
        'repair_required': False, 'lock_sha256': lock_sha}))
    if (root / '.science-repair-backup').exists():
        verify_existing_backup(m, root, changes, lock_sha)
    return changes, lock_sha


def descriptors(changes):
    return {name: {'before': digest(old) if old is not None else None,
                   'after': digest(new) if new is not None else None, 'mode': mode}
            for name, (old, new, mode) in changes.items()}


def started(lock_sha):
    return {'status': 'repair_started', 'transaction_state': 'uncertain', 'observed_packages': 'unknown',
            'package_changes_started': True, 'environment_changed': 'possible', 'postcheck': 'pending',
            'repair_required': True, 'lock_sha256': lock_sha}


def verify_existing_backup(m, root, changes, lock_sha):
    pending, previous_lock = restore_plan(m, root)
    manifest = m.safety.json_regular(root / '.science-repair-backup/manifest.json')
    saved = {k: {field: row[field] for field in ('before', 'after', 'mode')}
             for k, row in manifest['files'].items()}
    if pending or previous_lock != lock_sha or saved != descriptors(changes):
        raise ValueError('Existing recovery backup differs. Review restore-repair before continuing.')


def apply_changes(m, root, changes, lock_sha):
    backup = root / '.science-repair-backup'
    m.safety.plain_path(backup, missing=True)
    entries = descriptors(changes)
    if backup.exists():
        verify_existing_backup(m, root, changes, lock_sha)
    else:
        with tempfile.TemporaryDirectory(dir=root, prefix='.science-repair-staging-') as tmp:
            stage = Path(tmp) / 'backup'
            stage.mkdir(mode=0o700)
            for i, (name, entry) in enumerate(entries.items()):
                old = changes[name][0]
                entry['slot'] = str(i)
                if old is not None:
                    m.atomic_bytes(stage / str(i), old, 0o600)
                    if m.record_check.sha(stage / str(i)) != entry['before']:
                        raise ValueError('Backup verification failed')
            m.write_json(stage / 'manifest.json', {'root': str(root), 'lock_sha256': lock_sha, 'files': entries})
            stage.rename(backup)
    journal = '.science-attempt.json'
    m.write_json(root / journal, started(lock_sha))
    for name, (old, new, mode) in changes.items():
        if name == journal:
            continue
        target = selected_path(m, root, name)
        if (m.safety.read_regular(target)[0] if target.exists() else None) != old:
            raise ValueError('A repair target changed during execution: ' + name)
        if new is None:
            target.unlink()
        else:
            m.atomic_bytes(target, new, mode)
    m.record_check.require_clean(root / 'envs/science', deep=True)
    m.atomic_bytes(root / journal, changes[journal][1], changes[journal][2])


def restore_plan(m, root):
    m.guard_root(root, existing=True, writable=False)
    m.guard_science(root)
    backup = root / '.science-repair-backup'
    manifest = m.safety.json_regular(backup / 'manifest.json')
    lock_sha = manifest.get('lock_sha256')
    if manifest.get('root') != str(root) or not re.fullmatch('[a-f0-9]{64}', str(lock_sha)):
        raise ValueError('Recovery backup is not bound to this root')
    plan = m.safety.json_regular(root / '.science-update-plan.json')
    if plan.get('lock_sha256') != lock_sha:
        raise ValueError('Another approved plan superseded this backup')
    changes = {}
    for name, entry in manifest['files'].items():
        target = selected_path(m, root, name)
        slot = entry['slot']
        if not isinstance(slot, str) or not slot.isdecimal():
            raise ValueError('Invalid backup slot')
        old = m.safety.read_regular(backup / slot)[0] if entry['before'] is not None else None
        now = m.safety.read_regular(target)[0] if target.exists() else None
        allowed = [entry['before'], entry['after']]
        if name == '.science-attempt.json':
            allowed.append(digest(json_bytes(started(lock_sha))))
        if (digest(now) if now is not None else None) not in allowed or (digest(old) if old is not None else None) != entry['before']:
            raise ValueError('Backup or current repair target has changed: ' + name)
        if now != old:
            changes[name] = (now, old, entry['mode'])
    return changes, lock_sha


def interactive(m, root, restore=False, apply=False, reader=input):
    make = restore_plan if restore else proposal
    changes, lock_sha = make(m, root)
    if not changes:
        print('No recovery changes required.')
        return 0
    verb = 'Restore' if restore else 'Repair'
    reviewed = descriptors(changes)
    print(json.dumps({'operation': verb, 'root': str(root), 'lock_sha256': lock_sha,
                      'backup': str(root / '.science-repair-backup'), 'files': reviewed}, indent=2))
    if not apply or reader(verb + ' these exact targets? [y/N]: ').strip().lower() not in ('y', 'yes'):
        print('Preview complete. No changes applied.')
        return 0
    m.guard_root(root, existing=True)
    with m.locked(root):
        if m.using_science(root / 'envs/science'):
            m.raise_busy(root / 'envs/science', 'repaired')
        changes, current_lock = make(m, root)
        if descriptors(changes) != reviewed or current_lock != lock_sha:
            raise ValueError('Repair evidence changed after review')
        if restore:
            # A crash during restoration must block a subsequent Update.
            m.write_json(root / '.science-attempt.json', started(lock_sha))
            changes, _ = restore_plan(m, root)
            # Restore the historical uncertainty marker last.
            for name in sorted(changes, key=lambda n: n == '.science-attempt.json'):
                target = selected_path(m, root, name)
                _, value, mode = changes[name]
                if value is None:
                    target.unlink()
                else:
                    m.atomic_bytes(target, value, mode)
            if restore_plan(m, root)[0]:
                raise ValueError('Restoration postcheck failed')
        else:
            apply_changes(m, root, changes, lock_sha)
    print(verb + ' completed. Verified backup: ' + str(root / '.science-repair-backup'))
    return 0
