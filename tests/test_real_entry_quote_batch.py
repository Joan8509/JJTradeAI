"""Synthetic complete-calendar fast path; no account, network or orders."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock

from manual_trade_service import ManualMarketData, ManualDataError, manual_candidates
from tests.test_manual_trade_service import NOW, payload_fixture, state_fixture
from tests.test_selected_option_quotes import SelectedQuoteTests


class RealEntryQuoteBatchTests(TestCase):
    def setUp(self):
        SelectedQuoteTests.setUp(self)
        self.client=Mock()
        self.client.full_chain.return_value=payload_fixture()
        self.client.chain.return_value=payload_fixture()
        self.client.quotes.return_value=self.payload
        self.data=ManualMarketData(self.client,direct_quotes=True,entry_quote_batches=True)
        self.full=self.data.get_chain('AMZN','CALL',NOW)
        self.at=NOW+timedelta(seconds=8)

    def test_one_quote_batch_replaces_chain_get_without_mutating_metadata(self):
        result=self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.client.quotes.assert_called_once_with(['AMZN',self.code],self.at)
        self.client.chain.assert_not_called()
        self.assertEqual(self.client.full_chain.call_count,1)
        self.assertIs(self.data.cache[('AMZN','CALL')],self.full)
        self.assertEqual(result.expirations,self.full.expirations)
        self.assertEqual(result.strike_inventory,self.full.strike_inventory)
        self.assertEqual(result.chain.contracts[0].snapshot.ask,2.01)
        self.assertEqual(result.chain.contracts[0].snapshot.quote_timestamp,NOW)
        self.assertIs(self.data.get_catalog_chain('AMZN','CALL',self.at+timedelta(seconds=1)),result)
        self.assertEqual(self.client.quotes.call_count,1)

    def test_stale_prices_remain_ineligible_and_are_never_restamped(self):
        self.at=NOW+timedelta(seconds=40)
        result=self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.assertEqual(manual_candidates(state_fixture(self.at),result,'AMZN','CALL',self.at)[2],())

    def test_all_invalid_quotes_block_instead_of_returning_old_chain(self):
        self.payload[self.code]['realtime']=False
        with self.assertRaises(ManualDataError):self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.assertFalse(self.data.catalog_cache)
        self.client.chain.assert_not_called()

    def test_one_invalid_contract_does_not_hide_a_valid_contract_or_return_old_quote(self):
        first=self.full.chain.contracts[0]
        bad=replace(first,snapshot=replace(first.snapshot,symbol='AMZN  261023C00101000',strike=101.))
        self.data.cache[('AMZN','CALL')]=replace(self.full,chain=replace(self.full.chain,contracts=(first,bad)))
        result=self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.assertEqual([c.snapshot.symbol for c in result.chain.contracts],[self.code])
        self.assertEqual(len(self.client.quotes.call_args.args[0]),3)

    def test_large_expiry_uses_existing_chain_without_truncating_strikes(self):
        c=self.full.chain.contracts[0]
        contracts=tuple(replace(c,snapshot=replace(c.snapshot,strike=100.+i,
            symbol=f'AMZN  261023C{(100+i)*1000:08}')) for i in range(50))
        self.data.cache[('AMZN','CALL')]=replace(self.full,chain=replace(self.full.chain,contracts=contracts))
        self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.client.chain.assert_called_once()
        self.client.quotes.assert_not_called()

    def test_expired_metadata_requires_full_calendar_and_no_quote_shortcut(self):
        self.data.get_catalog_chain('AMZN','CALL',NOW+timedelta(seconds=301))
        self.assertEqual(self.client.full_chain.call_count,2)
        self.client.quotes.assert_not_called()

    def test_default_simulation_path_unchanged(self):
        self.data.entry_quote_batches=False
        self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.client.chain.assert_called_once()
        self.client.quotes.assert_not_called()

    def test_explicit_next_expiry_refresh_preserves_complete_calendar(self):
        later=self.full.expirations[0]+timedelta(days=3)
        self.data.cache[('AMZN','CALL')]=replace(self.full,expirations=self.full.expirations+(later,))
        payload=payload_fixture()
        strikes=payload['callExpDateMap'].pop('2026-10-23:7')
        contract=strikes['100.0'][0]
        contract.update(symbol='AMZN  '+later.strftime('%y%m%d')+'C00100000',
            expirationDate=later.isoformat()+'T20:00:00Z')
        payload['callExpDateMap'][later.isoformat()+':10']=strikes
        self.client.chain.return_value=payload
        result=self.data.get_catalog_chain('AMZN','CALL',self.at,expiration=later,allow_next_expiration=True)
        self.client.chain.assert_called_once_with('AMZN','CALL',later,later,self.at)
        self.assertEqual(result.expirations,self.full.expirations+(later,))
        self.assertEqual(result.chain.contracts[0].snapshot.expiration,later)
        self.assertIs(self.data.catalog_cache[('AMZN','CALL',later)],result)

    def test_unapproved_or_third_expiry_is_rejected_before_http(self):
        first=self.full.expirations[0];second=first+timedelta(days=3);third=first+timedelta(days=7)
        self.data.cache[('AMZN','CALL')]=replace(self.full,expirations=(first,second,third))
        for expiry,enabled in ((second,False),(third,True)):
            with self.assertRaisesRegex(ValueError,'EXPIRATION_NOT_ALLOWED'):
                self.data.get_catalog_chain('AMZN','CALL',self.at,expiration=expiry,allow_next_expiration=enabled)
        self.client.chain.assert_not_called();self.client.quotes.assert_not_called()

    def test_real_negative_catalog_refreshes_after_one_second_without_waiting_five(self):
        self.data.entry_catalog_recovery=True
        self.payload[self.code]['quote'].update(bidPrice=2.97,askPrice=3.00)
        rejected=self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.assertEqual(manual_candidates(state_fixture(self.at),rejected,'AMZN','CALL',self.at)[2],())
        self.payload[self.code]['quote'].update(bidPrice=1.97,askPrice=2.00)
        later=self.at+timedelta(seconds=2)
        stamp=int(later.timestamp()*1000)
        self.payload[self.code]['quote']['quoteTime']=stamp
        self.payload['AMZN']['quote']['quoteTime']=stamp
        recovered=self.data.get_catalog_chain('AMZN','CALL',later)
        self.assertEqual(len(manual_candidates(state_fixture(later),recovered,'AMZN','CALL',later)[2]),1)
        self.assertEqual(self.client.quotes.call_count,2)
        self.assertEqual(self.client.full_chain.call_count,1)

    def test_real_refresh_recovers_contract_missing_from_initial_valid_quote_subset(self):
        self.data.entry_catalog_recovery=True
        payload=payload_fixture();strikes=payload['callExpDateMap']['2026-10-23:7']
        first=strikes['100.0'][0];first.update(bid=2.97,ask=3.00)
        missing=deepcopy(first)
        missing.update(symbol='AMZN  261023C00101000',strikePrice=101.,bid=0.,ask=2.00,bidSize=0)
        strikes['101.0']=[missing]
        self.client.full_chain.return_value=payload
        self.data.cache.clear();self.data.get_chain('AMZN','CALL',NOW)
        self.assertEqual(len(self.data.cache[('AMZN','CALL')].chain.contracts),1)
        fresh=deepcopy(payload);fresh['callExpDateMap']['2026-10-23:7']['101.0'][0].update(bid=1.97,bidSize=10)
        stamp=int(self.at.timestamp()*1000)
        fresh['underlying']['quoteTime']=stamp
        for items in fresh['callExpDateMap']['2026-10-23:7'].values():
            for item in items:item['quoteTimeInLong']=stamp
        self.client.chain.return_value=fresh
        result=self.data.get_catalog_chain('AMZN','CALL',self.at)
        eligible=manual_candidates(state_fixture(self.at),result,'AMZN','CALL',self.at)[2]
        self.assertEqual([c.snapshot.symbol for c in eligible],[missing['symbol']])
        self.client.chain.assert_called_once_with('AMZN','CALL',result.expirations[0],result.expirations[0],self.at)
        self.client.quotes.assert_not_called()
        self.assertEqual(len(result.strike_inventory),2)

    def test_recovery_does_not_promote_an_unquoted_sixth_otm_to_first(self):
        self.data.entry_catalog_recovery=True
        payload=payload_fixture();strikes=payload['callExpDateMap']['2026-10-23:7']
        template=deepcopy(strikes['100.0'][0]);strikes.clear()
        for strike in range(105,111):
            item=deepcopy(template);item.update(symbol=f'AMZN  261023C{strike*1000:08d}',strikePrice=float(strike),
                bid=0 if strike<110 else 1.97,ask=2.,bidSize=0 if strike<110 else 10)
            strikes[str(float(strike))]=[item]
        self.client.full_chain.return_value=payload;self.client.chain.return_value=payload
        self.data.cache.clear();self.data.get_chain('AMZN','CALL',NOW)
        result=self.data.get_catalog_chain('AMZN','CALL',self.at)
        self.assertEqual(manual_candidates(state_fixture(self.at),result,'AMZN','CALL',self.at)[2],())
        self.assertEqual(len(result.strike_inventory),6)
        self.client.chain.assert_called_once()

    def test_failure_retains_cooldown_without_second_http_or_stale_fallback(self):
        self.client.quotes.side_effect=TimeoutError()
        with self.assertRaises(ManualDataError):self.data.get_catalog_chain('AMZN','CALL',self.at)
        with self.assertRaisesRegex(ManualDataError,'MARKET_DATA_COOLDOWN'):
            self.data.get_catalog_chain('AMZN','CALL',self.at+timedelta(seconds=1))
        self.client.quotes.assert_called_once()
        self.client.chain.assert_not_called()
