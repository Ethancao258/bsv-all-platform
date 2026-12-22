"""Focused R5-L1 capability checks against the attached production baseline source."""
import ast
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / 'services/api/bsv1/app.py'

class UserError(Exception):
    def __init__(self, message, status, code):
        super().__init__(message)
        self.status, self.code = status, code


def load_policy(sales_enabled):
    tree = ast.parse(SOURCE.read_text())
    wanted = {'R5_L1_OPERATION_PATHS', 'require_write_capability'}
    nodes = [n for n in tree.body if isinstance(n, (ast.Assign, ast.FunctionDef)) and
             ((isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in wanted for t in n.targets)) or
              (isinstance(n, ast.FunctionDef) and n.name in wanted))]
    env = {'SALES_ENABLED': sales_enabled, 'UserError': UserError}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), env)
    return env


def test_l1_operations_allowlist_and_deny_by_default():
    env = load_policy(False)
    operations = env['R5_L1_OPERATION_PATHS']
    assert operations == frozenset({
        '/api/presence/heartbeat', '/api/housekeeping/clean-seat',
        '/api/housekeeping/clean-bathroom', '/api/seats/release-edit',
    })
    for path in operations:
        assert env['require_write_capability'](path) is None
    for path in ('/api/seats/open', '/api/orders/submit', '/api/checkouts/register', '/api/unknown/write'):
        try:
            env['require_write_capability'](path)
        except UserError as error:
            assert error.status == 403 and error.code == 'R5_READ_ONLY'
        else:
            raise AssertionError(f'{path} unexpectedly allowed with sales disabled')


def test_sales_gate_remains_independent():
    env = load_policy(True)
    assert env['require_write_capability']('/api/orders/submit') is None


def test_frontend_sync_is_bounded_and_single_flight():
    js = (Path(__file__).resolve().parents[2] / 'apps/store-console/bsv1/app.js').read_text()
    assert 'AbortSignal.timeout(8000)' in js
    assert 'stateRefreshPromise=null,refreshPromise=null,stateGeneration=0' in js
    assert 'const delays=[2000,4000,8000,15000,30000]' in js
    assert 'syncBackoffIndex=0' in js and 'scheduleSync(9000)' in js


def test_internal_dispatch_enforces_capability_before_transaction():
    tree = ast.parse(SOURCE.read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'handle_action')
    gate_index = next(i for i, node in enumerate(fn.body) if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name) and node.value.func.id == 'require_write_capability')
    transaction_index = next(i for i, node in enumerate(fn.body) if isinstance(node, ast.With))
    assert gate_index < transaction_index


class CapabilityTests(unittest.TestCase):
    def test_allowlist(self): test_l1_operations_allowlist_and_deny_by_default()
    def test_sales_independent(self): test_sales_gate_remains_independent()
    def test_internal_dispatch(self): test_internal_dispatch_enforces_capability_before_transaction()
    def test_frontend_sync(self): test_frontend_sync_is_bounded_and_single_flight()

if __name__ == "__main__": unittest.main()
