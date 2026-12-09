"""Bounded two-date quote transport and one-attempt reuse, no live I/O."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase

from tests import test_real_entry_quote_batch as batches
from tests import test_real_next_expiration as expiry_tests


class TwoExpiryQuoteTests(TestCase):
    def market_fixture(self):
        h=batches.RealEntryQuoteBatchTests();h.setUp();self.addCleanup(h.doCleanups)
        first=h.full.chain.contracts[0];day=h.full.expirations[0];later=day+timedelta(days=3)
        code='AMZN  '+later.strftime('%y%m%d')+'C'+first.snapshot.symbol[-8:]
        second=replace(first,snapshot=replace(first.snapshot,symbol=code,expiration=later))
        h.data.entry_catalog_recovery=True;h.data.entry_two_expiry_batches=True
        h.data.cache[('AMZN','CALL')]=replace(h.full,expirations=(day,later),
            chain=replace(h.full.chain,contracts=(first,second)),
            strike_inventory=((day,first.snapshot.strike),(later,second.snapshot.strike)))
        payload=deepcopy(h.payload[h.code]);payload['symbol']=code
        payload['reference'].update(expirationYear=later.year,expirationMonth=later.month,expirationDay=later.day)
        h.payload[code]=payload
        return h,day,later,code

    def opportunity_fixture(self,*,primary_valid=False):
        harness=expiry_tests.NextExpirationTests();self.addCleanup(harness.doCleanups)
        provider,f,capital,market,first,second,third=harness.fixture(primary_valid=primary_valid)
        provider.reuse_expiration_response=True
        market=replace(market,quoted_expirations=market.expirations[:2])
        provider.market.get_catalog_chain.return_value=market
        return provider,f,capital,market,first,second,third

    def test_one_quote_get_contains_both_dates_and_preserves_inventory(self):
        h,day,later,code=self.market_fixture()
        result=h.data.get_catalog_chain('AMZN','CALL',h.at)
        h.client.quotes.assert_called_once_with(['AMZN',h.code,code],h.at)
        h.client.chain.assert_not_called()
        self.assertEqual(result.quoted_expirations,(day,later))
        self.assertEqual({c.snapshot.expiration for c in result.chain.contracts},{day,later})
        self.assertEqual(result.strike_inventory,h.data.cache[('AMZN','CALL')].strike_inventory)
        self.assertIs(h.data.catalog_cache[('AMZN','CALL',later)],result)

    def test_default_mode_refreshes_only_primary_and_does_not_claim_secondary_quotes(self):
        h,day,later,code=self.market_fixture();h.data.entry_two_expiry_batches=False
        result=h.data.get_catalog_chain('AMZN','CALL',h.at)
        h.client.quotes.assert_called_once_with(['AMZN',h.code],h.at)
        self.assertEqual(result.quoted_expirations,(day,))
        self.assertNotIn(('AMZN','CALL',later),h.data.catalog_cache)

    def test_missing_secondary_inventory_does_not_truncate_or_fake_a_combined_batch(self):
        h,day,later,code=self.market_fixture();old=h.data.cache[('AMZN','CALL')]
        h.data.cache[('AMZN','CALL')]=replace(old,strike_inventory=old.strike_inventory+((later,101.),))
        result=h.data.get_catalog_chain('AMZN','CALL',h.at)
        h.client.quotes.assert_called_once_with(['AMZN',h.code],h.at)
        self.assertEqual(result.quoted_expirations,(day,))

    def test_batch_limit_uses_original_primary_path_without_truncating_the_next_date(self):
        h,day,later,code=self.market_fixture();old=h.data.cache[('AMZN','CALL')]
        extra=tuple(replace(old.chain.contracts[-1],snapshot=replace(old.chain.contracts[-1].snapshot,
            strike=101.+i,symbol='AMZN  '+later.strftime('%y%m%d')+f'C{(101+i)*1000:08d}')) for i in range(48))
        contracts=old.chain.contracts+extra
        h.data.cache[('AMZN','CALL')]=replace(old,chain=replace(old.chain,contracts=contracts),
            strike_inventory=tuple((c.snapshot.expiration,c.snapshot.strike) for c in contracts))
        result=h.data.get_catalog_chain('AMZN','CALL',h.at)
        h.client.quotes.assert_called_once_with(['AMZN',h.code],h.at)
        self.assertEqual(result.quoted_expirations,(day,))

    def test_invalid_secondary_identity_never_retains_old_secondary_prices(self):
        h,day,later,code=self.market_fixture();h.payload[code]['reference']['deliverables']='PRIVATE_ADJUSTED'
        result=h.data.get_catalog_chain('AMZN','CALL',h.at)
        self.assertEqual([c.snapshot.symbol for c in result.chain.contracts],[h.code])
        self.assertEqual(result.quoted_expirations,(day,later))  # Actual requested dates, not guaranteed valid quotes.

    def test_paired_put_quotes_keep_put_identity_and_both_dates(self):
        h,day,later,code=self.market_fixture();old=h.data.cache[('AMZN','CALL')]
        contracts=[];codes=[]
        for c in old.chain.contracts:
            name=c.snapshot.symbol[:-9]+'P'+c.snapshot.symbol[-8:];codes.append(name)
            contracts.append(replace(c,snapshot=replace(c.snapshot,symbol=name,option_type='PUT')))
            p=deepcopy(h.payload[c.snapshot.symbol]);p['symbol']=name;p['reference']['contractType']='P';h.payload[name]=p
        h.data.cache[('AMZN','PUT')]=replace(old,side='PUT',chain=replace(old.chain,contracts=tuple(contracts)))
        result=h.data.get_catalog_chain('AMZN','PUT',h.at)
        h.client.quotes.assert_called_once_with(['AMZN',*codes],h.at)
        self.assertEqual(result.quoted_expirations,(day,later))
        self.assertEqual({c.snapshot.option_type for c in result.chain.contracts},{'PUT'})

    def test_paired_rate_limit_keeps_shared_backoff_without_second_lookup(self):
        from schwab_connection import SchwabError
        from manual_trade_service import ManualDataError
        h,day,later,code=self.market_fixture()
        h.client.quotes.side_effect=SchwabError('RATE_LIMITED',http_status=429,retry_after_seconds=30)
        with self.assertRaisesRegex(ManualDataError,'RATE_LIMITED'):h.data.get_catalog_chain('AMZN','CALL',h.at)
        with self.assertRaisesRegex(ManualDataError,'MARKET_DATA_COOLDOWN'):
            h.data.get_catalog_chain('AMZN','CALL',h.at+timedelta(seconds=1),expiration=later,allow_next_expiration=True)
        h.client.quotes.assert_called_once();h.client.chain.assert_not_called()

    def test_same_response_handles_next_date_without_second_lookup_or_renewed_clock(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        result=provider(f.rows[0])
        self.assertEqual(result['draft'].contract,second.snapshot.symbol)
        self.assertEqual(result['first_signal_at'],f.h.f.now)
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()
        self.assertTrue(provider.attempt_status()[result['signal_key']]['contract_response_reused'])

    def test_primary_valid_still_wins_without_waiting_for_secondary(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture(primary_valid=True)
        self.assertEqual(provider(f.rows[0])['draft'].contract,first.snapshot.symbol)
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_unaffordable_primary_uses_covered_secondary_with_one_lookup_and_exact_quantity(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture(primary_valid=True)
        capital.funding_capacity.return_value=Decimal(str(second.snapshot.ask))*100*f.rows[0]['quantity']+Decimal('.01')
        result=provider(f.rows[0])
        self.assertEqual(result['draft'].contract,second.snapshot.symbol)
        self.assertEqual(result['draft'].quantity,f.rows[0]['quantity'])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_stale_secondary_quote_is_rejected_without_using_third_expiry(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        stale=replace(second,snapshot=replace(second.snapshot,quote_timestamp=f.h.f.now-timedelta(seconds=31)))
        provider.market.get_catalog_chain.return_value=replace(market,chain=replace(market.chain,contracts=(first,stale,third)))
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()

    def test_same_response_does_not_promote_the_sixth_otm_in_secondary_expiry(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        sixth=replace(second,snapshot=replace(second.snapshot,strike=110.,
            symbol=second.snapshot.symbol[:-8]+'00110000'))
        inventory=((first.snapshot.expiration,first.snapshot.strike),)+tuple(
            (second.snapshot.expiration,float(strike)) for strike in range(105,111))
        provider.market.get_catalog_chain.return_value=replace(market,strike_inventory=inventory,
            chain=replace(market.chain,contracts=(first,sixth,third)))
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()

    def test_broker_warning_stops_without_escaping_to_secondary(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture(primary_valid=True)
        capital.authorize.side_effect=ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
        with self.assertRaisesRegex(ValueError,'LIVE_PREVIEW_NOT_ACCEPTED'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_missing_response_coverage_requires_actual_next_lookup(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        provider.market.get_catalog_chain.return_value=replace(market,quoted_expirations=(market.expirations[0],))
        self.assertEqual(provider(f.rows[0])['draft'].contract,second.snapshot.symbol)
        self.assertEqual(provider.market.get_catalog_chain.call_count,2)

    def test_one_second_limit_is_rechecked_after_the_secondary_funding_read(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        mono=[0.];provider._monotonic=lambda:mono[0];calls=[]
        def funding():
            calls.append(True)
            if len(calls)>=2:mono[0]=2.
            return Decimal('100000')
        capital.funding_capacity.side_effect=funding
        self.assertEqual(provider(f.rows[0])['draft'].contract,second.snapshot.symbol)
        self.assertEqual(provider.market.get_catalog_chain.call_count,2)

    def test_funds_preview_failure_can_reuse_next_but_shares_two_preview_limit(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture(primary_valid=True)
        def authorize(draft,symbol):
            if draft.contract==first.snapshot.symbol:raise ValueError('LIVE_SETTLED_CASH_INSUFFICIENT')
        capital.authorize.side_effect=authorize
        self.assertEqual(provider(f.rows[0])['draft'].contract,second.snapshot.symbol)
        provider.market.get_catalog_chain.assert_called_once();self.assertEqual(capital.authorize.call_count,2)

    def test_expired_signal_stops_even_with_covered_secondary_quotes(self):
        provider,f,capital,market,first,second,third=self.opportunity_fixture()
        original=provider.reader._signal;calls=[]
        def signal(symbol):
            calls.append(True)
            if len(calls)>=3:raise ValueError('SIGNAL_ENTRY_WINDOW_EXPIRED')
            return original(symbol)
        provider.reader._signal=signal
        with self.assertRaisesRegex(ValueError,'SIGNAL_ENTRY_WINDOW_EXPIRED'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()
