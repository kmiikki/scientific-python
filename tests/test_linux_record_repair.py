import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BUNDLE = Path(__file__).resolve().parents[1] / 'linux'


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, BUNDLE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ui = load('recovery_entry', 'science-install.py')
m = ui.m
repair = m.helper('repair')
records = m.record_check


def record(version, files):
    return {'name': 'demo', 'version': version, 'build': 'h0', 'subdir': 'linux-64',
            'sha256': hashlib.sha256(version.encode()).hexdigest(), 'files': list(files),
            'paths_data': {'paths': [{'_path': f, 'path_type': 'hardlink',
                'sha256_in_prefix': hashlib.sha256(data).hexdigest()} for f, data in files.items()]}}


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'root'
        self.prefix = self.root / 'envs/science'
        self.meta = self.prefix / 'conda-meta'
        self.meta.mkdir(parents=True)
        self.sibling = self.root / 'envs/other/sentinel'
        self.sibling.parent.mkdir()
        self.sibling.write_bytes(b'preserve')
        self.original = record('1', {'lib/current': b'old', 'lib/stale': b'stale'})
        self.final = record('2', {'lib/current': b'new'})
        archive = self.root / 'pkgs/demo-1-h0.tar.bz2'
        archive.parent.mkdir()
        entries = [dict(_path=e['_path'], path_type='hardlink', sha256=e['sha256_in_prefix'])
                   for e in self.original['paths_data']['paths']]
        data = json.dumps({'paths': entries}).encode()
        with tarfile.open(archive, 'w:bz2') as tar:
            info = tarfile.TarInfo('info/paths.json')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        self.original.update(sha256=records.sha(archive), fn=archive.name,
                             url='https://example.invalid/linux-64/' + archive.name)
        for r in (self.original, self.final):
            m.write_json(self.meta / ('demo-' + r['version'] + '-h0.json'), r)
        (self.prefix / 'lib').mkdir()
        (self.prefix / 'lib/current').write_bytes(b'new')
        (self.prefix / 'lib/stale').write_bytes(b'stale')
        (self.meta / 'history').write_text("==> a <==\n# scientific-python requested specs: ['demo']\n==> b <==\n")
        self.final.update(url='https://example.invalid/linux-64/demo-2-h0.conda', fn='demo-2-h0.conda')
        native = {'success': True, 'actions': {'LINK': [self.final], 'UNLINK': [self.original], 'PREFIX': str(self.prefix)}}
        lock = m.tx.freeze({'demo': self.original}, native, self.prefix)
        base = self.root / '.science-transactions'
        folder = base / m.tx.digest(lock)
        m.write_json(base / '.owner.json', {'managed_by': m.safety.PRODUCT, 'root': str(self.root), 'scope': 'locked-transactions'})
        lock_file = folder / 'approved-lock.json'
        m.write_json(lock_file, lock)
        m.write_json(folder / 'committed-plan.json', native)
        m.write_json(self.root / '.science-update-plan.json', {'lock_file': str(lock_file),
            'lock_sha256': records.sha(lock_file), 'status': 'approved_locked', 'plan': native})
        uid = self.prefix.stat()
        m.write_json(self.root / '.science-env-owner.json', {'managed_by': m.safety.PRODUCT, 'scope': 'science-environment',
            'root': str(self.root), 'prefix': str(self.prefix), 'prefix_identity': [uid.st_dev, uid.st_ino],
            'micromamba_exe': '/mock/micromamba', 'phase': 'transaction'})
        m.write_json(self.prefix / '.science-owner.json', {'managed_by': m.safety.PRODUCT, 'root': str(self.root)})
        m.write_json(self.root / '.science-attempt.json', {'status': 'locked_transaction_failed', 'package_changes_started': True})
        self.addCleanup(patch.stopall)
        patch.object(m, 'check_plan', return_value={}).start()  # Synthetic one-package release.
        patch.object(m, 'using_science', return_value=False).start()

    def action(self, apply=False, answer='n', restore=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return repair.interactive(m, self.root, apply=apply, reader=lambda _: answer, restore=restore)

    def test_preview_cancel_apply_repeat_and_restore(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.action()
        self.action(True, 'n')
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        self.action(True, 'y')
        self.assertEqual(records.scan(self.prefix, True)['status'], 'PASS')
        self.assertEqual(m.transaction_state(self.root)['transaction_state'], 'completed')
        self.assertFalse((self.prefix / 'lib/stale').exists())
        self.action(True, 'y')
        self.action(True, 'y', restore=True)
        for p, data in before.items():
            self.assertEqual(p.read_bytes(), data, p)
        self.action(True, 'y')
        self.assertEqual(self.sibling.read_bytes(), b'preserve')

    def test_modified_stale_file_or_final_payload_blocks_without_mutation(self):
        for path, data in [('stale', b'stale'), ('current', b'new')]:
            target = self.prefix / 'lib' / path
            target.write_bytes(b'user content')
            with self.assertRaises(ValueError):
                self.action(True, 'y')
            self.assertEqual(target.read_bytes(), b'user content')
            self.assertFalse((self.root / '.science-repair-backup').exists())
            target.write_bytes(data)

    def test_interrupted_repair_can_be_restored(self):
        original = m.atomic_bytes
        def fail(path, content, mode=None):
            if path == self.root / 'science-packages.json':
                raise OSError('simulated interruption')
            return original(path, content, mode)
        with patch.object(m, 'atomic_bytes', side_effect=fail), self.assertRaises(OSError):
            self.action(True, 'y')
        self.assertTrue(m.transaction_state(self.root)['repair_required'])
        self.action(True, 'y', restore=True)
        self.assertEqual((self.prefix / 'lib/stale').read_bytes(), b'stale')

    def test_diagnostics_survives_invalid_records_without_target_python(self):
        (self.meta / 'invalid.json').write_text('{"url":"secret",')
        m.write_json(self.root / 'science-runtime.json', {'password': 'secret'})
        (self.root / '.science-update-plan.json').write_text('[')
        report = ui.diagnostics(self.root, None, self.root.parent / 'report.json', self.root.parent)
        self.assertEqual(report['integrity']['counts'], {'invalid_record': 1, 'duplicate': 1})
        self.assertEqual(report['micromamba_version'], 'unavailable')
        self.assertNotIn('secret', json.dumps(report))

    def test_failure_retains_original_error_report_and_streams_if_summary_fails(self):
        import sys
        home = self.root.parent
        with contextlib.ExitStack() as stack:
            out = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            err = stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
            for target in (
                patch.object(sys, 'argv', ['science-install.py', 'validate']),
                patch.object(Path, 'home', return_value=home),
                patch.object(m, 'platform_guard'),
                patch.object(ui, 'detect', return_value={'prior': []}),
                patch.object(ui, 'select', return_value=('Existing', self.root, home / 'missing')),
                patch.object(m.science_config, 'initialize'),
                patch.object(ui, 'check_micromamba', side_effect=ValueError('original failure')),
                patch.object(ui, 'summary', side_effect=OSError('secondary failure')),
            ):
                stack.enter_context(target)
            self.assertEqual(ui.main(), 1)
            self.assertIs(sys.stdout, out)
            self.assertIs(sys.stderr, err)
            self.assertIn('original failure', err.getvalue())
            self.assertIn('secondary failure', err.getvalue())
            sys.stderr.flush()
            sys.stdout.flush()
        saved, = (home / '.local/state/scientific-python/logs').glob('*.diagnostics.json')
        self.assertEqual(json.loads(saved.read_text())['integrity']['counts']['duplicate'], 1)

    def test_platform_subdirectories_are_explicit(self):
        for subdir in ('linux-aarch64', 'win-64'):
            with self.subTest(subdir=subdir):
                f = self.meta / 'demo-2-h0.json'
                r = json.loads(f.read_text())
                r['subdir'] = subdir
                m.write_json(f, r)
                self.assertEqual(records.scan(self.prefix)['counts']['invalid_record'], 1)
                result = records.scan(self.prefix, True, omit={'demo-1-h0.json'}, subdirs=(subdir, 'noarch'))
                self.assertEqual(result['status'], 'PASS')

    def test_validate_prefix_rewriting_and_reject_paths(self):
        f = self.meta / 'demo-2-h0.json'
        r = json.loads(f.read_text())
        r['paths_data']['paths'][0]['sha256'] = '0'*64
        m.write_json(f, r)
        self.assertEqual(records.scan(self.prefix, True, omit={'demo-1-h0.json'})['status'], 'PASS')
        r['paths_data']['paths'][0]['_path'] = '../other/sentinel'
        m.write_json(f, r)
        self.assertEqual(records.scan(self.prefix)['counts']['invalid_record'], 1)
        self.assertEqual(self.sibling.read_bytes(), b'preserve')


if __name__ == '__main__':
    unittest.main()
