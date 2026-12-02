"""Regression cases for guarded commits, restart detection and pip/Conda isolation."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from make_transaction_fixtures import make
from test_install_progress import Fixture, manager


class RecoveryTransactionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.work = Path(temporary.name)
        self.fixture = Fixture(self.work)
        self.root = self.fixture.root
        self.prefix = self.root / 'envs/science'
        self.attempt = self.root / '.science-attempt.json'
        self.other = self.root / 'envs/other/unmanaged'
        self.other.parent.mkdir(parents=True)
        self.other.write_text('fixture')
        self.addCleanup(lambda: self.assertEqual(self.other.read_text(), 'fixture'))

    def install(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.fixture.install(reviewer=lambda *_: True)

    def test_completed_and_noop_leave_audit_without_staging(self):
        self.assertTrue(self.install())
        self.assertEqual(manager.transaction_state(self.root)['postcheck'], 'passed')
        audit = Path(json.loads(self.attempt.read_bytes())['lock_file']).parent
        self.assertTrue((audit / 'committed-plan.json').is_file())
        self.assertFalse((audit / 'work').exists())
        before = {p.name: p.read_bytes() for p in (self.prefix / 'conda-meta').iterdir()}
        with contextlib.redirect_stdout(io.StringIO()):
            changed = manager.sync(self.root, self.fixture.config, existing=True, home=self.fixture.home,
                                   mm=self.fixture.binary,
                                   runner=lambda *a, **k: subprocess.CompletedProcess([], 0, '{"success":true}', ''))
        self.assertFalse(changed)
        self.assertFalse(manager.transaction_state(self.root)['repair_required'])
        self.assertEqual(before, {p.name: p.read_bytes() for p in (self.prefix / 'conda-meta').iterdir()})

    def test_native_error_blocks_retry_preserves_journal_and_evidence(self):
        config = self.fixture.binary.with_suffix('.json')
        row = json.loads(config.read_bytes())
        row['exit_code'] = 17
        config.write_text(json.dumps(row))
        with self.assertRaisesRegex(manager.InstallError, 'exit 17'):
            self.install()
        evidence = json.loads(self.attempt.read_bytes())
        self.assertEqual(evidence['transaction_state'], 'failed')
        self.assertEqual(evidence['native_exit_code'], 17)
        self.assertTrue(evidence['repair_required'])
        self.assertEqual(evidence['environment_changed'], 'possible')
        self.assertEqual(evidence['observed_packages'], 'before')
        original = self.attempt.read_bytes()
        with self.assertRaisesRegex(manager.InstallError, 'requires Repair'):
            self.install()
        self.assertEqual(self.attempt.read_bytes(), original)

    def test_interruption_after_launch_and_after_native_success(self):
        self.assertTrue(self.install())
        for status in ('started', 'completed_unverified'):
            with self.subTest(status=status):
                manager.write_json(self.attempt, {'transaction_state': status})
                with self.assertRaisesRegex(manager.InstallError, 'requires Repair'):
                    self.install()
                self.assertEqual(manager.transaction_state(self.root)['transaction_state'], status)
        self.assertTrue(self.prefix.exists())

    def test_torn_or_legacy_journal_cannot_be_overwritten(self):
        for journal in (b'{', b'{"status":"locked_transaction_failed","package_changes_started":true}'):
            self.attempt.write_bytes(journal)
            with self.assertRaisesRegex(manager.InstallError, 'requires Repair|Unmanaged'):
                self.install()
            self.assertEqual(self.attempt.read_bytes(), journal)
            self.assertTrue(manager.transaction_state(self.root)['repair_required'])

    def test_completed_native_failure_during_postcheck(self):
        with patch.object(manager, 'restore_approved_metadata', side_effect=ValueError('bad metadata')):
            with self.assertRaisesRegex(ValueError, 'bad metadata'):
                self.install()
        evidence = json.loads(self.attempt.read_bytes())
        self.assertEqual(evidence['transaction_state'], 'completed_postcheck_failed')
        self.assertEqual(evidence['native_exit_code'], 0)
        self.assertEqual(evidence['observed_packages'], 'after')
        self.assertEqual(evidence['environment_changed'], 'yes')
        audit = Path(evidence['lock_file']).parent
        self.assertTrue((audit / 'committed-plan.json').is_file())
        self.assertTrue((audit / 'work').is_dir())
        with self.assertRaisesRegex(manager.InstallError, 'requires Repair'):
            self.install()


@unittest.skipUnless(sys.platform == 'linux', 'Linux native transaction')
class NativeUserSiteTests(unittest.TestCase):
    """Run on a host with Micromamba 2.10.0 and system pip; all roots and user sites are disposable."""
    def setUp(self):
        self.binary = os.environ.get('SCIENCE_TEST_MICROMAMBA') or shutil.which('micromamba')
        if not self.binary or subprocess.check_output([self.binary, '--version'], text=True).strip() != '2.10.0':
            self.skipTest('Set SCIENCE_TEST_MICROMAMBA to the pinned Micromamba 2.10.0 executable.')

    def test_frozen_install_updates_and_additions_with_cache_removal(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            root = home / 'root'
            prefix = root / 'envs/science'
            archives = root / 'pkgs'
            make(archives)
            rows = json.loads((archives / 'records.json').read_bytes())
            (root / 'tmp').mkdir()
            (root / 'envs/other').mkdir(parents=True)
            sibling = root / 'envs/other/sentinel'
            sibling.write_bytes(b'unchanged')
            for n, (new, old) in enumerate((
                    (['science-fixture-b-1.0-0', 'science-fixture-a-1.0-0'], []),
                    (['science-fixture-a-2.0-0'], ['science-fixture-a-1.0-0']),
                    (['science-fixture-a-2.0-1'], ['science-fixture-a-2.0-0']),
                    (['science-fixture-user-1.0-0'], []))):
                audit = root / f'audit-{n}'
                work = audit / 'work'
                work.mkdir(parents=True)
                env = manager.isolated_env(root, self.binary, home=home)
                env.update(CONDA_PKGS_DIRS=str(work / 'cache'), MAMBA_ALLOW_SOFTLINKS='false',
                           XDG_CONFIG_HOME=str(home / 'config'), XDG_CACHE_HOME=str(home / 'cache'),
                           XDG_DATA_HOME=str(home / 'data'))
                before = manager.records(prefix)
                plan = {'success': True, 'actions': {'LINK': [rows[k] for k in new],
                                                     'UNLINK': [rows[k] for k in old]}}
                lock = manager.tx.freeze(before, plan, prefix)
                manager.write_json(audit / 'approved-lock.json', lock)
                manager.tx.stage_archives(lock, work, archives, manager.safety.plain_path)
                def prepare_prefix():
                    (prefix / 'conda-meta').mkdir(parents=True)
                    (prefix / 'conda-meta/history').touch()
                def check():
                    manager.tx.assert_installed(lock['before'], manager.records(prefix).values())
                manager.tx.apply(lock, work, self.binary, root, env, manager.run_process, manager.parse_plan,
                                 check, check, manager.write_json, manager.safety.plain_path, prepare_prefix,
                                 audit_directory=audit)
                manager.restore_approved_metadata(lock, prefix)
                manager.clean_transaction_work(work)
                self.assertFalse(work.exists())
                manager.tx.assert_installed(lock['after'], manager.records(prefix).values())
                manager.record_check.require_clean(prefix, deep=True)
                self.assertEqual(sibling.read_bytes(), b'unchanged')
            self.assertEqual((prefix / 'share/science-fixture-a.txt').read_text(),
                             'science-fixture-a-2.0-1.tar.bz2\n')

    def test_real_micromamba_user_site_unlink(self):
        binary = self.binary
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            channel = work / 'channel'
            archives = channel / 'noarch'
            make(archives)
            rows = json.loads((archives / 'records.json').read_bytes())
            for subdir in ('noarch', 'linux-64'):
                dest = channel / subdir
                dest.mkdir(exist_ok=True)
                records = {r['fn']: {key: value for key, value in r.items() if key not in ('url', 'channel')}
                           for r in rows.values()} if subdir == 'noarch' else {}
                (dest / 'repodata.json').write_text(json.dumps({'packages': records, 'info': {'subdir': subdir}}))
            for protected in (False, True):
                with self.subTest(protected=protected):
                    home = work / str(protected)
                    root = home / 'root'
                    prefix = root / 'envs/science'
                    (root / 'tmp').mkdir(parents=True)
                    env = manager.isolated_env(root, binary, home=home)
                    env.update(PYTHONDONTWRITEBYTECODE='1', PIP_DISABLE_PIP_VERSION_CHECK='1',
                               PIP_CONFIG_FILE=os.devnull, PYTHONUSERBASE=str(home / 'usersite'),
                               XDG_CACHE_HOME=str(home / '.cache'), XDG_CONFIG_HOME=str(home / '.config'),
                               XDG_DATA_HOME=str(home / '.local/share'))
                    if not protected:
                        env.pop('PYTHONNOUSERSITE')
                    pip = subprocess.run([sys.executable, '-m', 'pip', '--version'], env=env, capture_output=True)
                    if pip.returncode:
                        self.skipTest('The host Python must provide pip for the native collision fixture.')
                    install = ['--offline', '--no-rc', '-r', root, '-p', prefix, '-c', channel.as_uri(),
                               '--override-channels', '--json', '-y']
                    def native(*args):
                        value = subprocess.run([binary, *args], env=env, cwd=home, capture_output=True, timeout=30)
                        self.assertEqual(value.returncode, 0, (value.stdout + value.stderr).decode(errors='replace')[-1500:])
                        return json.loads(value.stdout)
                    native('create', *install, 'science-fixture-a=1')
                    # The target uses host Python/pip only to inspect a small synthetic
                    # user-site wheel. No real home, Python package or environment is modified.
                    (prefix / 'bin').mkdir(exist_ok=True)
                    (prefix / 'bin/python').symlink_to(sys.executable)
                    user_site = Path(subprocess.check_output([sys.executable, '-c',
                                     'import site; print(site.getusersitepackages())'], env=env, text=True).strip())
                    self.assertTrue(user_site.is_relative_to(home))
                    dist = user_site / 'science_fixture_a-9.0.dist-info'
                    dist.mkdir(parents=True)
                    (dist / 'METADATA').write_text('Metadata-Version: 2.1\nName: science-fixture-a\nVersion: 9.0\n')
                    (dist / 'INSTALLER').write_text('pip\n')
                    # Mark inspection as available to the native transaction; this
                    # inert record owns no files in this synthetic prefix.
                    pip_row = dict(rows['science-fixture-b-1.0-0'], name='pip', files=[])
                    (prefix / 'conda-meta/pip-1.0-0.json').write_text(json.dumps(pip_row))
                    plan = native('update', *install, 'science-fixture-a=2')
                    self.assertTrue(plan['success'])
                    self.assertEqual([x['name'] for x in plan['actions']['UNLINK']], ['science-fixture-a'])
                    meta = prefix / 'conda-meta'
                    self.assertEqual((meta / 'science-fixture-a-1.0-0.json').exists(), not protected)
                    self.assertEqual(len(list(meta.glob('science-fixture-a-2.*.json'))), 1)
                    self.assertIn('2.0', (prefix / 'share/science-fixture-a.txt').read_text())
                    self.assertTrue((dist / 'METADATA').exists())


if __name__ == '__main__':
    unittest.main()
