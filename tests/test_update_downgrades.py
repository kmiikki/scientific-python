import importlib.util
import json
from pathlib import Path
from subprocess import CompletedProcess
import unittest
from unittest.mock import Mock

path = Path(__file__).resolve().parents[1] / 'linux/science-manager.py'
spec = importlib.util.spec_from_file_location('update_floor_tests', path)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def row(name, version):
    return dict(name=name, version=version, build='test_0', subdir='noarch', sha256='0'*64)


class NormalUpdate(unittest.TestCase):
    def setUp(self):
        self.argv = ['mamba', 'update', '--all', '-p', '/tmp/selected']
        self.before = {name: row(name, '2') for name in ('a', 'b')}
        self.runner = Mock()

    def plan(self, lower=(), remove=()):
        return dict(success=True, actions={'LINK': [row(n, '1') for n in lower],
                    'UNLINK': [self.before[n] for n in (*lower, *remove)], 'PREFIX': self.argv[-1]})

    def pick(self, initial, responses):
        self.runner.side_effect = [CompletedProcess([], int(not value['success']), json.dumps(value), '') for value in responses]
        return m.prefer_no_downgrades(initial, self.before, self.argv, {}, self.runner)

    def test_existing_solution_and_iterative_floors(self):
        current = self.plan()
        self.assertIs(self.pick(current, []), current)
        self.runner.assert_not_called()
        chosen = self.pick(self.plan(['a']), [self.plan(['b']), self.plan()])
        self.assertEqual(chosen['temporary_version_floors'], {'a': '2', 'b': '2'})
        self.assertEqual(self.runner.call_args.args[0][-3:], ['a>=2', 'b>=2', '--dry-run'])

    def test_infeasible_or_additional_removals_retain_initial_plan_for_review(self):
        initial = self.plan(['a'])
        for response in ({'success': False, 'solver_problems': ['incompatible request']}, self.plan(remove=['b'])):
            self.assertIs(self.pick(initial, [response]), initial)

    def test_mismatch_and_unverifiable_native_results_block(self):
        for response in (self.plan(['a']), {'success': False}, dict(self.plan(), prefix='/other')):
            with self.assertRaises(m.InstallError):
                self.pick(self.plan(['a']), [response])


if __name__ == '__main__':
    unittest.main()
