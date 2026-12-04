"""Exercise the Linux frontend with one native package transaction and isolated prefixes."""
import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BUNDLE = Path(__file__).resolve().parents[1] / 'linux'
spec = importlib.util.spec_from_file_location('science_linux_native', BUNDLE / 'science-install.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)
m = installer.m


def fixture_archive(folder, name, version, build, depends=()):
    row = {'name': name, 'version': version, 'build': build, 'build_number': 0,
           'depends': list(depends), 'subdir': 'noarch', 'noarch': 'generic'}
    path = folder / f'{name}-{version}-{build}.tar.bz2'
    payload = 'bin/python' if name == 'python' else f'share/{name}.txt'
    content = '''#!/bin/sh\nprintf '%s\\n' '{"installed": [], "environment": {}}'\n''' if name == 'python' else name + '\n'
    with tarfile.open(path, 'w:bz2') as archive:
        for entry, content in [('info/index.json', json.dumps(row)), ('info/files', payload + '\n'), (payload, content)]:
            value = content.encode()
            info = tarfile.TarInfo(entry)
            info.size = len(value)
            info.mode = 0o755 if entry == 'bin/python' else 0o644
            archive.addfile(info, io.BytesIO(value))
    return row | {'fn': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                  'size': path.stat().st_size}


def fixture_channel(work, config):
    channel = work / 'channel'
    noarch = channel / 'noarch'
    (channel / 'linux-64').mkdir(parents=True)
    noarch.mkdir()
    known = {'python': ('3.14.4', 'h0'), 'python_abi': ('3.14', '0_cp314'),
             'spyder': ('6.1.9', 'h0'), 'opencv': ('5.1.1', 'qt6_h0'),
             'ffmpeg': ('9.0.2', 'gpl_h0'), 'apache-arrow-proc': ('20', 'cpu')}
    rows = [fixture_archive(noarch, name, *known.get(name, ('1.0', 'h0')))
            for name in map(m.spec_name, config['ScientificPackages'])]
    rows += [fixture_archive(noarch, 'pytorch', '2.13.0', 'cpu_h0'),
             fixture_archive(noarch, 'user-extra', '1.0', '0'),
             fixture_archive(noarch, 'numpy', '2.0', 'h1')]
    for row in rows:
        row.update(channel=channel.as_uri(), url=(noarch / row['fn']).as_uri())
    for subdir in ('noarch', 'linux-64'):
        index = {'info': {'subdir': subdir}, 'packages': {row['fn']: row for row in rows} if subdir == 'noarch' else {},
                 'packages.conda': {}}
        (channel / subdir / 'repodata.json').write_text(json.dumps(index))
    return channel.as_uri()


class NativeFixture(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix='science-native-')
        self.addCleanup(workspace.cleanup)
        self.work = Path(workspace.name)
        self.home = self.work / 'home'
        self.root = self.home / 'Unicode åä root'
        self.prefix = self.root / 'envs/science'
        self.other = self.root / 'envs/diranalyser'
        self.other.mkdir(parents=True)
        (self.other / 'preserve.txt').write_text('separate environment')
        self.config = m.science_config.effective(BUNDLE, path=self.work / 'absent.json')
        self.mm = shutil.which('micromamba')
        self.output = []

    def set_local_native(self):
        if self.mm is None:
            self.skipTest('Micromamba executable unavailable')
        self.config['Channels'] = [fixture_channel(self.work, self.config)]

    def test_only_a_verified_disabled_spyder_descriptor_explains_the_unlink_warning(self):
        menu = self.prefix / 'Menu'
        menu.mkdir(parents=True)
        backup = menu / 'spyder-menu.json.bak'
        expected = b'{"menu_items":[]}'
        backup.write_bytes(expected)
        record = {'paths_data': {'paths': [{'_path': 'Menu/spyder-menu.json', 'path_type': 'hardlink',
                  'sha256_in_prefix': hashlib.sha256(expected).hexdigest()}]}}
        self.assertTrue(m.disabled_spyder_menu(self.prefix, record))
        backup.write_bytes(b'changed')
        self.assertFalse(m.disabled_spyder_menu(self.prefix, record))
        self.assertFalse(m.disabled_spyder_menu(self.prefix, {}))

    def execute(self, answer):
        def native(argv, env, fd):
            self.assertNotIn('--yes', argv)
            self.assertNotIn('-y', argv)
            self.assertNotIn('--json', argv)
            self.assertNotIn('--offline', argv)
            self.assertNotIn('--prune', argv)
            self.assertEqual(env['CONDA_PKGS_DIRS'], str(self.root / 'pkgs'))
            self.assertNotIn('MAMBA_ALWAYS_YES', env)
            self.assertNotIn('CONDA_ALWAYS_YES', env)
            os.fstat(fd)
            result = subprocess.run(list(map(str, argv)), input=answer + '\n', env=env,
                                    pass_fds=(fd,), capture_output=True, text=True)
            self.output.append(result.stdout + result.stderr)
            if result.returncode:
                print(self.output[-1], file=sys.stderr)
            return result.returncode
        return native

    def run_sync(self, config=None, execute=None, **options):
        changed, _ = m.sync(self.root, self.config if config is None else config,
                            mm=self.mm, home=self.home, existing=True,
                            execute=execute or self.execute('y'), **options)
        return changed

    def test_native_install_update_cancel_and_remove_preserve_other_environments(self):
        self.set_local_native()
        base_names = {m.spec_name(request) for request in self.config['ScientificPackages']}
        with patch.dict(os.environ, {'MAMBA_ALWAYS_YES': 'true', 'CONDA_ALWAYS_YES': 'true'}):
            self.assertTrue(self.run_sync())
            self.assertTrue(base_names <= m.records(self.prefix).keys())
            self.assertIn('Confirm changes:', self.output[-1])
            self.assertIn('Linking', self.output[-1])
            self.assertFalse((self.root / '.science-transactions').exists())
            self.assertFalse((self.root / '.science-update-plan.json').exists())
            self.assertFalse(self.run_sync())
            self.assertIn('All requested packages already installed', self.output[-1])
        install = m.native_command(self.mm, self.root, self.prefix, 'install', self.config['Channels'])
        extra = subprocess.run(list(map(str, [*install, 'user-extra'])), input='y\n',
                               env=m.isolated_env(self.root, self.mm, self.home), capture_output=True, text=True)
        self.assertEqual(extra.returncode, 0, extra.stdout + extra.stderr)
        saved = self.config | {'ScientificPackages': [s if s != 'numpy' else 'numpy=1' for s in self.config['ScientificPackages']]}
        before = m.records(self.prefix)
        with self.assertRaisesRegex(m.OperationDeclined, 'preserved'):
            self.run_sync(saved, execute=self.execute('n'))
        self.assertEqual(m.records(self.prefix), before)
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'ready')
        self.assertTrue(self.run_sync(saved))
        self.assertIn('Downgrade', self.output[-1])
        self.assertEqual(m.records(self.prefix)['numpy']['version'], '1.0')
        self.assertEqual(m.records(self.prefix)['user-extra'], before['user-extra'])
        self.assertTrue(self.run_sync())
        self.assertIn('Upgrade', self.output[-1])
        self.assertEqual(m.records(self.prefix)['numpy']['version'], '2.0')
        optional = self.config | {'ScientificPackages': [*self.config['ScientificPackages'], "pytorch[build='cpu*']"]}
        self.assertTrue(self.run_sync(optional))
        self.assertFalse(m.remove_optional(self.root, self.config, {'pytorch'}, self.mm, self.home, execute=self.execute('n')))
        self.assertIn('pytorch', m.records(self.prefix))
        self.assertTrue(m.remove_optional(self.root, self.config, {'pytorch'}, self.mm, self.home, execute=self.execute('y')))
        self.assertNotIn('pytorch', m.records(self.prefix))
        self.assertIn('user-extra', m.records(self.prefix))
        self.assertEqual((self.other / 'preserve.txt').read_text(), 'separate environment')
        self.assertEqual(m.remove_science(self.root, self.home, mm=self.mm)['status'], 'PASS')
        self.assertFalse(self.prefix.exists())
        self.assertTrue(self.other.is_dir())
        self.assertTrue((self.root / 'pkgs').is_dir())

    def test_update_entry_migrates_legacy_lock_in_place_and_repeats(self):
        self.set_local_native()
        self.assertTrue(self.run_sync())
        self.assertFalse(self.run_sync())
        lock = self.root / m.LOCK_NAME
        lock.chmod(0o664)
        self.root.chmod(0o775)
        original_inode = lock.stat().st_ino
        def snapshot():
            return {path: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in [*self.prefix.glob('conda-meta/*'), *self.prefix.glob('share/*'),
                                 self.other / 'preserve.txt'] if path.is_file()}
        self.output.clear()
        settings = self.home / '.config/scientific-python/science-release.json'
        m.write_json(settings, m.science_config.defaults(BUNDLE))
        m.science_config._bind_origin(settings, self.root)
        inventory = {'roots': {str(self.root): ['existing directory']}, 'executables': [self.mm],
                     'details': {str(self.root): {'executables': [self.mm]}}, 'prior': [str(self.root)]}
        real_sync = m.sync

        for first in (True, False):
            before = snapshot()

            def sync(root, config, **kwargs):
                self.assertEqual(snapshot(), before, 'Migration changed package data before Micromamba ran.')
                return real_sync(root, config, **kwargs, execute=self.execute('y'))

            with (contextlib.redirect_stdout(io.StringIO()) as output,
                  patch.dict(os.environ, {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.home / '.config')}),
                  patch.object(sys, 'argv', ['science-install.py', 'install']),
                  patch.object(sys.stdin, 'isatty', return_value=True),
                  patch.object(output, 'isatty', return_value=True),
                  patch.object(m, 'platform_guard'),
                  patch.object(m, 'release', return_value=self.config),
                  patch.object(m, 'sync', side_effect=sync),
                  patch.object(installer, 'detect', return_value=inventory),
                  patch.object(installer, 'ask', side_effect=['3', str(self.root), 'n']),
                  patch.object(installer, 'finalize_launchers', return_value='Not requested'),
                  patch.object(installer, 'run_runtime', return_value={'status': 'PASS'})):
                self.assertEqual(installer.main(), 0, output.getvalue())
            self.assertIn('Package installation: No package changes', output.getvalue())
            self.assertEqual('normalized 0664 to 0600' in output.getvalue(), first)
            self.assertIn('All requested packages already installed', self.output[-1])
            self.assertEqual(lock.stat().st_ino, original_inode)
            self.assertEqual(lock.stat().st_mode & 0o777, 0o600)
            history = self.prefix / 'conda-meta/history'
            after = snapshot()
            self.assertEqual({name: digest for name, digest in after.items() if name != history},
                             {name: digest for name, digest in before.items() if name != history})

    def test_external_package_change_requires_a_new_quick_check(self):
        self.set_local_native()
        self.run_sync()
        with patch.dict(os.environ, {'HOME': str(self.home), 'XDG_CONFIG_HOME': str(self.home / '.config')}):
            m.artifacts(self.root, home=self.home, mm=self.mm)
            m.write_json(self.root / 'science-runtime.json', {'status': 'PASS'})
            m.mark_complete(self.root, self.config, home=self.home, mm=self.mm)
        state = m.read_state(self.root)
        installed = m.records(self.prefix)
        self.assertTrue(installer.finalization_current(self.root, self.mm, self.home, None, self.config, state, installed))

        install = m.native_command(self.mm, self.root, self.prefix, 'install', self.config['Channels'])
        result = subprocess.run(list(map(str, [*install, 'user-extra'])), input='y\n',
                                env=m.isolated_env(self.root, self.mm, self.home), capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        changed, installed = m.sync(self.root, self.config, mm=self.mm, home=self.home, existing=True,
                                    execute=self.execute('y'))
        self.assertFalse(changed)
        self.assertFalse(installer.finalization_current(self.root, self.mm, self.home, None, self.config, state, installed))

    def test_targeted_updates_send_required_matchspecs(self):
        names = ['ordinary', 'tooling-kit', 'numpy>=2,<3', 'channel::other', "pytorch[build='cuda*']"]
        expected = ["ordinary[build_number='>=0']", "tooling-kit[build_number='>=0']", *names[2:]]
        self.assertEqual(m.native_matchspecs(['micromamba', 'update'], names), expected)
        self.assertEqual(m.native_matchspecs(['micromamba', 'install'], names), names)

    def test_cuda_preview_observes_only_runtime_and_architecture(self):
        installed = {'cuda-version': {'name': 'cuda-version', 'version': '12.8'},
                     'cuda-arch': {'name': 'cuda-arch', 'version': '12.0'},
                     'ordinary': {'name': 'ordinary', 'version': '1'}}
        plan = {'success': True, 'actions': {
            'UNLINK': [installed['ordinary'], installed['cuda-version']],
            'LINK': [{'name': 'cuda-version', 'version': '12.9'}],
        }}
        projected = m.proposed_cuda_versions(json.dumps(plan), installed)
        self.assertEqual(projected, {'cuda-version': {'name': 'cuda-version', 'version': '12.9'},
                                     'cuda-arch': installed['cuda-arch']})
        plan['actions']['UNLINK'].append(installed['cuda-arch'])
        self.assertNotIn('cuda-arch', m.proposed_cuda_versions(json.dumps(plan), installed))
        with self.assertRaisesRegex(m.InstallError, 'successful CUDA solve'):
            m.proposed_cuda_versions('{"success":false}', installed)
        self.assertIn('gxx_linux-64>=6,<15', m.CUDA_129_HOST)
        self.assertIn('sysroot_linux-64<2.40', m.CUDA_129_HOST)

    def test_new_interrupted_prefix_remains_owned_without_runtime_or_final_file(self):
        def interrupted(*_):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.run_sync(execute=interrupted)
        self.assertTrue(m.owned_science(self.root))
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'create_interrupted')
        self.assertFalse((self.root / '.science-attempt.json').exists())
        # The durable identity survives even if an interrupted process did not write the in-prefix marker.
        (self.prefix / '.science-owner.json').unlink()
        self.assertTrue(m.owned_science(self.root))
        result = m.remove_science(self.root, self.home)
        self.assertEqual(result['status'], 'PASS')
        self.assertFalse(self.prefix.exists())
        self.assertTrue(self.other.is_dir())

    def test_existing_interrupted_prefix_preserves_packages_and_repairs_in_place(self):
        self.set_local_native()
        self.assertTrue(self.run_sync())
        before = m.records(self.prefix)
        self.assertTrue(before)
        with self.assertRaisesRegex(m.InstallError, 'exit 17'):
            self.run_sync(execute=lambda *_: 17)
        self.assertEqual(m.records(self.prefix), before)
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'update_interrupted')
        with self.assertRaisesRegex(m.InstallError, 'menu R'):
            self.run_sync()
        def repaired(argv, env, fd):
            self.assertIn('--force-reinstall', argv)
            self.assertNotIn('--yes', argv)
            # Native force-reinstall cannot identify a file:// channel with this
            # Micromamba build. Simulate completion at the native process boundary.
            with (self.prefix / 'conda-meta/history').open('a') as history:
                history.write('# native repair completed\n')
            return 0
        self.assertFalse(self.run_sync(repair=True, execute=repaired))
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'ready')
        record = next((self.prefix / 'conda-meta').glob('numpy-*.json'))
        record.write_text('{')
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'invalid_package_database')
        self.assertTrue(m.owned_science(self.root))

    def test_unknown_prefix_cannot_be_modified_or_removed(self):
        self.prefix.mkdir()
        sentinel = self.prefix / 'unrelated.txt'
        sentinel.write_text('unrelated')
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'unmanaged')
        for operation in (self.run_sync, lambda: m.remove_science(self.root, self.home, mm=self.mm)):
            with self.assertRaisesRegex(m.InstallError, 'ownership is unverified'):
                operation()
        self.assertEqual(sentinel.read_text(), 'unrelated')

    def test_incompatible_foundation_request_is_rejected_by_native_solver(self):
        self.set_local_native()
        requests = ["opencv[version='<5',build='qt6*']" if m.spec_name(spec) == 'opencv' else spec
                    for spec in self.config['ScientificPackages']]
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaisesRegex(m.InstallError, 'exit 1'):
            self.run_sync(self.config | {'ScientificPackages': requests})
        self.assertIn('Could not solve', self.output[-1])
        self.assertEqual(m.records(self.prefix), {})
        self.assertEqual(m.transaction_state(self.root)['environment_state'], 'create_interrupted')

    def test_native_manager_target_is_detected_before_opening_a_prefix_file(self):
        process = self.work / 'process'
        process.mkdir()
        (process / 'cwd').symlink_to(self.home)
        variants = [(['micromamba', 'install', '-p', str(self.prefix), 'numpy'], 'micromamba'),
                    (['python', '-m', 'conda', 'install', '--prefix=' + str(self.prefix)], 'python'),
                    (['micromamba', 'update', '-n', 'science'], 'micromamba')]
        (process / 'environ').write_bytes(b'MAMBA_ROOT_PREFIX=' + os.fsencode(self.root) + b'\0')
        for args, name in variants:
            with self.subTest(args=args):
                (process / 'cmdline').write_bytes(b'\0'.join(map(os.fsencode, args)))
                self.assertTrue(m.processes.targeting_prefix(process, name, self.prefix))
                self.assertFalse(m.processes.targeting_prefix(process, name, self.other))

    def test_validation_retains_payload_checks_and_diagnostics_are_lightweight(self):
        m.claim_prefix(self.root, self.prefix, Path('/fixture/bin/micromamba'), fresh=True)
        meta = self.prefix / 'conda-meta'
        payload = self.prefix / 'demo.txt'
        payload.write_bytes(b'payload')
        row = dict(name='demo', version='1', build='0', subdir='linux-64', sha256='a' * 64,
                   files=[payload.name], paths_data={'paths': [{'_path': payload.name, 'path_type': 'hardlink',
                   'sha256_in_prefix': hashlib.sha256(b'payload').hexdigest()}]})
        m.write_json(meta / 'demo-1-0.json', row)
        self.assertEqual(m.record_check.scan(self.prefix, deep=True)['status'], 'PASS')
        payload.write_bytes(b'changed')
        light = m.diagnostics(self.root, self.work / 'light.json')
        deep = m.diagnostics(self.root, self.work / 'deep.json', deep=True)
        self.assertEqual(light['integrity']['status'], 'PASS')
        self.assertEqual(deep['integrity']['counts'], {'modified': 1})

    def test_stale_legacy_work_cleanup_retains_plans_and_backup(self):
        base = self.root / '.science-transactions'
        m.write_json(base / '.owner.json', {'managed_by': m.safety.PRODUCT, 'root': str(self.root), 'scope': 'locked-transactions'})
        archived = {'prefix': str(self.prefix), 'schema': 2}
        transaction = base / m.fingerprint(archived)
        m.write_json(transaction / 'approved-lock.json', archived)
        scratch = transaction / 'work'
        scratch.mkdir()
        (scratch / 'cache.txt').write_text('old cache')
        archive = transaction / 'rollback.txt'
        archive.write_text('retain evidence')
        self.assertEqual(m.legacy_disposable(self.root), [scratch])
        m.cleanup_legacy(self.root, [scratch], home=self.home)
        self.assertFalse(scratch.exists())
        self.assertEqual(archive.read_text(), 'retain evidence')
        self.assertTrue((transaction / 'approved-lock.json').is_file())

class InstallationUiTests(unittest.TestCase):
    def test_install_and_validation_show_the_preview_once_and_log_it(self):
        for action, boundary in (('install', 'ensure_micromamba'), ('validate', 'check_micromamba')):
            with self.subTest(action=action), tempfile.TemporaryDirectory(prefix='science-install-ui-') as directory:
                work = Path(directory)
                root = work / 'micromamba'
                root.mkdir()
                config = m.science_config.effective(BUNDLE, path=work / 'absent.json')
                config['InstallerVersion'] = '10.20.300'

                def stop_at_validation(*args, **kwargs):
                    print('Fixture reached Micromamba validation.')
                    raise m.InstallError('Fixture stops before native execution.')

                with contextlib.ExitStack() as stack:
                    output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
                    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
                    for mock in (
                        patch.dict(os.environ, {'XDG_CONFIG_HOME': str(work / 'config')}),
                        patch.object(sys.stdin, 'isatty', return_value=True),
                        patch.object(output, 'isatty', return_value=True),
                        patch.object(installer, 'select_optional_packages', return_value=True),
                        patch.object(sys, 'argv', ['science-install.py', action]),
                        patch.object(Path, 'home', return_value=work),
                        patch.object(m, 'platform_guard'),
                        patch.object(m, 'guard_science'),
                        patch.object(m, 'release', return_value=config),
                        patch.object(installer, 'detect', return_value={'prior': []}),
                        patch.object(installer, 'select', return_value=('Existing', root, root / 'bin/micromamba')),
                        patch.object(installer, 'ask', return_value='n'),
                        patch.object(installer, 'diagnostics'),
                        patch.object(installer, boundary, side_effect=stop_at_validation),
                    ):
                        stack.enter_context(mock)
                    self.assertEqual(installer.main(), 1)

                log, = (work / '.local/state/scientific-python/logs').glob('*.log')
                for text in (output.getvalue(), log.read_text()):
                    self.assertEqual(text.count('Current                  Target'), 1)
                    self.assertLess(text.index('Current                  Target'),
                                    text.index('Fixture reached Micromamba validation.'))
                    instruction = ('Validation checks installed files and runs isolated probes.' if action == 'validate'
                                   else 'The package manager shows the exact resolved target versions before approval.')
                    self.assertIn(instruction, text)
                    heading = 'Scientific Python 10.20.300 (Ubuntu LTS)'
                self.assertEqual(text.count(heading + '\n' + '=' * len(heading) + '\n\n'),
                                 1 if action == 'validate' else 2)
                self.assertFalse((root / 'envs/science').exists())
