"""Exercise version reporting, existing configuration and the extracted bundles."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DistributionTests(unittest.TestCase):
    def test_release_audit_rejects_stale_label_and_wrong_heading(self):
        auditor = load('distribution_audit', ROOT / 'tools/audit_release.py')
        self.assertEqual(auditor.release_documentation(ROOT), [])
        paths = ('README.md', 'docs/testing.md', 'docs/release-checklist.md', 'CHANGELOG.md',
                 'linux/science-installer-release.json', 'windows/science-installer-release.json')
        with tempfile.TemporaryDirectory() as name:
            project = Path(name)
            for relative in paths:
                target = project / relative
                target.parent.mkdir(exist_ok=True)
                target.write_bytes((ROOT / relative).read_bytes())
            readme = project / 'README.md'
            current = readme.read_text()
            previous = current.replace('0.9.6 pending acceptance.', '0.9.4 RC9 development candidate.')
            readme.write_text(previous.replace('#096-verification', '#094-rc9-verification'))
            errors = auditor.release_documentation(project)
            self.assertIn('README current version must match the latest testing section', errors)
            self.assertIn('README Current results must link to the current testing heading', errors)
            readme.write_text(current.replace('#096-verification', '#missing'))
            self.assertEqual(auditor.release_documentation(project),
                             ['README Current results must link to the current testing heading'])

    def test_graphical_validation_with_no_terminal_records_only_skips(self):
        graphical = load('science_graphical', ROOT / 'shared/science_graphical.py')
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'graphical.json'
            with patch.object(graphical.sys.stdin, 'isatty', return_value=False), patch('builtins.print'):
                self.assertEqual(graphical.review(output), 2)
            report = json.loads(output.read_text())
            self.assertEqual(report['status'], 'MANUAL VERIFICATION REQUIRED')
            self.assertEqual(len(report['checks']), 12)
            self.assertTrue(all(result == {'automatic': 'SKIP', 'visual': 'SKIP'}
                                for result in report['checks'].values()))

    @unittest.skipUnless(sys.platform.startswith('linux') and Path('/usr/bin/python3').is_file(),
                         'Ubuntu control commands require the system Python')
    def test_control_commands_survive_broken_active_science_python(self):
        with tempfile.TemporaryDirectory(prefix='science-broken-python-') as directory:
            home = Path(directory)
            root = home / 'micromamba'
            prefix = root / 'envs/science'
            binary = prefix / 'bin/python3'
            binary.parent.mkdir(parents=True)
            marker = home / 'broken-python-invoked'
            binary.write_text('#!/bin/sh\ntouch "$HOME/broken-python-invoked"\nexit 86\n')
            binary.chmod(0o700)
            (binary.parent / 'python').symlink_to('python3')
            env = {'HOME': str(home), 'PATH': f'{binary.parent}:/usr/bin:/bin',
                   'CONDA_PREFIX': str(prefix), 'MAMBA_ROOT_PREFIX': str(root),
                   'PYTHONHOME': str(prefix), 'PYTHONPATH': str(prefix)}
            bundle = ROOT / 'linux'
            report = home / 'report.json'
            commands = [
                (['bash', bundle / '00-menu.sh'], 'i\nc\nq\n', 'Default new root:'),
                (['bash', bundle / '01-install-science.sh', '--help'], '', 'usage:'),
                (['bash', bundle / '05-diagnostics.sh', '--deep', '--root', root,
                  '--output', report], '', 'Diagnostic collection: SUCCESS'),
            ]
            for argv, answers, expected in commands:
                with self.subTest(entry=Path(argv[1]).name):
                    run = subprocess.run(argv, input=answers, env=env, cwd=home, capture_output=True,
                                         text=True, timeout=30)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    self.assertIn(expected, run.stdout)
            self.assertFalse(marker.exists())
            result = json.loads(report.read_text())
            self.assertEqual(result['collection_status'], 'SUCCESS')
            self.assertTrue(result['environment_present'])
            self.assertEqual(result['integrity']['status'], 'FAIL')

    def test_platform_versions_and_extracted_integrity(self):
        with tempfile.TemporaryDirectory(prefix='science-distribution-') as directory:
            temp = Path(directory)
            subprocess.run([sys.executable, '-B', str(ROOT / 'tools/build_distributions.py'), directory],
                           check=True, capture_output=True, text=True, timeout=45)
            for platform, launcher in [('linux', '07-test-usb-camera.sh'), ('windows', '07-TEST-USB-CAMERA.cmd')]:
                name = f'scientific-python-v0.9.6-{platform}'
                digest = hashlib.sha256((temp / (name + '.zip')).read_bytes()).hexdigest()
                self.assertEqual((temp / (name + '.zip.sha256')).read_text(), f'{digest}  {name}.zip\n')
                with ZipFile(temp / (name + '.zip')) as archive:
                    self.assertIsNone(archive.testzip())
                    self.assertTrue(all(info.date_time == (2000, 1, 1, 0, 0, 0) for info in archive.infolist()))
                    self.assertIn(f'{name}/{platform}/{launcher}', archive.namelist())
                    self.assertIn(f'{name}/shared/science-camera.py', archive.namelist())
                    self.assertIn(f'{name}/shared/science_reporting.py', archive.namelist())
                    self.assertIn(f'{name}/shared/science_graphical.py', archive.namelist())
                    self.assertIn(f'{name}/shared/science_spyder_desktop.py', archive.namelist())
                    self.assertIn(f'{name}/shared/science_validation.py', archive.namelist())
                    self.assertIn(f'{name}/shared/science_cuda_windows.py', archive.namelist())
                    if platform == 'linux':
                        self.assertEqual(archive.getinfo(f'{name}/linux/00-menu.sh').external_attr >> 16, 0o100755)
                    if platform == 'windows':
                        self.assertIn(f'{name}/windows/10-remove-micromamba-executable.ps1', archive.namelist())
                        self.assertIn(f'{name}/windows/SciencePayload.cs', archive.namelist())
                    archive.extractall(temp)
                bundle = temp / name / platform
                meta = json.loads((bundle / 'science-installer-release.json').read_text())
                self.assertEqual(meta['InstallerVersion'], '0.9.6')
                for line in (bundle / 'SHA256SUMS.txt').read_text().splitlines():
                    digest, entry = line.split('  ', 1)
                    path = (bundle.parent if entry.startswith('shared/') else bundle) / entry
                    self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest, entry)
            name = 'scientific-python-0.9.6'
            complete = temp / f'{name}.zip'
            digest = hashlib.sha256(complete.read_bytes()).hexdigest()
            self.assertEqual(complete.with_suffix('.zip.sha256').read_text(), f'{digest}  {complete.name}\n')
            with ZipFile(complete) as archive:
                self.assertIsNone(archive.testzip())
                for entry in ('linux/00-menu.sh', 'windows/00-menu.ps1', 'docs/testing.md', 'SOURCE-SHA256SUMS.txt'):
                    self.assertIn(f'{name}/{entry}', archive.namelist())
            if os.name == 'posix':
                menu = temp / 'scientific-python-v0.9.6-linux/linux/00-menu.sh'
                run = subprocess.run(['bash', menu], input='q\n', capture_output=True, text=True, timeout=20)
                self.assertEqual(run.returncode, 0, run.stderr)
                header = 'Scientific Python 0.9.6 (Ubuntu LTS)'
                self.assertEqual(run.stdout.splitlines()[1:5],
                                 [header, '=' * len(header), '', '1  Install/update Scientific Python'])
                self.assertIn('U  USB Camera Test (optional)', run.stdout)

    @unittest.skipUnless(os.name == 'posix', 'Ubuntu launcher targets a POSIX environment')
    def test_camera_launcher_uses_selected_science_python(self):
        installer = load('camera_linux_launcher', ROOT / 'linux/science-install.py')
        with tempfile.TemporaryDirectory(prefix='science-camera-root-') as directory:
            root = Path(directory) / 'µ caméra'
            prefix = root / 'envs/science'
            python = prefix / 'bin/python'
            python.parent.mkdir(parents=True)
            python.touch(mode=0o700)
            with patch.object(installer.m, 'platform_guard'), \
                 patch.object(installer, 'detect', return_value={'prior': [str(root), '/other']}), \
                 patch.object(installer.os, 'execve') as execute:
                installer.camera_launcher(['--root', str(root), '--list', '--json'])
            executable, argv, environment = execute.call_args.args
            self.assertEqual(executable, python)
            self.assertEqual(argv, [str(python), '-IB', str(ROOT / 'shared/science-camera.py'),
                                    '--list', '--json', '--prefix', str(prefix)])
            self.assertEqual(environment['PATH'].split(os.pathsep)[0], str(python.parent))

    def test_existing_configuration_and_versionless_schema(self):
        config = load('camera_release_configuration', ROOT / 'linux/science_config.py')
        package_config = config.defaults(ROOT / 'linux')
        package_config['ScientificPackages'] = [
            'scikit-image>=0.25' if config.spec_name(spec) == 'scikit-image' else spec
            for spec in package_config['ScientificPackages']
        ] + ['pytorch=*=cpu*']
        existing = json.dumps(package_config).encode()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'science-release.json'
            path.write_bytes(existing)
            value = config.effective(ROOT / 'linux', path)
            self.assertEqual(value['InstallerVersion'], '0.9.6')
            self.assertEqual(value['ScientificPackages'], package_config['ScientificPackages'])
            self.assertEqual(path.read_bytes(), existing)
            self.assertEqual(value['SchemaVersion'], 1)


if __name__ == '__main__':
    unittest.main()
