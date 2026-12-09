"""Research causality/coverage/ordering, no live stores or broker clients."""
from copy import deepcopy
from unittest import TestCase
from scripts.study_complementary_entries import session_candidates,evaluate,collect,first_per_day,summarize


def bar(o=100,h=100.1,l=99.9,c=100,v=10):return ['unused',o,h,l,c,v]


def opening_case():
    rows={i*60:bar(100.6,100.7,100.55,100.65) for i in range(40)}
    for i in range(5):rows[i*60]=bar(100,100.5,99.5,100.2)
    rows[300]=bar(100.3,100.9,100.2,100.8)
    rows[360]=bar(100.4,100.9,100.4,100.7)
    return rows


def setups(rows,prior=()):return session_candidates(rows,0,2400,list(prior))[0]


class ComplementaryResearchTests(TestCase):
    def test_opening_range_is_known_only_after_five_complete_minutes(self):
        rows=opening_case();del rows[180]
        events,quality,volume=session_candidates(rows,0,2400,[])
        self.assertFalse(quality['opening_evaluable']);self.assertEqual(events,[]);self.assertIsNone(volume)

    def test_breakout_and_retest_are_distinct_later_confirmations(self):
        events=setups(opening_case());by={e['strategy']:e for e in events}
        self.assertEqual(by['ORB5']['confirmed_at'],360)
        self.assertEqual(by['ORB5_RETEST']['confirmed_at'],420)
        self.assertEqual(by['ORB5']['level'],100.5)

    def test_breakout_candle_itself_cannot_be_its_retest(self):
        rows=opening_case();rows[360]=bar(100.7,100.9,100.6,100.8)
        self.assertNotIn('ORB5_RETEST',[e['strategy'] for e in setups(rows)])

    def test_close_back_inside_invalidates_first_breakout_retest(self):
        rows=opening_case();rows[360]=bar(100.7,100.8,100.2,100.3)
        rows[420]=bar(100.4,100.9,100.4,100.7)
        self.assertNotIn('ORB5_RETEST',[e['strategy'] for e in setups(rows)])

    def test_missing_minute_never_allows_jump_to_later_signal(self):
        rows=opening_case();del rows[300]
        self.assertEqual(setups(rows),[])

    def test_doji_opening_has_no_directional_orb(self):
        rows=opening_case();rows[240][4]=100
        self.assertFalse(any(e['strategy'].startswith('ORB') for e in setups(rows)))

    def test_rvol_requires_twenty_complete_past_openings(self):
        self.assertIn('ORB5_RVOL',[e['strategy'] for e in setups(opening_case(),[10]*20)])
        for prior in ([10]*19,[10]*19+[None],[0]*20):
            self.assertNotIn('ORB5_RVOL',[e['strategy'] for e in setups(opening_case(),prior)])

    def test_future_prices_cannot_change_an_earlier_opening_signal(self):
        rows=opening_case();original=[e for e in setups(rows) if e['strategy']=='ORB5']
        rows[1200]=bar(300,400,200,350)
        self.assertEqual(original,[e for e in setups(rows) if e['strategy']=='ORB5'])

    def test_put_and_call_opening_logic_is_symmetric(self):
        rows=opening_case();reflected={t:[r[0],200-r[1],200-r[3],200-r[2],200-r[4],r[5]] for t,r in rows.items()}
        left=[(e['strategy'],e['confirmed_at'],e['sign']) for e in setups(rows) if e['strategy'].startswith('ORB')]
        right=[(e['strategy'],e['confirmed_at'],-e['sign']) for e in setups(reflected) if e['strategy'].startswith('ORB')]
        self.assertEqual(left,right)

    def test_vwap_uses_prior_known_level_and_completed_minute(self):
        rows={i*60:bar(100+i*.1,100+i*.1+.06,100+i*.1-.02,100+i*.1+.04) for i in range(20)}
        level=sum((r[2]+r[3]+r[4])/3 for r in rows.values())/20
        rows[1200]=bar(level-.1,level+.3,level-.2,level+.2)
        events=[e for e in setups(rows) if e['strategy']=='VWAP_PULLBACK']
        self.assertEqual(len(events),1);self.assertEqual(events[0]['confirmed_at'],1260)
        self.assertEqual(events[0]['sign'],1);self.assertAlmostEqual(events[0]['level'],level)
        rows[1260]=bar(400,500,300,450)
        self.assertEqual(events,[e for e in setups(rows) if e['strategy']=='VWAP_PULLBACK'])

    def test_future_path_missing_minute_is_unknown_even_after_early_target(self):
        result=evaluate({0:bar(h=101),120:bar()},0,1,600,3)
        self.assertEqual(result,dict(available=False,reason='MISSING_MINUTE'))

    def test_final_minute_can_end_at_close_but_not_cross_into_next_day(self):
        self.assertTrue(evaluate({0:bar()},0,1,60,1)['available'])
        self.assertEqual(collect({0:bar()},0,2,60),(None,'SESSION_END'))

    def test_entry_excludes_preconfirmation_extremes(self):
        result=evaluate({0:bar(h=150),60:bar(101,101.05,100.95,101)},60,1,120,1)
        self.assertLess(result['mfe_pct'],.1)

    def test_same_minute_ambiguity_is_not_a_win_and_is_costed_as_stop(self):
        result=evaluate({0:bar(h=101,l=99)},0,1,60,1)
        race=result['races']['0.1/0.2']
        self.assertEqual(race['state'],'SAME_MINUTE_AMBIGUOUS')
        self.assertEqual(race['conservative_return_pct'],-.2)

    def test_gap_stop_uses_observed_open_not_favorable_threshold(self):
        result=evaluate({0:bar(h=100.05,l=99.95),60:bar(99,99.1,98.9,99)},0,1,120,2)
        self.assertAlmostEqual(result['races']['0.1/0.2']['conservative_return_pct'],-1)

    def test_first_daily_signal_never_selected_using_outcome(self):
        events=[dict(day='D',at=2,symbol='A',profit=100),dict(day='D',at=1,symbol='Z',profit=90),dict(day='D',at=1,symbol='A',profit=-90)]
        self.assertEqual(first_per_day(events),[events[2]])

    def test_cost_sensitivity_and_unknown_paths_keep_denominators(self):
        path=evaluate({0:bar(h=100.11,l=99.99,c=100.1)},0,1,60,1)
        events=[dict(day='A',future={'30':deepcopy(path)}),dict(day='B',future={'30':dict(available=False)})]
        result=summarize(events,horizons=(30,))['horizons']['30']
        self.assertEqual((result['n'],result['missing']),(1,1))
        self.assertAlmostEqual(result['races']['0.1/0.2']['mean_after_cost_pct']['2'],.06)
