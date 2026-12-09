"""Injected command-vault faults must not precede automatic exits or entries."""
from threading import Event
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock

from real_live_commands import CommandExecution
from real_execution_runtime import RealExecutionWorker
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal


class CommandIsolationTests(TestCase):
    def test_step_floor_remains_effective_when_command_vault_is_unavailable(self):
        f=cycle.RealExecutionCycleTests();f.setUp();self.addCleanup(f.doCleanups)
        buy=f.own(target='STEP10')
        bridge=CommandExecution(f.service,store_factory=Mock(side_effect=PermissionError()),independent_commands=True)
        for bid in ('1.35','1.30'):
            f.now+=timedelta(seconds=1);f.bid=bid;f.ask=str(float(bid)+.02)
            with self.assertRaises(PermissionError):bridge.process_commands()
            results=bridge.monitor_positions()
        sale=results[-1]
        self.assertEqual(sale['instruction'],'SELL_TO_CLOSE');self.assertEqual(sale['limit'],'1.3')
        self.assertEqual(f.ledger.requests(journal.BINDING)[0]['step_profit']['floor_pct'],30)
        self.assertEqual(f.gateway.submit.call_count,2)

    def test_manual_request_is_still_processed_once_by_dedicated_role(self):
        from real_live_commands import request_close
        f=cycle.RealExecutionCycleTests();f.setUp();self.addCleanup(f.doCleanups)
        buy=f.own(target='10');vault=journal.Vault()
        request_close(journal.BINDING,buy['id'],store_factory=lambda:vault,ledger=f.ledger)
        bridge=CommandExecution(f.service,store_factory=lambda:vault,independent_commands=True)
        bridge.monitor_positions()
        self.assertEqual(f.gateway.submit.call_count,1)
        bridge.process_commands();bridge.process_commands()
        self.assertEqual(vault.data['commands'][0]['state'],'ACKNOWLEDGED')
        self.assertEqual(f.gateway.submit.call_count,2)

    def test_blocked_command_vault_does_not_hold_entry_exit_or_order_threads(self):
        blocked=Event();release=Event();prices=Event();entries=Event();orders=Event()
        execution=Mock(binding=journal.BINDING);queue=Mock()
        def vault():
            blocked.set();release.wait(3);raise PermissionError('SYNTHETIC')
        bridge=CommandExecution(execution,store_factory=vault,independent_commands=True)
        execution.monitor_positions.side_effect=lambda:(prices.set(),[])[-1]
        execution.observe_orders.side_effect=lambda:(orders.set(),[])[-1]
        queue.step.side_effect=lambda *a,**kw:entries.set()
        worker=RealExecutionWorker(queue,bridge,Mock(),separate_observation=True)
        worker.commands=bridge.process_commands
        try:
            worker.start();self.assertTrue(blocked.wait(1))
            self.assertTrue(prices.wait(1));self.assertTrue(entries.wait(1));self.assertTrue(orders.wait(1))
            self.assertFalse(worker.status()['commands_current'])
            self.assertEqual(worker.status()['manual_command_isolation_revision'],1)
        finally:release.set();worker.shutdown()

    def test_command_failure_is_visible_and_recovers_without_changing_exit_health(self):
        execution=Mock(binding=journal.BINDING)
        worker=RealExecutionWorker(Mock(),execution,Mock(),separate_observation=True)
        def fail():worker._stop.set();raise PermissionError('SYNTHETIC')
        worker.commands=fail;worker._loop('commands',.2)
        self.assertEqual(worker.status()['errors']['commands'],'LIVE_MANUAL_COMMANDS_UNAVAILABLE')
        worker._stop.clear();worker.commands=worker._stop.set;worker._loop('commands',.2)
        self.assertIsNone(worker.status()['errors']['commands'])
        execution.monitor_positions.assert_not_called()

    def test_command_vault_failure_cannot_prevent_actual_stop_or_profit_sale(self):
        for bid in ('.8','1.10'):
            with self.subTest(bid=bid):
                f=cycle.RealExecutionCycleTests();f.setUp();self.addCleanup(f.doCleanups)
                f.own(target='10');f.bid=bid;f.ask=str(float(bid)+.02)
                bridge=CommandExecution(f.service,store_factory=Mock(side_effect=PermissionError()),
                    independent_commands=True)
                with self.assertRaises(PermissionError):bridge.process_commands()
                sale=bridge.monitor_positions()[-1]
                self.assertEqual(sale['instruction'],'SELL_TO_CLOSE')
                self.assertEqual(sale['quantity'],2)
                self.assertEqual(f.gateway.submit.call_count,2) # buy, then one sale
                bridge.monitor_positions()
                self.assertEqual(f.gateway.submit.call_count,2)
