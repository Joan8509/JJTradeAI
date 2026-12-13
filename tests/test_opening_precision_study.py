from copy import deepcopy
from unittest import TestCase
from scripts.study_opening_precision import first_breakout, qualifies, first_daily, variants, BASE, append_frozen_minutes


def setup():
    rows={i*60:[i*60,100,101,99,100.5,100] for i in range(60)}
    rows[300]=[300,100.5,102.1,100.4,102,100]
    rows[360]=[360,101,101.2,100.9,101.1,100]
    return rows


class OpeningPrecisionStudyTests(TestCase):
    def test_causal_first_confirmation_and_formation_volume(self):
        f,q=first_breakout(setup(),0,5,[400]*20)
        self.assertEqual(f['at'],360);self.assertEqual(f['minutes'],6)
        self.assertEqual(f['sign'],1);self.assertEqual(f['rvol'],1.25)
        self.assertEqual(f['extension'],.5);self.assertTrue(q['history_complete'])

    def test_entry_minute_and_future_cannot_change_features(self):
        m=setup();before=first_breakout(m,0,5,[400]*20)[0]
        m[360]=[360,300,500,200,400,999999]
        for at in list(m):
            if at>360:del m[at]
        self.assertEqual(before,first_breakout(m,0,5,[400]*20)[0])

    def test_too_far_first_is_never_replaced_by_later_near_breakout(self):
        f,_=first_breakout(setup(),0,5,[400]*20)
        self.assertFalse(qualifies(f,1,.25,60))
        self.assertTrue(qualifies(f,1,.5,60))
        self.assertEqual(f['at'],360)

    def test_missing_prefix_minute_stops_clock_not_compressed(self):
        m=setup();del m[240]
        f,q=first_breakout(m,0,5,[400]*20)
        self.assertIsNone(f);self.assertEqual(q['prefix_minutes'],4)
        m=setup();del m[300]
        self.assertIsNone(first_breakout(m,0,5,[400]*20)[0])

    def test_exact_twenty_references_no_missing_or_zero_replacement(self):
        for history in ([400]*19,[400]*21,[400]*19+[None],[400]*19+[0]):
            f,q=first_breakout(setup(),0,5,history)
            self.assertFalse(q['history_complete']);self.assertIsNone(f['rvol'])
            self.assertFalse(qualifies(f,1,.5,60))

    def test_put_reflection_preserves_relative_volume_and_distance(self):
        m=setup();f,_=first_breakout(m,0,5,[400]*20)
        mirror={t:[r[0],200-r[1],200-r[3],200-r[2],200-r[4],r[5]] for t,r in m.items()}
        g,_=first_breakout(mirror,0,5,[400]*20)
        self.assertEqual(g['sign'],-1);self.assertEqual(g['rvol'],f['rvol'])
        self.assertEqual(g['at'],f['at']);self.assertEqual(g['extension'],f['extension'])

    def test_doji_initial_formation_cannot_define_a_direction(self):
        m=setup();m[240][4]=100
        f,q=first_breakout(m,0,5,[400]*20)
        self.assertIsNone(f);self.assertEqual(q['state'],'NO_DIRECTION')

    def test_window_inclusive_boundary_and_filters(self):
        f,_=first_breakout(setup(),0,5,[400]*20)
        f.update(minutes=30,extension=.25,rvol=1.5)
        self.assertTrue(qualifies(f,1.5,.25,30))
        f['minutes']=31;self.assertFalse(qualifies(f,1.5,.25,30))
        f.update(minutes=30,opening_body=.59,vwap_aligned=False)
        self.assertFalse(qualifies(f,1.5,.25,30,'BODY60'))
        self.assertFalse(qualifies(f,1.5,.25,30,'VWAP'))

    def test_first_daily_does_not_choose_later_known_winner(self):
        rows=[dict(day='d',at=2,symbol='ZZ',future='WIN'),dict(day='d',at=1,symbol='QQ',future='UNKNOWN'),
              dict(day='d',at=1,symbol='AA',future='LOSS')]
        self.assertEqual(first_daily(rows),[rows[2]])

    def test_grid_is_unique_and_contains_unchanged_base(self):
        names=[r[0] for r in variants()]
        self.assertEqual(len(names),56);self.assertEqual(len(set(names)),56)
        self.assertIn(BASE,names)

    def test_append_never_rewrites_old_history_and_excludes_future_minute(self):
        def row(at,price=100):return dict(timestamp=at,open=price,high=price,low=price,close=price,volume=100)
        old={1:['old',100,100,100,100,10]}
        rows=[row('2026-12-02T14:30:00+00:00',999),row('2026-12-03T14:30:00+00:00'),row('2026-12-03T14:31:00+00:00')]
        result=append_frozen_minutes(old,rows,'2026-12-02','2026-12-03T14:31:00+00:00')
        self.assertEqual(len(result),2);self.assertEqual(result[1],old[1]);self.assertEqual(len(old),1)

    def test_append_conflicting_duplicate_and_invalid_ohlc_rejected(self):
        row=dict(timestamp='2026-12-03T14:30:00+00:00',open=100,high=101,low=99,close=100,volume=100)
        other=dict(row,close=100.5)
        with self.assertRaisesRegex(ValueError,'APPEND_CONFLICT'):
            append_frozen_minutes({},[row,other],'2026-12-02','2026-12-04T00:00:00+00:00')
        with self.assertRaisesRegex(ValueError,'APPEND_BAR_INVALID'):
            append_frozen_minutes({},[dict(row,high=98)],'2026-12-02','2026-12-04T00:00:00+00:00')
