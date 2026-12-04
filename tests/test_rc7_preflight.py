"""Protect the Update boundary while migrating only attributable metadata."""
import contextlib
import errno
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_linux_native import BUNDLE, installer, m


if sys.platform.startswith('linux'):
    import fcntl


@unittest.skipUnless(sys.platform.startswith('linux'), 'POSIX installer lock and ownership')
class PreflightTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='science-rc7-preflight-')
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        self.root = self.home / 'selected'
        self.prefix = self.root / 'envs/science'
        self.prefix.mkdir(parents=True)
        self.lock = self.root / m.LOCK_NAME
        identity = self.prefix.stat()
        m.write_json(self.root / m.RECEIPT_NAME, {
            'managed_by': m.safety.PRODUCT, 'root': str(self.root), 'scope': 'science-environment',
            'prefix': str(self.prefix), 'prefix_identity': [identity.st_dev, identity.st_ino],
            'phase': 'installed', 'native_schema': 1, 'micromamba_exe': '/isolated/bin/micromamba',
        })

    def assert_blocked(self, code, message):
        with self.assertRaises(m.safety.PreflightBlocked) as caught:
            with m.locked(self.root):
                self.fail('Reached the protected operation')
        self.assertEqual(caught.exception.code, code)
        self.assertIn(message, str(caught.exception))
        self.assertFalse(caught.exception.issues[0]['modified'])
        return caught.exception

    def legacy_lock(self):
        self.lock.touch()
        self.lock.chmod(0o664)

    def test_missing_and_current_lock(self):
        with m.locked(self.root):
            inode = self.lock.stat().st_ino
            self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o600)
            with m.locked(self.root, reuse=True):
                self.assertEqual(os.fstat(m._HELD_LOCKS[m.lock_key(self.root)]).st_ino, inode)
        with m.locked(self.root):
            self.assertEqual(self.lock.stat().st_ino, inode)

    def test_strict_umask_still_creates_a_reusable_lock(self):
        previous = os.umask(0o777)
        try:
            with m.locked(self.root):
                self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o600)
        finally:
            os.umask(previous)
        with m.locked(self.root):
            self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o600)

    def test_active_legacy_lock_is_never_modified(self):
        self.legacy_lock()
        with self.lock.open('r+b') as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            error = self.assert_blocked('installer_lock_active', 'Another installer operation')
            self.assertIsInstance(error, m.OperationBlocked)
            self.assertEqual(stat.S_IMODE(os.fstat(held.fileno()).st_mode), 0o664)

    def test_refuses_link_fifo_hardlink_and_unknown_content(self):
        target = self.home / 'outside'
        target.touch()
        for create, message in (
            (lambda: self.lock.symlink_to(target), 'not a regular file'),
            (lambda: os.mkfifo(self.lock), 'not a regular file'),
            (lambda: os.link(target, self.lock), 'more than one hard link'),
            (lambda: self.lock.write_text('unknown data'), 'contains data'),
        ):
            with self.subTest(message=message):
                create()
                before = self.lock.lstat()
                self.assert_blocked('unsafe_lock', message)
                after = self.lock.lstat()
                self.assertEqual((after.st_ino, after.st_mode), (before.st_ino, before.st_mode))
                self.lock.unlink()

    def test_refuses_foreign_owner_and_unprotected_directory(self):
        self.legacy_lock()
        real_stat = os.stat
        def foreign(path, *args, **kwargs):
            row = real_stat(path, *args, **kwargs)
            if path == self.lock.name and kwargs.get('dir_fd') is not None:
                fields = list(row)
                fields[4] = os.getuid() + 1
                return os.stat_result(fields)
            return row
        with patch.object(m.os, 'stat', side_effect=foreign):
            self.assert_blocked('unsafe_lock', 'owned by another user')
        self.root.chmod(0o777)
        error = self.assert_blocked('unsafe_lock_directory', 'untrusted replacement')
        self.assertEqual(error.issues[0]['path'], str(self.root))
        self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o664)

    def test_replaced_identity_and_failed_fchmod_are_reported(self):
        self.legacy_lock()
        original = self.root / 'saved-fixture-lock'
        real_flock = fcntl.flock
        def replace_entry(fd, operation):
            real_flock(fd, operation)
            self.lock.rename(original)
            self.legacy_lock()
        with patch.object(fcntl, 'flock', side_effect=replace_entry):
            self.assert_blocked('installer_lock_changed', 'changed identity')
        self.assertEqual(stat.S_IMODE(original.stat().st_mode), 0o664)
        with patch.object(m.os, 'fchmod', side_effect=PermissionError(errno.EPERM, 'fixture denies chmod')):
            self.assert_blocked('installer_lock_migration_failed', 'fixture denies chmod')
        self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o664)

    def test_empty_0664_without_installer_evidence_is_preserved(self):
        (self.root / m.RECEIPT_NAME).unlink()
        self.legacy_lock()
        self.assert_blocked('installer_lock_unverified', 'verified Scientific Python installation')
        self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o664)

    def test_update_preflight_reports_multiple_blockers_with_local_details(self):
        self.legacy_lock()
        self.lock.chmod(0o666)
        receipt = self.root / m.RECEIPT_NAME
        receipt.write_text('{"scope":"foreign"}')
        config_path = self.home / 'config/scientific-python/science-release.json'
        config_path.parent.mkdir(parents=True)
        config_path.write_text('invalid config')
        inventory = {'roots': {str(self.root): ['directory']}, 'details': {str(self.root): {'executables': ['/fixture/mm']}},
                     'prior': [str(self.root)]}
        with (patch.dict(os.environ, {'XDG_CONFIG_HOME': str(config_path.parent.parent)}),
              patch.object(installer, 'ask', side_effect=['3', str(self.root)]),
              self.assertRaises(m.safety.PreflightBlocked) as caught):
            installer.select(self.home, inventory, for_update=True)
        output = self.home / 'blocked-local.json'
        with contextlib.redirect_stderr(io.StringIO()) as terminal:
            installer.report_preflight(caught.exception, 'UPDATE', output=output)
        text = terminal.getvalue()
        self.assertIn('UPDATE BLOCKED\n' + '=' * 60, text)
        self.assertIn('Blocking issues: 3', text)
        for path in (self.lock, receipt, config_path):
            self.assertIn(str(path), text)
        for statement in ('Required action', '0666', '0600', 'File modified: No', 'Package transaction: NOT STARTED'):
            self.assertIn(statement, text)
        self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o600)
        self.assertEqual(len(json.loads(output.read_text())['issues']), 3)
        self.assertEqual(stat.S_IMODE(self.lock.stat().st_mode), 0o666)
        self.assertEqual(receipt.read_text(), '{"scope":"foreign"}')
        self.assertFalse((self.prefix / 'conda-meta').exists())
        sanitized = self.home / 'shareable.json'
        m.diagnostics(self.root, sanitized)
        self.assertNotIn(str(self.home), sanitized.read_text())


class PackageListTests(unittest.TestCase):
    def test_split_preserves_requests_and_concurrent_retries_keep_text(self):
        config = m.science_config
        with tempfile.TemporaryDirectory(prefix='science-package-list-') as name:
            path = Path(name) / 'science-release.json'
            value = config.defaults(BUNDLE)
            value['Channels'].append('custom')
            value['ScientificPackages'] = [
                'numpy>=2,<3' if spec == 'numpy' else spec
                for spec in value['ScientificPackages'] if spec != 'reportlab'
            ] + ['custom::some-lib>=2', "pytorch[build='cpu*']"]
            m.write_json(path, value)
            initial = config.prepare_package_list(BUNDLE, path)
            self.assertCountEqual(initial['ScientificPackages'], value['ScientificPackages'])
            self.assertEqual(initial['Channels'], value['Channels'])
            listing = config.package_list(path)
            self.assertNotIn('some-lib', path.read_text())
            self.assertNotIn('reportlab', listing.read_text())
            original = path.read_bytes()
            listing.write_text('# A comment\n\ncustom::some-lib>=3\noptuna>=4,<5\n')
            selected = config.prepare_package_list(BUNDLE, path)
            self.assertEqual(path.read_bytes(), original)
            self.assertIn('custom::some-lib>=3', selected['ScientificPackages'])
            self.assertNotIn('numpy>=2,<3', selected['ScientificPackages'])
            self.assertIn("pytorch[build='cpu*']", selected['ScientificPackages'])
            config.restore_package_list(BUNDLE, path)
            restored = config.effective(BUNDLE, path)
            self.assertIn('reportlab', restored['ScientificPackages'])
            self.assertEqual(restored['Channels'], value['Channels'])
            self.assertEqual(path.read_bytes(), original)
            listing.write_text('numpy\npython=3.13\n')
            with self.assertRaisesRegex(config.ConfigError, 'packages.txt:2: This request is managed'):
                config.effective(BUNDLE, path)
            self.assertEqual(listing.read_text(), 'numpy\npython=3.13\n')
