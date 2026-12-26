import resource,unittest,sys
from unittest.mock import patch
from pathlib import Path
from packing_engine.isolated_replay import checked_relative,search_allowance,exec_replay

class IsolatedReplayTests(unittest.TestCase):
    def test_search_budget_preserves_proof_reserve(self):
        self.assertEqual(search_allowance(24,(22,23),1,16),16)
        self.assertEqual(search_allowance(24,(22,23),3,16),14)
    def test_never_accept_raised_hard_limit(self):
        with self.assertRaises(ValueError):search_allowance(24,(22,24),1)
    def test_finite_inherited_limit_required(self):
        with self.assertRaises(ValueError):search_allowance(24,(22,resource.RLIM_INFINITY),1)
    def test_no_cpu_left_rejects(self):
        with self.assertRaises(RuntimeError):search_allowance(24,(22,23),17)
    def test_reject_absolute_or_parent_input(self):
        for name in ('/tmp/source','../source','nested/../../source'):
            with self.assertRaises(ValueError):checked_relative(name)
    def test_exec_uses_isolated_same_process_replacement(self):
        with patch('packing_engine.isolated_replay.prepare_context',return_value=Path('/tmp/pinned-context.json')), patch('packing_engine.isolated_replay.os.execve',side_effect=SystemExit) as replace:
            with self.assertRaises(SystemExit):exec_replay('queue',{},'.')
            executable,arguments,environment=replace.call_args.args
            self.assertEqual(executable,sys.executable)
            self.assertEqual(arguments[1],'-I')
            self.assertEqual(arguments[-2:],['--context','/tmp/pinned-context.json'])
            self.assertEqual(environment['OPENBLAS_NUM_THREADS'],'1')
    def test_valid_bundle_path(self):
        self.assertEqual(str(checked_relative('frozen_code/packing_engine/search.py')),'frozen_code/packing_engine/search.py')
if __name__=='__main__':unittest.main()
