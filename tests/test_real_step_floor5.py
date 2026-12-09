"""Early 5% floor, old-state migration and exit races; synthetic transports only."""
from datetime import timedelta
from decimal import Decimal as D
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock
from real_step_profit import advance,REVISION
from real_order_ledger import RealOrderLedger
from tests import test_real_order_ledger as journal
from tests import test_real_step_profit as steps
from tests import test_real_execution_service as cycle


class EarlyFloorPolicyTests(TestCase):
    def step(self,previous,bid,i,*,cost='1',tick='.01'):
        return advance(previous,cost=cost,bid=bid,
            quote_at=(journal.NOW+timedelta(seconds=i)).isoformat(),increment=tick)

    def test_first_touch_is_not_armed_or_sold_and_one_tick_beyond_arms_five(self):
        s,r=self.step(None,'1.05',0);self.assertEqual(s['floor_pct'],0);self.assertIsNone(r)
        s,r=self.step(s,'1.06',1);self.assertEqual(s['floor_pct'],5);self.assertIsNone(r)
        self.assertEqual(D(s['floor_bid']),D('1.05'));self.assertEqual(s['revision'],REVISION)
        s,r=self.step(s,'1.05',2);self.assertEqual(r,'STEP');self.assertEqual(s['trigger_detail'],'RETRACE')

    def test_small_bounce_above_floor_keeps_running_until_actual_retracement(self):
        s,_=self.step(None,'1.08',0)
        for i,bid in enumerate(('1.07','1.06','1.09'),1):
            s,r=self.step(s,bid,i);self.assertIsNone(r);self.assertEqual(s['floor_pct'],5)
        s,r=self.step(s,'1.04',4);self.assertEqual(r,'STEP')

    def test_touching_five_then_falling_does_not_invent_a_higher_previous_bid(self):
        s,_=self.step(None,'1.05',0);s,r=self.step(s,'1.02',1)
        self.assertEqual(s['floor_pct'],0);self.assertIsNone(r)

    def test_fallback_ten_is_preserved_after_early_five_arms(self):
        s,_=self.step(None,'1.08',0);s,r=self.step(s,'1.10',1)
        self.assertEqual(r,'STEP');self.assertEqual(s['trigger_detail'],'FALLBACK10')

    def test_five_promotes_to_ten_twenty_and_thirty_and_never_lowers(self):
        s=None
        for i,(bid,floor) in enumerate((('1.08',5),('1.15',10),('1.25',20),('1.35',30))):
            s,r=self.step(s,bid,i);self.assertEqual(s['floor_pct'],floor);self.assertIsNone(r)
        s,r=self.step(s,'1.30',4);self.assertEqual(r,'STEP');self.assertEqual(s['floor_pct'],30)

    def test_small_premium_respects_upward_rounding_and_known_tick(self):
        s,r=self.step(None,'.43',0,cost='.40');self.assertEqual(s['floor_pct'],5);self.assertIsNone(r)
        s,r=self.step(s,'.42',1,cost='.40');self.assertEqual(r,'STEP');self.assertEqual(D(s['floor_bid']),D('.42'))
        s,r=self.step(None,'.49',0,cost='.46');self.assertEqual(s['floor_pct'],0);self.assertIsNone(r)
        s,r=self.step(s,'.50',1,cost='.46');self.assertEqual(s['floor_pct'],5);self.assertIsNone(r)
        s,r=self.step(s,'.49',2,cost='.46');self.assertEqual(r,'STEP')

    def test_unknown_increment_uses_strict_exact_percentage_without_invented_grid(self):
        s,r=self.step(None,'1.05',0,tick=None);self.assertEqual(s['floor_pct'],0)
        s,r=self.step(s,'1.0501',1,tick=None);self.assertEqual(s['floor_pct'],5);self.assertIsNone(r)
        s,r=self.step(s,'1.05',2,tick=None);self.assertEqual(r,'STEP')

    def test_older_or_duplicate_quote_cannot_arm_five_or_trigger_retrace(self):
        s,_=self.step(None,'1.08',2)
        for at in (1,2):
            t,r=self.step(s,'1.04',at);self.assertEqual(t,s);self.assertIsNone(r)

    def test_restart_migrates_old_revision_without_lowering_saved_floor(self):
        s,_=self.step(None,'1.35',0);s['revision']=1
        t,r=self.step(deepcopy(s),'1.34',1);self.assertEqual(t['floor_pct'],30)
        self.assertEqual(t['floor_bid'],s['floor_bid']);self.assertEqual(t['revision'],2);self.assertIsNone(r)
        t,r=self.step(t,'1.30',2);self.assertEqual(r,'STEP')

    def test_saved_old_peak_does_not_retroactively_arm_a_floor_at_a_later_touch(self):
        s,_=self.step(None,'1.04',0);s.update(revision=1,peak_bid='1.08')
        t,r=self.step(s,'1.05',1);self.assertEqual(t['floor_pct'],0);self.assertIsNone(r)

    def test_trigger_remains_latched_after_rebound(self):
        s,_=self.step(None,'1.08',0);s,_=self.step(s,'1.05',1)
        t,r=self.step(s,'1.25',2);self.assertEqual(r,'STEP');self.assertTrue(t['triggered'])


class EarlyFloorExecutionTests(TestCase):
    def setUp(self):
        self.f=steps.ExecutionTests();self.f.setUp()

    def test_early_retrace_sends_one_limit_at_current_bid_and_persists_reason(self):
        self.assertEqual(self.f.quote('1.08'),[])
        sale=self.f.quote('1.05')[-1]
        self.assertEqual(D(sale['limit']),D('1.05'));self.assertEqual(sale['instruction'],'SELL_TO_CLOSE')
        self.assertEqual(self.f.rows()[0]['exit_trigger'],'STEP');self.f.f.gateway.submit.assert_called_once()

    def test_restart_recovers_persisted_five_without_new_buy_or_reset(self):
        self.f.quote('1.08');self.f.f.service._drafts={}
        self.f.f.service.ledger=RealOrderLedger(lambda:self.f.f.vault,lambda:self.f.f.now)
        self.assertEqual(self.f.rows()[0]['step_profit']['floor_pct'],5)
        sale=self.f.quote('1.05')[-1];self.assertEqual(D(sale['limit']),D('1.05'))
        self.f.f.gateway.submit.assert_called_once()

    def test_stop_twenty_keeps_priority_if_quote_jumps_below_both_levels(self):
        self.f.quote('1.08');sale=self.f.quote('.79')[-1]
        self.assertEqual(self.f.rows()[0]['exit_trigger'],'STOP');self.assertEqual(D(sale['limit']),D('.79'))
        self.f.f.gateway.submit.assert_called_once()

    def test_partial_early_sale_replaces_only_remainder_after_confirmed_cancel(self):
        self.f.quote('1.08');sale=self.f.quote('1.05')[-1];self.f.confirm(sale,1,'WORKING')
        self.f.quote('1.04');self.f.f.gateway.cancel.assert_called_once();self.f.f.gateway.submit.assert_called_once()
        self.f.confirm(sale,1,'CANCELED');remaining=self.f.quote('1.03')[-1]
        self.assertEqual(remaining['quantity'],1);self.assertEqual(D(remaining['limit']),D('1.03'))

    def test_uncertain_early_sale_never_posts_twice(self):
        self.f.quote('1.08');self.f.f.gateway.submit.side_effect=TimeoutError('SYNTHETIC')
        self.f.quote('1.05');self.f.quote('1.04');self.f.quote('1.06')
        self.f.f.gateway.submit.assert_called_once();self.assertEqual(self.f.rows()[-1]['state'],'UNCERTAIN')

    def test_manual_hold_prevents_early_floor_from_overselling(self):
        self.f.quote('1.08');self.f.f.ledger.flag_external_close(journal.BINDING,self.f.buy['id'],['999'])
        self.f.quote('1.05');self.f.f.gateway.submit.assert_not_called()

    def test_entry_quantities_and_fixed_target_do_not_acquire_early_floor(self):
        f=cycle.RealExecutionCycleTests();f.setUp();buy=f.own(target='10')
        f.gateway.submit.reset_mock();f.bid='1.08';f.ask='1.10';f.service.monitor_positions()
        f.bid='1.05';f.ask='1.07';f.service.monitor_positions()
        row=next(r for r in f.ledger.requests(journal.BINDING) if r['id']==buy['id'])
        self.assertFalse(row.get('step_profit'));f.gateway.submit.assert_not_called()
