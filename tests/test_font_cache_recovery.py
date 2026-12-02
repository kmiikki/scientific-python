"""Regression tests for the narrowly scoped Linux font-cache recovery."""
import hashlib
import importlib.util
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


path = Path(__file__).resolve().parents[1] / 'linux/science_fontconfig.py'
spec = importlib.util.spec_from_file_location('font_cache_recovery', path)
fonts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fonts)


class CacheRecoveryTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        self.home = Path(area.name)
        self.prefix = self.home / 'envs/science'
        self.cache = self.home / '.cache/fontconfig'
        self.cache.mkdir(parents=True)
        self.target = self.cache / ('1' * 32 + '-le64.cache-12')
        self.original = b'original'
        self.target.write_bytes(self.original)
        self.sha = hashlib.sha256(self.original).hexdigest()
        self.env = patch.dict(os.environ, {'XDG_CACHE_HOME': str(self.cache.parent)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.native = patch.object(fonts, 'check_cache', return_value=(
            b'verified replacement', {'library': 'libfontconfig.so.1', 'version': 21804})).start()
        self.addCleanup(patch.stopall)

    def test_preview_approval_restore_and_repeat(self):
        stranger = self.cache / 'other'
        stranger.write_bytes(b'untouched')
        result = fonts.cache_repair(self.prefix, self.target, self.home)
        self.assertFalse(result['changed'])
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertFalse((self.home / '.local').exists())
        with self.assertRaisesRegex(RuntimeError, 'Approval'):
            fonts.cache_repair(self.prefix, self.target, self.home, 'stale', True)
        result = fonts.cache_repair(self.prefix, self.target, self.home, self.sha, True)
        backup = Path(result['backup'])
        self.assertEqual(self.target.read_bytes(), b'verified replacement')
        self.assertFalse(fonts.restore(backup, self.home)['changed'])
        self.assertTrue(fonts.restore(backup, self.home, approved=True)['changed'])
        self.assertFalse(fonts.restore(backup, self.home, approved=True)['changed'])
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(stranger.read_bytes(), b'untouched')

    def test_healthy_cache_has_no_changes(self):
        self.native.return_value = (None, {})
        value = fonts.cache_repair(self.prefix, self.target, self.home, self.sha, True)
        self.assertEqual(value['status'], 'PASS')
        self.assertFalse(value['changed'])
        self.assertFalse((self.home / '.local').exists())

    def test_external_change_blocks_restore(self):
        result = fonts.cache_repair(self.prefix, self.target, self.home, self.sha, True)
        self.target.write_bytes(b'new cache from another process')
        with self.assertRaisesRegex(RuntimeError, 'changed after'):
            fonts.restore(Path(result['backup']), self.home, approved=True)
        self.assertEqual(self.target.read_bytes(), b'new cache from another process')

    def test_refuse_arbitrary_files_and_links(self):
        with self.assertRaises(RuntimeError):
            fonts.cache_repair(self.prefix, self.home / self.target.name, self.home)
        self.target.unlink()
        self.target.symlink_to(self.home / 'sensitive')
        with self.assertRaisesRegex(RuntimeError, 'regular native'):
            fonts.cache_repair(self.prefix, self.target, self.home)


@unittest.skipUnless(os.environ.get('SCIENCE_TEST_FONT_PREFIX'),
                     'Set SCIENCE_TEST_FONT_PREFIX for the native Qt/Fontconfig test.')
class NativeFontRecoveryTests(unittest.TestCase):
    def test_synthetic_woff_crash_repair_and_atomic_rollback(self):
        prefix = Path(os.environ['SCIENCE_TEST_FONT_PREFIX'])
        fontdir = Path('/usr/share/fonts/woff/ebgaramond')
        if not fontdir.is_dir():
            self.skipTest('The system EB Garamond WOFF fixture is unavailable.')
        with tempfile.TemporaryDirectory() as name:
            home = Path(name)
            cache = home / '.cache/fontconfig'
            cache.mkdir(parents=True)
            config = ET.Element('fontconfig')
            ET.SubElement(config, 'dir').text = str(fontdir)
            ET.SubElement(config, 'cachedir').text = str(cache)
            configfile = home / 'fonts.conf'
            env = dict(os.environ, HOME=str(home), FONTCONFIG_FILE=str(configfile),
                       FONTCONFIG_PATH=str(home), XDG_CACHE_HOME=str(cache.parent))
            def rebuild():
                ET.ElementTree(config).write(configfile)
                subprocess.run([prefix / 'bin/fc-cache', '--force'], env=env,
                               check=True, capture_output=True, timeout=30)
            rebuild()
            pattern = hashlib.md5(os.fsencode(str(fontdir)), usedforsecurity=False).hexdigest()
            target, = [leaf for leaf in cache.glob(pattern + '-*.cache-*') if not leaf.is_symlink()]
            raw = subprocess.check_output([prefix / 'bin/fc-cat', target], env=env, text=True)
            properties = set(re.findall(r':([a-z0-9_]+)=', raw)) | {'family', 'index', 'charset'}
            scan = ET.SubElement(config, 'match', target='scan')
            # Reproduce the wrapper-only patterns seen after an in-place OS upgrade.
            for key in sorted(properties - {'file', 'fontwrapper'}):
                ET.SubElement(scan, 'edit', name=key, mode='delete_all')
            rebuild()
            broken = target.read_bytes()
            with patch.dict(os.environ, {'XDG_CACHE_HOME': str(cache.parent)}):
                plan = fonts.cache_repair(prefix, target, home)
                self.assertEqual(plan['tests']['candidate'], 'SIGSEGV FcCharSetHasChar')
                self.assertEqual(target.read_bytes(), broken)
                result = fonts.cache_repair(prefix, target, home, plan['original_sha256'], True)
                self.assertTrue(result['changed'])
                self.assertFalse(fonts.cache_repair(prefix, target, home)['changed'])
                self.assertTrue(fonts.restore(Path(result['backup']), home, approved=True)['changed'])
                self.assertEqual(target.read_bytes(), broken)


if __name__ == '__main__':
    unittest.main()
