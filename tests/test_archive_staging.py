"""Private archive staging and native-cache integrity regressions."""
import errno
import hashlib
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from test_install_progress import manager


class ArchiveStagingTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        base = pathlib.Path(area.name)
        self.work = base / 'work'
        self.work.mkdir(mode=0o700)
        self.shared = base / 'pkgs'
        self.shared.mkdir()
        self.filename = 'example-1.0-0.conda'
        self.source = self.shared / self.filename
        self.source.write_bytes(b'approved test archive')
        self.record = {
            'name': 'example', 'fn': self.filename, 'subdir': 'linux-64',
            'url': 'https://conda.anaconda.org/conda-forge/linux-64/' + self.filename,
            'sha256': hashlib.sha256(self.source.read_bytes()).hexdigest(),
        }

    def stage(self):
        return manager.tx.stage_archives({'artifacts': [self.record]}, self.work, self.shared,
                                         manager.safety.plain_path)[0]

    def test_native_cache_uses_verified_private_inode(self):
        with patch.object(manager.tx.shutil, 'copyfile', side_effect=AssertionError('kernel fast copy')):
            staged = self.stage()
        native = self.work / 'cache' / self.filename
        self.assertTrue(staged.samefile(native))
        self.assertFalse(self.source.samefile(staged))
        self.assertFalse(staged.stat().st_mode & 0o222)
        self.assertEqual(self.stage(), staged)
        native.unlink()
        native.write_bytes(b'an unexpected native cache replacement')
        with self.assertRaisesRegex(manager.tx.TransactionError, 'Archive SHA-256 mismatch'):
            self.stage()

    def test_hardlink_unavailable_uses_independently_verified_copy(self):
        with patch.object(manager.tx.os, 'link', side_effect=OSError(errno.EOPNOTSUPP, 'unsupported')):
            staged = self.stage()
        native = self.work / 'cache' / self.filename
        self.assertFalse(native.samefile(staged))
        self.assertEqual(native.read_bytes(), staged.read_bytes())
        self.assertFalse(native.stat().st_mode & 0o222)

    def test_bad_destination_bytes_block_staging(self):
        with patch.object(manager.tx, 'copy_archive_bytes', side_effect=lambda src, dst: dst.write_bytes(b'bad')):
            with self.assertRaisesRegex(manager.tx.TransactionError, 'Archive SHA-256 mismatch'):
                self.stage()
        self.assertEqual(list((self.work / 'cache').iterdir()), [])
        self.assertEqual(list((self.work / 'channel/linux-64').iterdir()), [])
