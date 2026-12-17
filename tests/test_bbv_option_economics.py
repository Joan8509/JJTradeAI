import unittest
from scripts import study_bbv_option_economics as s


class OptionEconomicsTests(unittest.TestCase):
    def row(self, sec=0, bid=.36, ask=.40, phase='ENTRY_CANDIDATE', contract='C'):
        return dict(id=sec, observed_at=f'2026-12-01T14:30:{sec:02d}+00:00',
            quote_at=f'2026-12-01T14:30:{sec:02d}+00:00', phase=phase, symbol='X', contract=contract,
            payload=dict(signal_key='S', bid=bid, ask=ask, bid_size=1, ask_size=1, feed='opra',
                         option_type='CALL', underlying_price=100, strike=101, expiration='2026-12-02'))

    def test_ask_bid_cost_and_required_advance(self):
        r = s.economics('.36', '.40')
        self.assertAlmostEqual(r['immediate_loss_pct'], 10)
        self.assertAlmostEqual(r['bid_growth_for_10_pct'], 22.2222222222)
        self.assertEqual(r['target_bid_unrounded'], .44)

    def test_invalid_markets(self):
        for bid, ask in [(0, 1), (2, 1), ('NaN', 1), (1, 'Infinity')]:
            with self.assertRaises(ValueError): s.economics(bid, ask)

    def test_quote_freshness_future_and_size(self):
        r = self.row(4)
        r['quote_at'] = '2026-12-01T14:30:00+00:00'
        self.assertIsNone(s.normalize(r))
        r = self.row(); r['quote_at'] = '2026-12-01T14:30:01+00:00'
        self.assertIsNone(s.normalize(r))
        r = self.row(); r['payload']['bid_size'] = 0
        self.assertIsNone(s.normalize(r))
        self.assertIsNotNone(s.normalize(self.row(3)))

    def test_retries_not_independent_trades_and_no_rejected_trials(self):
        rows = [self.row(), self.row(1), self.row(2, phase='ENTRY_REJECTED', contract='D')]
        self.assertEqual(len(s.first_candidates([s.normalize(r) for r in rows])), 1)

    def test_gap_before_crossing_is_unknown(self):
        entry = s.normalize(self.row())
        path = [s.normalize(self.row(4, bid=.45, ask=.46))]
        self.assertEqual(s.observed_path(entry, path)['state'], 'UNKNOWN_GAP')

    def test_ordered_observed_target_and_stop(self):
        entry = s.normalize(self.row())
        path = [s.normalize(self.row(1, bid=.44, ask=.45)),
                s.normalize(self.row(2, bid=.30, ask=.31))]
        self.assertEqual(s.observed_path(entry, path)['state'], 'OBSERVED_TARGET_FIRST')
        path.reverse(); path[1]['observed'], path[0]['observed'] = path[0]['observed'], path[1]['observed']
        self.assertEqual(s.observed_path(entry, path)['state'], 'OBSERVED_STOP_FIRST')

    def test_censored_end_and_ask_reference_not_last(self):
        entry = s.normalize(self.row())
        path = [s.normalize(self.row(1, bid=.43, ask=.50))]
        self.assertEqual(s.observed_path(entry, path)['state'], 'UNKNOWN_END')
        self.assertEqual(s.observed_path(entry, path, horizon=2)['state'], 'OBSERVED_NEITHER')

    def test_naive_timestamp_rejected(self):
        with self.assertRaises(ValueError): s.stamp('2026-12-01T09:30:00')

    def test_current_thresholds_and_missing_outcome_are_not_successes(self):
        def event(width, exposure):
            return dict(prior_width_pct=width, exposure_pct=exposure,
                        opening_exempt=True, future={'15': {'available': False}})
        result = s.underlying_segments([event(.75, 5), event(.749, 1), event(1, 5.001)])
        self.assertEqual(result['CURRENT'], dict(total=1, complete=0, unknown=1, outcomes={}))

    def test_study_does_not_claim_trades_from_rejected_quotes(self):
        result = s.study([self.row(phase='ENTRY_REJECTED')], [])
        self.assertFalse(result['activation'])
        self.assertEqual(result['candidates']['n'], 0)
        self.assertEqual(result['path_counts'], {})


if __name__ == '__main__': unittest.main()
