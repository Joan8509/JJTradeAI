"""Authorized >2.5 -> gross zero, +10 -> five; executable Bid paths."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase
from real_step_profit import advance
from real_order_ledger import RealOrderLedger
from tests import test_real_order_ledger as journal
from tests import test_real_step_profit as steps


class BreakevenTests(TestCase):
    def sequence(self,prices,initial=None):
        state=initial;outputs=[]
        for i,bid in enumerate(prices):
            state,reason=advance(state,cost='1',bid=bid,increment='.01',
                quote_at=(journal.NOW+timedelta(seconds=i+10)).isoformat())
            outputs.append((deepcopy(state),reason))
        return outputs

    def test_eight_four_fifteen_keeps_running_then_five_closes(self):
        rows=self.sequence(['1.08','1.04','1.15','1.05'])
        self.assertEqual([s['floor_pct'] for s,r in rows],[0,0,10,10])
        self.assertEqual([r for s,r in rows],[None,None,None,'STEP'])
        self.assertEqual(Decimal(rows[0][0]['floor_bid']),Decimal('1'))

    def test_zero_is_unarmed_until_strictly_more_than_two_point_five(self):
        rows=self.sequence(['1','1.025','1','1.03','1.00'])
        self.assertTrue(all(s['floor_bid'] is None for s,r in rows[:3]))
        self.assertEqual([r for s,r in rows],[None,None,None,None,'STEP'])

    def test_early_protection_survives_restart_before_five_percent(self):
        f=steps.ExecutionTests();f.setUp();self.addCleanup(f.doCleanups)
        f.quote('1.03');f.f.gateway.submit.assert_not_called()
        f.f.service.ledger=RealOrderLedger(lambda:f.f.vault,lambda:f.f.now)
        sale=f.quote('1.00')[-1]
        self.assertEqual(Decimal(sale['limit']),Decimal('1'))
        f.f.gateway.submit.assert_called_once()

    def test_old_unarmed_peak_does_not_arm_retroactively(self):
        state=self.sequence(['1'])[0][0]
        state.update(revision=3,peak_bid='1.04')
        state,reason=advance(state,cost='1',bid='1.01',increment='.01',
            quote_at=(journal.NOW+timedelta(seconds=30)).isoformat())
        self.assertIsNone(state['floor_bid']);self.assertIsNone(reason)

    def test_coarse_grid_flat_peak_does_not_sell_at_rounded_ten(self):
        state=None
        for i,bid in enumerate(('.11','.11','.10')):
            state,reason=advance(state,cost='.10',bid=bid,increment='.01',
                quote_at=(journal.NOW+timedelta(seconds=i)).isoformat())
            self.assertEqual(reason,'STEP' if i==2 else None)

    def test_fractional_average_cost_and_rounded_zero_wait_for_retracement(self):
        state=None
        for i,bid in enumerate(('.11','.11','.10')):
            state,reason=advance(state,cost='.104',bid=bid,increment='.01',
                quote_at=(journal.NOW+timedelta(seconds=i)).isoformat())
            self.assertEqual(reason,'STEP' if i==2 else None)

    def test_existing_revision_two_floor_is_never_lowered(self):
        state=self.sequence(['1.08'])[0][0]
        state.update(revision=2,floor_pct=5,floor_bid='1.05')
        state,reason=self.sequence(['1.04'],state)[0]
        # A fresh later quote preserves and triggers the old protected floor.
        state,reason=advance(state,cost='1',bid='1.04',increment='.01',
            quote_at=(journal.NOW+timedelta(seconds=30)).isoformat())
        self.assertEqual(state['floor_pct'],5);self.assertEqual(reason,'STEP')

    def test_restart_and_audit_preserve_armed_zero(self):
        f=steps.ExecutionTests();f.setUp();self.addCleanup(f.doCleanups)
        f.quote('1.08')
        events=f.f.vault.data['events']
        self.assertTrue(any(e.get('request')==f.buy['id'] and e.get('step_floor_pct')==0 for e in events))
        f.f.service.ledger=RealOrderLedger(lambda:f.f.vault,lambda:f.f.now)
        self.assertEqual(f.quote('1.04'),[])
        sale=f.quote('1.00')[-1]
        self.assertEqual(Decimal(sale['limit']),Decimal('1'));f.f.gateway.submit.assert_called_once()
