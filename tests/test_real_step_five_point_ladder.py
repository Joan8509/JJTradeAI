"""Authorized five-point ladder; exact boundaries, grids and persisted positions."""
from copy import deepcopy
from datetime import timedelta
from decimal import Decimal as D
from unittest import TestCase
from real_step_profit import advance,REVISION
from tests import test_real_order_ledger as journal
from tests import test_real_step_profit as steps

class FivePointLadderTests(TestCase):
    def step(self,state,bid,i=0,cost='1',tick=None):
        return advance(state,cost=cost,bid=bid,increment=tick,
            quote_at=(journal.NOW+timedelta(seconds=i)).isoformat())

    def test_every_boundary_and_just_below_it(self):
        for pct in range(10,1001,5):
            for tick in (None,'.01'):
                with self.subTest(pct=pct,tick=tick):
                    price=D(1)+D(pct)/100
                    s,r=self.step(None,price,tick=tick)
                    self.assertEqual(s['floor_pct'],pct-5);self.assertIsNone(r)
                    s,r=self.step(None,price-D('.0001'),tick=tick)
                    self.assertEqual(s['floor_pct'],max(0,pct-10))

    def test_sixteen_protects_ten_and_retrace_sells(self):
        s,r=self.step(None,'1.16');self.assertEqual(s['floor_pct'],10);self.assertIsNone(r)
        s,r=self.step(s,'1.11',1);self.assertIsNone(r)
        s,r=self.step(s,'1.10',2);self.assertEqual(r,'STEP')

    def test_two_point_five_initial_protection_is_unchanged(self):
        s,r=self.step(None,'1.025');self.assertIsNone(s['floor_bid'])
        s,r=self.step(s,'1.026',1);self.assertEqual(D(s['floor_bid']),D(1));self.assertEqual(s['floor_pct'],0)
        s,r=self.step(s,'1.00',2);self.assertEqual(r,'STEP')

    def test_observed_cheap_premium_path_closes_at_available_bid(self):
        s=None
        for i,(bid,floor,reason) in enumerate((('.31',0,None),('.32',0,None),('.35',5,None),
                                              ('.36',10,None),('.34',10,'STEP'))):
            s,r=self.step(s,bid,i,cost='.31');self.assertEqual(s['floor_pct'],floor);self.assertEqual(r,reason)
        self.assertEqual(D(s['floor_bid']),D('.341'))

    def test_old_stronger_floor_is_not_lowered_or_retro_raised(self):
        s,_=self.step(None,'1.15');s.update(revision=4,floor_pct=20,floor_bid='1.20',peak_bid='1.30')
        t,r=self.step(s,'1.21',1);self.assertEqual(t['revision'],REVISION)
        self.assertEqual(t['floor_pct'],20);self.assertIsNone(r)
        s.update(floor_pct=5,floor_bid='1.05',peak_bid='1.30')
        t,r=self.step(s,'1.11',1);self.assertEqual(t['floor_pct'],5);self.assertIsNone(r)
        for i in (-1,0):
            t,r=self.step(s,'1.40',i);self.assertEqual(t,s);self.assertIsNone(r)

    def test_coarse_grid_waits_for_retracement_and_no_input_mutation(self):
        s,_=self.step(None,'.11',cost='.10',tick='.01');old=deepcopy(s)
        t,r=self.step(s,'.11',1,cost='.10',tick='.01');self.assertIsNone(r);self.assertEqual(s,old)
        t,r=self.step(t,'.10',2,cost='.10',tick='.01');self.assertEqual(r,'STEP')

    def test_full_service_sells_once_at_ten_after_sixteen(self):
        f=steps.ExecutionTests();f.setUp();self.addCleanup(f.doCleanups)
        self.assertEqual(f.quote('1.16'),[])
        self.assertEqual(f.rows()[0]['step_profit']['floor_pct'],10)
        sale=f.quote('1.10')[-1]
        self.assertEqual(D(sale['limit']),D('1.10'));self.assertEqual(sale['instruction'],'SELL_TO_CLOSE')
        f.f.gateway.submit.assert_called_once()
