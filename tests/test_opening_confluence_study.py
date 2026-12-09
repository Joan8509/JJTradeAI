import unittest
from datetime import datetime,timedelta
from scripts.study_opening_confluence import periods,prior_closes,exposure,simultaneous_outcome

class OpeningConfluenceTests(unittest.TestCase):
    def test_hour_anchor_and_official_partial_close(self):
        cal=[('2026-11-30','2026-11-30T09:30:00-05:00','2026-11-30T16:00:00-05:00')]
        slots,_=periods(cal,'HOUR');self.assertEqual(len(slots),7)
        self.assertEqual(slots[0][1]-slots[0][0],3600);self.assertEqual(slots[-1][1]-slots[-1][0],1800)
        wall,_=periods(cal,'HOUR_CLOCK');self.assertEqual(wall[0][1]-wall[0][0],1800)
        self.assertEqual(wall[-1][1]-wall[-1][0],3600)

    def test_early_close_not_filled_to_normal_close(self):
        cal=[('2026-11-27','2026-11-27T09:30:00-05:00','2026-11-27T13:00:00-05:00')]
        slots,_=periods(cal,'HOUR');self.assertEqual(len(slots),4)
        self.assertEqual(slots[-1][1]-slots[-1][0],1800)
        self.assertEqual(datetime.fromtimestamp(slots[-1][1],datetime.fromisoformat(cal[0][1]).tzinfo).hour,13)

    def test_history_does_not_use_current_or_future_period(self):
        slots=[(i*60,(i+1)*60) for i in range(25)]
        minutes={i*60:['t',1,1,1,100+i,5] for i in range(25)}
        original=prior_closes(minutes,slots,20)
        self.assertEqual(original,list(range(100,120)))
        minutes[20*60][4]=99999
        self.assertEqual(prior_closes(minutes,slots,20),original)
        del minutes[60];self.assertIsNone(prior_closes(minutes,slots,20))

    def test_confluence_requires_same_side_and_initial_outside(self):
        refs=[100+(.5 if i%2 else -.5) for i in range(20)]
        self.assertTrue(exposure(refs,104,'UPPER')['strict'])
        self.assertFalse(exposure(refs,104,'LOWER')['strict'])
        self.assertFalse(exposure(refs,100,'UPPER')['strict'])

    def test_inside_each_at_different_prices_is_not_simultaneous_inside(self):
        geometry=[dict(dynamic_lower=90,dynamic_upper=92),dict(dynamic_lower=93,dynamic_upper=95),dict(dynamic_lower=91,dynamic_upper=96)]
        r=simultaneous_outcome([['t',96,97,90,91,5]],geometry)
        self.assertFalse(r['hit']);self.assertFalse(r['intersection_exists'])

    def test_return_to_15m_does_not_imply_return_to_all_three(self):
        geometry=[dict(dynamic_lower=90,dynamic_upper=100),dict(dynamic_lower=88,dynamic_upper=94),dict(dynamic_lower=85,dynamic_upper=92)]
        r=simultaneous_outcome([['t',104,105,98,99,5]],geometry)
        self.assertFalse(r['hit']);self.assertTrue(r['intersection_exists'])
        self.assertTrue(simultaneous_outcome([['t',104,105,91,99,5]],geometry)['hit'])

    def test_missing_forward_minute_is_unknown(self):
        self.assertEqual(simultaneous_outcome([None],[dict(dynamic_lower=90,dynamic_upper=100)]),dict(available=False))

if __name__=='__main__':unittest.main()
