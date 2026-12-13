"""Causality, selection and denominator regressions for offline research."""
from copy import deepcopy
from unittest import TestCase
from scripts.study_opening_application import (causal_features,opening_range,passes,first_daily,summary,temporal_choice)
from scripts.study_complementary_entries import evaluate


def bar(o=100,h=100.5,l=99.5,c=100.2,v=10):return ['unused',o,h,l,c,v]
def setup():
    minutes={i*60:bar() for i in range(36)}
    minutes[300]=bar(100.4,100.8,100.3,100.7,20)
    e=dict(at=360,sign=1,rvol=2)
    return minutes,e


class OpeningApplicationTests(TestCase):
    def test_features_never_read_entry_minute_or_future(self):
        m,e=setup();a=causal_features(m,e,0,[1]*20)
        m[360]=bar(500,600,300,550,99999);m[1200]=bar(900,1000,800,950)
        self.assertEqual(a,causal_features(m,e,0,[1]*20))

    def test_features_unchanged_when_only_future_is_absent(self):
        m,e=setup();self.assertEqual(causal_features(m,e,0,[1]*20),causal_features({t:r for t,r in m.items() if t<360},e,0,[1]*20))

    def test_missing_formation_minute_is_never_skipped(self):
        m,e=setup();del m[180]
        with self.assertRaisesRegex(ValueError,'FORMATION_MINUTE_MISSING'):causal_features(m,e,0,[1]*20)

    def test_confirmed_clock_must_follow_opening_and_be_minute_aligned(self):
        m,e=setup()
        for at in (300,301):
            with self.subTest(at=at),self.assertRaisesRegex(ValueError,'FORMATION_CLOCK_INVALID'):causal_features(m,dict(e,at=at),0,[1]*20)

    def test_opening_range_requires_all_five_and_positive_width(self):
        self.assertIsNone(opening_range([bar()]*4));self.assertIsNone(opening_range([None]+[bar()]*4))
        self.assertIsNone(opening_range([bar(h=100,l=100,c=100)]*5))

    def test_range_baseline_does_not_bridge_unknown_calendar_day(self):
        m,e=setup()
        for prior in ([1]*19,[1]*19+[None],[1]*19+[0]):
            f=causal_features(m,e,0,prior);self.assertIsNone(f['range_ratio']);self.assertFalse(passes('NORMAL_RANGE',f))

    def test_known_volume_ratio_and_extension(self):
        m,e=setup();f=causal_features(m,e,0,[1]*20)
        self.assertEqual(f['breakout_volume_ratio'],2);self.assertAlmostEqual(f['extension_width'],.2)
        self.assertTrue(passes('EARLY_NEAR',f))

    def test_zero_prior_volume_is_unknown_not_infinite_activity(self):
        m,e=setup()
        for at in range(0,300,60):m[at][-1]=0
        f=causal_features(m,e,0,[1]*20)
        self.assertIsNone(f['breakout_volume_ratio']);self.assertFalse(passes('BREAKOUT_VOLUME',f))

    def test_direction_reflection_preserves_shape_rules(self):
        m,e=setup();mirror={t:[r[0],200-r[1],200-r[3],200-r[2],200-r[4],r[5]] for t,r in m.items()}
        left=causal_features(m,e,0,[1]*20);right=causal_features(mirror,dict(e,sign=-1),0,[1]*20)
        for name in ('opening_body_ratio','opening_close_location','extension_width','breakout_body_ratio','vwap_aligned'):
            self.assertAlmostEqual(left[name],right[name])

    def test_rank_highest_known_activity_only_within_same_first_minute(self):
        a=dict(day='D',at=1,symbol='Z',features=dict(rvol=2),future30='WIN')
        b=dict(day='D',at=1,symbol='A',features=dict(rvol=1.5),future30='LOSS')
        c=dict(day='D',at=2,symbol='C',features=dict(rvol=100),future30='WIN')
        self.assertEqual(first_daily([c,a,b],'RVOL'),[a]);self.assertEqual(first_daily([c,a,b],'ALPHABETIC'),[b])
        a['future30']='LOSS';b['future30']='WIN';self.assertEqual(first_daily([c,a,b],'RVOL'),[a])

    def test_tie_order_is_stable_without_reading_future(self):
        a=dict(day='D',at=1,symbol='Z',features=dict(rvol=2))
        b=dict(day='D',at=1,symbol='A',features=dict(rvol=2))
        self.assertEqual(first_daily([a,b],'RVOL'),[b])

    def test_ambiguity_charged_as_stop_and_unknown_denominator_preserved(self):
        p=evaluate({0:bar(h=101,l=99)},0,1,60,1)
        rows=[dict(day='A',future30=p),dict(day='B',future30=dict(available=False))]
        s=summary(rows,bootstrap=0)
        self.assertEqual((s['complete'],s['unknown']),(1,1));self.assertEqual(s['outcomes'],{'SAME_MINUTE_AMBIGUOUS':1})
        self.assertEqual(s['mean_gross_underlying_pct'],-.25)
        self.assertAlmostEqual(s['mean_after_roundtrip_cost']['4'],-.29)

    def test_empty_paths_have_no_fabricated_percentage(self):
        s=summary([],bootstrap=0)
        self.assertIsNone(s['target_first_pct']);self.assertIsNone(s['mean_gross_underlying_pct'])
        self.assertIsNone(s['net4bp_date_bootstrap95'])

    def test_recent_returns_cannot_change_training_choice(self):
        def row(train,recent):return dict(early=dict(complete=20,dates=10,mean_after_roundtrip_cost={'4':train}),recent=recent)
        p={'A':row(.1,-100),'B':row(.05,100)}
        self.assertEqual(temporal_choice(p)['chosen_on_early_only'],'A')
        p['A']['recent']=999;p['B']['recent']=-999
        self.assertEqual(temporal_choice(p)['chosen_on_early_only'],'A')

    def test_temporal_choice_requires_minimum_training_support(self):
        p={'A':dict(early=dict(complete=19,dates=10,mean_after_roundtrip_cost={'4':999}),recent={})}
        self.assertEqual(temporal_choice(p),dict(state='INSUFFICIENT_EARLY_SAMPLE'))

    def test_unknown_variant_or_ranking_never_defaults_to_permission(self):
        with self.assertRaisesRegex(ValueError,'VARIANT_NOT_DEFINED'):passes('new',{})
        with self.assertRaisesRegex(ValueError,'RANKING_NOT_DEFINED'):first_daily([],'future_profit')
