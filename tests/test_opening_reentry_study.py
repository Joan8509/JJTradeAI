import unittest,random,math
from scripts.study_opening_reentry import bands,dynamic_interval,classify,outcome,wilson

class OpeningReentryStudyTests(unittest.TestCase):
    def test_dynamic_interval_matches_direct_bb20_including_prices_on_each_side(self):
        rng=random.Random(491)
        for _ in range(100):
            prior=[rng.uniform(90,110) for _ in range(19)];upper,lower=dynamic_interval(prior)
            for p,inside in ((lower-.001,False),(lower+.001,True),((lower+upper)/2,True),(upper-.001,True),(upper+.001,False)):
                u,l=bands(prior+[p]);self.assertEqual(l<=p<=u,inside)

    def test_only_opening_is_used_to_qualify_no_future_candle_close(self):
        prior=[100+(.5 if i%2 else -.5) for i in range(20)]
        g=classify(prior,104)
        self.assertTrue(g['primary']);self.assertEqual(g['side'],'UPPER')
        self.assertIsNone(classify(prior,100))
        lower=classify(prior,96);self.assertTrue(lower['primary']);self.assertEqual(lower['side'],'LOWER')

    def test_inside_after_recalculation_is_sensitivity_not_primary(self):
        prior=[100]*19+[110]
        pu,_=bands(prior)
        # Last close is discarded by dynamic calculation only when oldest;
        # search reproducibly for a previous-only case rather than fabricate it.
        rng=random.Random(92);found=None
        for _ in range(2000):
            prior=[rng.uniform(99,101) for _ in range(20)]
            pu,_=bands(prior);opening=pu+.001;g=classify(prior,opening)
            if g and not g['initial_outside']:found=g;break
        self.assertIsNotNone(found);self.assertFalse(found['primary'])

    def test_missing_minute_is_unavailable_not_loss(self):
        prior=[100+(.5 if i%2 else -.5) for i in range(20)];g=classify(prior,104);g['_prior19']=prior[1:]
        self.assertEqual(outcome([None],104,g,1),{'available':False})

    def test_intraminute_touch_differs_from_close(self):
        prior=[100+(.5 if i%2 else -.5) for i in range(20)];g=classify(prior,104);g['_prior19']=prior[1:]
        r=outcome([['t',104,106,100,105,5]],104,g,1)
        self.assertTrue(r['dynamic_return']);self.assertFalse(r['close_inside_dynamic'])
        self.assertLess(r['counter_gap_close_pct'],0);self.assertGreater(r['mae_pct'],0)

    def test_horizon_uses_only_supplied_minutes(self):
        prior=[100+(.5 if i%2 else -.5) for i in range(20)];g=classify(prior,104);g['_prior19']=prior[1:]
        first=['t',104,105,103,104,5];second=['t',104,104,100,100,5]
        self.assertFalse(outcome([first],104,g,1)['dynamic_return'])
        self.assertTrue(outcome([first,second],104,g,2)['dynamic_return'])

    def test_wilson_keeps_sampling_uncertainty_and_empty_unknown(self):
        self.assertIsNone(wilson(0,0));lo,hi=wilson(10,10)
        self.assertLess(lo,100);self.assertAlmostEqual(hi,100)

if __name__=='__main__':unittest.main()
