"""REAL step-profit integration with isolated vaults/gateway, never a broker."""
from datetime import timedelta
from decimal import Decimal as D
from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock
from real_step_profit import advance
from real_broker_target import BrokerProfitTargets
from real_execution_service import RealExecutionService
from real_trade_notices import execution_event,format_execution,RealTradeNotices
from real_order_ledger import RealOrderLedger,RealOrderBlocked
from real_live_control import RealRuntimeProxy
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal
from tests.test_schwab_execution_snapshot import snapshot

class PolicyTests(TestCase):
    def seq(self,prices,cost='1',tick='.01'):
        state=None;reason=None
        for i,bid in enumerate(prices):
            state,reason=advance(state,cost=cost,bid=bid,
                quote_at=(journal.NOW+timedelta(seconds=i)).isoformat(),increment=tick)
        return state,reason
    def test_rounded_ten_arms_five_without_immediate_sale(self):
        s,r=self.seq(['.51'],cost='.46');self.assertIsNone(r);self.assertEqual(s['floor_pct'],5);self.assertEqual(D(s['floor_bid']),D('.49'))
    def test_ratcheting_ten_twenty_thirty_then_retrace(self):
        s,r=self.seq(['1.15','1.25','1.35','1.30']);self.assertEqual(s['floor_pct'],30);self.assertEqual(r,'STEP')
    def test_touch_twenty_does_not_imply_a_previous_higher_bid(self):
        s,r=self.seq(['1.15','1.20']);self.assertEqual(s['floor_pct'],15);self.assertIsNone(r)
    def test_one_quote_can_jump_many_levels_without_looping(self):
        s,r=self.seq(['1000000']);self.assertGreater(s['floor_pct'],1000);self.assertIsNone(r)
    def test_no_invented_increment_when_metadata_absent(self):
        s,r=self.seq(['.51','.48'],cost='.46',tick=None);self.assertEqual(r,'STEP');self.assertEqual(D(s['floor_bid']),D('.483'))
    def test_duplicate_and_old_sources_do_not_rewrite_state(self):
        s,r=self.seq(['1.25']);t,reason=advance(s,cost='1',bid='1.10',quote_at=journal.NOW.isoformat(),increment='.01')
        self.assertEqual(t,s);self.assertIsNone(reason)
    def test_increment_metadata_change_does_not_reduce_floor(self):
        s,_=self.seq(['.63'],cost='.46')
        t,_=advance(s,cost='.46',bid='.64',quote_at=(journal.NOW+timedelta(seconds=1)).isoformat(),increment=None)
        self.assertGreaterEqual(D(t['floor_bid']),D(s['floor_bid']))
    def test_changed_final_cost_is_not_silently_rebased(self):
        s,_=self.seq(['1.15'])
        with self.assertRaises(ValueError):advance(s,cost='2',bid='2.5',quote_at=(journal.NOW+timedelta(seconds=1)).isoformat())

class ExecutionTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp();self.buy=self.f.own(target='STEP10')
        self.f.gateway.submit.reset_mock();self.f.gateway.cancel.reset_mock()
    def quote(self,bid):
        self.f.now+=timedelta(seconds=1);self.f.bid=bid;self.f.ask=str(D(bid)+D('.02'))
        return self.f.service.monitor_positions()
    def rows(self):return self.f.ledger.requests(journal.BINDING)
    def confirm(self,sale,total,status):
        row=next(r for r in self.rows() if r['id']==sale['id'])
        records=[(f['quantity'],f['price'],f['time']) for f in row['fills'].values()]
        prior=sum(r[0] for r in records)
        if total>prior:records.append((total-prior,sale['limit'],self.f.now.isoformat()))
        self.f.responses[row['broker_id']]=snapshot(row,records,status);self.f.service.observe_orders()
    def test_no_native_fixed_limit_for_step(self):
        preview=Mock();BrokerProfitTargets(self.f.service,preview).step();preview.preview.assert_not_called()
        self.assertEqual(self.quote('1.25'),[]);self.f.gateway.submit.assert_not_called()
    def test_five_floor_sends_one_bid_limit_and_not_fixed_target(self):
        self.quote('1.10');sale=self.quote('1.05')[-1];self.assertEqual(D(sale['limit']),D('1.05'))
        self.assertEqual(self.rows()[0]['exit_trigger'],'STEP');self.assertEqual(len(self.rows()),2)
        self.f.gateway.submit.assert_called_once()
    def test_retrace_at_thirty_sends_bid_not_ten(self):
        self.quote('1.35');sale=self.quote('1.30')[-1]
        self.assertEqual(D(sale['limit']),D('1.30'));self.assertEqual(self.rows()[0]['step_profit']['floor_pct'],30)
    def test_restart_reconstructs_persisted_floor_without_new_buy(self):
        self.quote('1.35');self.f.service._drafts={}
        self.f.service.ledger=RealOrderLedger(lambda:self.f.vault,lambda:self.f.now)
        sale=self.quote('1.30')[-1];self.assertEqual(D(sale['limit']),D('1.30'));self.f.gateway.submit.assert_called_once()
    def test_uncertain_close_never_reposts(self):
        self.f.gateway.submit.side_effect=TimeoutError();self.quote('1.10');self.quote('1.05');self.quote('1.15')
        self.assertEqual(self.rows()[-1]['state'],'UNCERTAIN');self.f.gateway.submit.assert_called_once()
    def test_uncertain_step_exit_keeps_review_visible_and_notifies_once(self):
        store=journal.Vault();sender=Mock(return_value={'message_id':123})
        notices=RealTradeNotices(journal.BINDING,self.f.ledger,store_factory=lambda:store,
            sender=sender,clock=lambda:self.f.now)
        notices.exit_status_provider=lambda:self.f.service.exit_observations
        notices.initialize();notices.step();sender.reset_mock()
        self.f.gateway.submit.side_effect=TimeoutError()
        self.quote('1.10');self.quote('1.05')
        for _ in range(3):
            result=self.quote('1.04')
            self.assertEqual(result[-1]['code'],'LIVE_STEP_EXIT_CONFIRMATION_PENDING')
            notices.step()
        sender.assert_called_once();self.f.gateway.submit.assert_called_once()
        self.assertIn('Salida de ganancia escalonada activada',sender.call_args.args[0])
    def test_quote_failure_does_not_erase_saved_floor_or_prevent_recovery(self):
        self.quote('1.35');original=self.f.service.quote_contract
        self.f.service.quote_contract=Mock(side_effect=TimeoutError())
        self.f.service.monitor_positions();self.f.gateway.submit.assert_not_called()
        self.assertEqual(self.rows()[0]['step_profit']['floor_pct'],30)
        self.f.service.quote_contract=original
        sale=self.quote('1.30')[-1];self.assertEqual(D(sale['limit']),D('1.30'))
    def test_stop_takes_priority_after_a_profitable_floor(self):
        self.quote('1.35');sale=self.quote('.79')[-1]
        self.assertEqual(self.rows()[0]['exit_trigger'],'STOP');self.assertEqual(D(sale['limit']),D('.79'))
        self.f.gateway.submit.assert_called_once()
    def test_partial_step_reprice_sells_only_confirmed_remaining_quantity(self):
        self.quote('1.10');sale=self.quote('1.05')[-1];self.confirm(sale,1,'WORKING')
        self.quote('1.04');self.f.gateway.cancel.assert_called_once();self.f.gateway.submit.assert_called_once()
        self.confirm(sale,1,'CANCELED');remaining=self.quote('1.03')[-1]
        self.assertEqual(remaining['quantity'],1);self.assertEqual(D(remaining['limit']),D('1.03'))
    def test_partial_close_does_not_duplicate_and_stop_sells_only_remainder(self):
        self.quote('1.10');sale=self.quote('1.05')[-1];self.confirm(sale,1,'WORKING');self.quote('.80')
        self.f.gateway.cancel.assert_called_once();self.f.gateway.submit.assert_called_once()
        self.confirm(sale,1,'CANCELED');stop=self.quote('.79')[-1]
        self.assertEqual(stop['quantity'],1);self.assertEqual(D(stop['limit']),D('.79'))
        self.assertEqual(self.rows()[0]['exit_trigger'],'STOP')
    def test_cancel_fill_race_never_sells_twice(self):
        self.quote('1.10');sale=self.quote('1.05')[-1];self.confirm(sale,0,'WORKING');self.quote('.80');self.confirm(sale,2,'FILLED')
        self.quote('.79');self.f.gateway.submit.assert_called_once()
    def test_step_sale_follows_falling_bid_only_after_cancel_confirmation(self):
        self.quote('1.10');sale=self.quote('1.05')[-1];self.confirm(sale,0,'WORKING')
        self.quote('1.04');self.f.gateway.cancel.assert_called_once();self.f.gateway.submit.assert_called_once()
        self.confirm(sale,0,'CANCELED');replacement=self.quote('1.03')[-1]
        self.assertEqual(D(replacement['limit']),D('1.03'));self.assertEqual(replacement['quantity'],2)
    def test_manual_close_is_available_without_reaching_first_step(self):
        sale=self.f.service.close_manually(self.buy['id']);self.assertEqual(sale['instruction'],'SELL_TO_CLOSE')
        self.assertEqual(self.rows()[0]['exit_trigger'],'MANUAL')
    def test_external_manual_hold_keeps_quantity_protected(self):
        self.f.ledger.flag_external_close(journal.BINDING,self.buy['id'],['999']);self.quote('1.10')
        self.f.gateway.submit.assert_not_called()
    def test_stale_quote_cannot_create_a_step_sale(self):
        original=self.f.service.quote_contract
        def stale(symbol):
            c=original(symbol);return replace(c,snapshot=replace(c.snapshot,quote_timestamp=self.f.now-timedelta(seconds=4)))
        self.f.service.quote_contract=stale;self.quote('1.10');self.f.gateway.submit.assert_not_called()
    def test_unknown_increment_uses_observed_bid_limit(self):
        original=self.f.service.quote_contract
        self.f.service.quote_contract=lambda s:replace(original(s),price_increment=None)
        self.quote('1.15');sale=self.quote('1.05')[-1]
        self.assertEqual(sale['price_validation'],'OBSERVED_SCHWAB_QUOTE')
    def test_stop_is_preserved_before_profit_activation(self):
        sale=self.quote('.80')[-1];self.assertEqual(self.rows()[0]['exit_trigger'],'STOP');self.assertEqual(D(sale['limit']),D('.8'))
    def test_entry_and_sale_notices_name_step_mode(self):
        event=execution_event(journal.BINDING,self.rows()[0]);text=format_execution(event,self.rows())
        self.assertIn('Ganancia escalonada',text);self.assertNotIn('STEP10%',text)

class ActivationTests(TestCase):
    def test_step_rows_require_current_executor_revision(self):
        runtime=RealRuntimeProxy(journal.BINDING);runtime.status=Mock(return_value={'ready_to_arm':True,'worker':{}})
        self.assertTrue(runtime._rows_ready([{'target':'10'}]));self.assertFalse(runtime._rows_ready([{'target':'STEP10'}]))
        runtime.status.return_value['worker']['step_profit_revision']=1
        self.assertFalse(runtime._rows_ready([{'target':'STEP10'}]))
        runtime.status.return_value['worker']['step_profit_revision']=2
        self.assertFalse(runtime._rows_ready([{'target':'STEP10'}]))
        runtime.status.return_value['worker']['step_profit_revision']=3
        self.assertFalse(runtime._rows_ready([{'target':'STEP10'}]))
        runtime.status.return_value['worker']['step_profit_revision']=4
        self.assertFalse(runtime._rows_ready([{'target':'STEP10'}]))
        runtime.status.return_value['worker']['step_profit_revision']=5
        self.assertTrue(runtime._rows_ready([{'target':'STEP10'}]))
