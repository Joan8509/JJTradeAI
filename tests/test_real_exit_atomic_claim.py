"""Owned exit atomic claim: durable reservation, crash and transport guards."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock
from real_exit_claim import PreparedExitClaim
from real_order_ledger import RealOrderBlocked,RealOrderLedger,RealOrderCoordinator
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal
from tests import test_real_exit_dispatch_recovery as recovery


class AtomicCycleTests(cycle.RealExecutionCycleTests):
    def setUp(self):
        super().setUp();self.service.exit_atomic_claim_enabled=True


class AtomicRecoveryTests(recovery.ExitRecoveryTests):
    def setUp(self):
        super().setUp();self.f.service.exit_atomic_claim_enabled=True


class AtomicWireTests(recovery.ExitWireTests):
    def wire(self):
        result=super().wire();self.service.exit_atomic_claim_enabled=True;return result


class ExitClaimTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp();self.buy=self.f.own()
        self.f.gateway.submit.reset_mock();self.f.service.exit_atomic_claim_enabled=True

    def prepare(self,**changes):
        arguments=dict(intent='OWNED_EXIT',contract=self.buy['contract'],instruction='SELL_TO_CLOSE',
            parent_id=self.buy['id'],quantity=2,limit='.8',price_increment='.01',expires_at=self.f.now+timedelta(seconds=3))
        arguments.update(changes)
        return self.f.ledger.prepare_exit_submission(journal.BINDING,register=lambda row:None,**arguments)

    def test_reservation_and_both_transitions_are_durable_in_one_write(self):
        save=Mock(wraps=self.f.vault.save);self.f.vault.save=save
        claim=self.prepare();self.assertEqual(save.call_count,1)
        identity=claim.snapshot()['id']
        self.assertEqual([e['state'] for e in self.f.vault.data['events'] if e.get('request')==identity],['PREPARED','SUBMITTING'])
        self.assertEqual(self.f.ledger.available_to_close(journal.BINDING,self.buy['contract']),0)
        def gateway(row):self.assertEqual(save.call_count,1);return '201'
        self.f.gateway.submit.side_effect=gateway
        self.f.coordinator.submit(journal.BINDING,identity,prepared_claim=claim)
        self.assertEqual(save.call_count,2)

    def test_ticket_cannot_be_consumed_concurrently_more_than_once(self):
        claim=self.prepare();identity=claim.snapshot()['id']
        def consume(_):
            try:return claim.take(self.f.ledger,journal.BINDING,identity)['id']
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(consume,range(12)))
        self.assertEqual(results.count(identity),1)

    def test_ticket_is_bound_to_parent_identity_account_process_ledger_and_seal(self):
        claim=self.prepare();identity=claim.snapshot()['id']
        for ledger,binding,key in ((self.f.ledger,'b'*64,identity),(self.f.ledger,journal.BINDING,'f'*32),
                (RealOrderLedger(lambda:self.f.vault),journal.BINDING,identity)):
            with self.assertRaises(ValueError):claim.take(ledger,binding,key)
        with self.assertRaises(ValueError):PreparedExitClaim(self.f.ledger,claim.snapshot(),object())
        snapshot=claim.snapshot();snapshot['quantity']=99
        self.assertEqual(claim.take(self.f.ledger,journal.BINDING,identity)['quantity'],2)

    def test_restart_cannot_adopt_a_claim_or_resend_submitting_request(self):
        claim=self.prepare();identity=claim.snapshot()['id'];ledger=RealOrderLedger(lambda:self.f.vault)
        coordinator=RealOrderCoordinator(ledger,self.f.gateway,lambda *a:True)
        with self.assertRaises(ValueError):coordinator.submit(journal.BINDING,identity,prepared_claim=claim)
        with self.assertRaises(RealOrderBlocked):coordinator.submit(journal.BINDING,identity)
        self.f.gateway.submit.assert_not_called()

    def test_duplicate_intent_and_competing_exit_cannot_reserve_same_position(self):
        self.prepare()
        with self.assertRaises(RealOrderBlocked):self.prepare()
        with self.assertRaisesRegex(RealOrderBlocked,'CLOSE_QUANTITY_NOT_OWNED'):self.prepare(intent='OTHER')

    def test_hold_invalid_parent_missing_ownership_and_wrong_instruction_block_claim(self):
        with self.assertRaises(RealOrderBlocked):self.prepare(parent_id=None)
        with self.assertRaises(RealOrderBlocked):self.prepare(parent_id='f'*32)
        with self.assertRaises(RealOrderBlocked):self.prepare(quantity=3)
        with self.assertRaises(RealOrderBlocked):self.prepare(instruction='BUY_TO_OPEN')
        self.f.vault.data['requests'][self.buy['id']]['external_close_hold']=['SYNTHETIC']
        with self.assertRaisesRegex(RealOrderBlocked,'LIVE_EXTERNAL_CLOSE'):self.prepare()

    def test_save_failure_issues_no_claim_and_cleans_active_dispatch(self):
        self.f.ledger.trigger_exit(journal.BINDING,self.buy['id'],'STOP')
        self.f.bid='.8';self.f.ask='.82';self.f.vault.save=Mock(side_effect=OSError('SYNTHETIC_SAVE_FAILURE'))
        self.f.service.monitor_positions()
        self.f.gateway.submit.assert_not_called();self.assertFalse(self.f.service._active_exit_submissions)
        self.assertEqual(set(self.f.service._drafts),{self.buy['id']})

    def test_denied_local_grant_is_proven_unsent_and_releases_reservation(self):
        claim=self.prepare();self.f.coordinator.grant=lambda *args:False
        row=self.f.coordinator.submit(journal.BINDING,claim.snapshot()['id'],prepared_claim=claim)
        self.assertEqual(row['state'],'EXPIRED');self.assertIn('ORDER_HTTP_NOT_ATTEMPTED',row['issues'])
        self.f.gateway.submit.assert_not_called()
        self.assertEqual(self.f.ledger.available_to_close(journal.BINDING,self.buy['contract']),2)

    def test_timeout_remains_uncertain_and_cannot_create_another_exit(self):
        self.f.bid='.8';self.f.ask='.82';self.f.gateway.submit.side_effect=TimeoutError()
        result=self.f.service.monitor_positions()[-1];self.assertEqual(result['state'],'UNCERTAIN')
        self.f.service.monitor_positions();self.f.gateway.submit.assert_called_once()
        with self.assertRaises(RealOrderBlocked):self.prepare()

    def test_step_floor_five_closes_only_after_extension_and_retracement(self):
        self.f.vault.data['requests'][self.buy['id']]['exit_plan']['target']='STEP10'
        self.f.bid='1.04';self.f.ask='1.06';self.f.service.monitor_positions()
        self.f.gateway.submit.assert_not_called()
        self.f.now+=timedelta(seconds=1);self.f.bid='1.10';self.f.ask='1.12'
        self.f.service.monitor_positions();self.f.gateway.submit.assert_not_called()
        self.f.now+=timedelta(seconds=1);self.f.bid='1.05';self.f.ask='1.07'
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['limit'],'1.05');self.f.gateway.submit.assert_called_once()

    def test_stop_takes_priority_over_armed_step_floor(self):
        self.f.vault.data['requests'][self.buy['id']]['exit_plan']['target']='STEP10'
        self.f.bid='1.21';self.f.ask='1.23';self.f.service.monitor_positions()
        self.f.now+=timedelta(seconds=1);self.f.bid='.8';self.f.ask='.82'
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['limit'],'0.8')
        self.assertEqual(self.f.vault.data['requests'][self.buy['id']]['exit_trigger'],'STOP')
