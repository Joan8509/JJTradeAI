"""User-approved two-expiry search; fixtures only, no broker/network."""
from dataclasses import replace
from datetime import timedelta, date, datetime
from zoneinfo import ZoneInfo
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock

from tests import test_real_live_adapters as adapters
from option_contract_selection import entry_candidates, entry_expiration_choices


class NextExpirationTests(TestCase):
    def fixture(self, *, primary_valid=False):
        h=adapters.LiveAdapterTests();h.setUp();self.addCleanup(h.doCleanups)
        provider,f,first,second,capital=h.two_choices(Decimal('100000'))
        self.addCleanup(f.doCleanups)
        base=provider.market.get_catalog_chain.return_value
        day=first.snapshot.expiration;later=day+timedelta(days=3);third=later+timedelta(days=4)
        def dated(contract,expiry):
            code='AMZN  '+expiry.strftime('%y%m%d')+'C'+contract.snapshot.symbol[-8:]
            return replace(contract,snapshot=replace(contract.snapshot,symbol=code,expiration=expiry))
        bad=first if primary_valid else replace(first,snapshot=replace(first.snapshot,bid=99.97,ask=100.))
        next_contract=dated(second,later);third_contract=dated(second,third)
        contracts=(bad,next_contract,third_contract)
        market=replace(base,expirations=(day,later,third),chain=replace(base.chain,contracts=contracts),
            strike_inventory=tuple((c.snapshot.expiration,c.snapshot.strike) for c in contracts))
        client=Mock()
        client.get_catalog_chain.return_value=market
        provider.market=client;provider.allow_next_expiration=True
        return provider,f,capital,market,bad,next_contract,third_contract

    def test_next_listed_expiry_selected_when_primary_has_no_eligible_contract(self):
        provider,f,capital,market,bad,next_contract,third=self.fixture()
        result=provider(f.rows[0])
        self.assertEqual(result['draft'].contract,next_contract.snapshot.symbol)
        self.assertEqual(result['first_signal_at'],f.h.f.now)
        self.assertEqual(capital.authorize.call_count,1)
        self.assertEqual(provider.market.get_catalog_chain.call_count,2)
        call=provider.market.get_catalog_chain.call_args
        self.assertEqual(call.kwargs['expiration'],next_contract.snapshot.expiration)
        self.assertIs(call.kwargs['allow_next_expiration'],True)
        self.assertEqual(provider.entry_contract(result['draft'].contract),next_contract)
        self.assertTrue(provider.signal_current(result['signal_key']))

    def test_primary_valid_contract_is_preferred_without_second_lookup(self):
        provider,f,capital,market,first,next_contract,third=self.fixture(primary_valid=True)
        self.assertEqual(provider(f.rows[0])['draft'].contract,first.snapshot.symbol)
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_primary_outside_budget_allows_cheaper_next_expiry(self):
        provider,f,capital,market,first,next_contract,third=self.fixture(primary_valid=True)
        capital.funding_capacity.return_value=Decimal(str(next_contract.snapshot.ask))*200+Decimal('.01')
        self.assertEqual(provider(f.rows[0])['draft'].contract,next_contract.snapshot.symbol)
        capital.authorize.assert_called_once()

    def test_explicit_funds_preview_failure_can_use_next_without_third_preview(self):
        provider,f,capital,market,first,next_contract,third=self.fixture(primary_valid=True)
        def preview(draft,symbol):
            if draft.contract==first.snapshot.symbol:raise ValueError('LIVE_SETTLED_CASH_INSUFFICIENT')
        capital.authorize.side_effect=preview
        result=provider(f.rows[0])
        self.assertEqual(result['draft'].contract,next_contract.snapshot.symbol)
        self.assertEqual(capital.authorize.call_count,2)
        self.assertEqual(result['first_signal_at'],f.h.f.now)

    def test_warning_transport_and_unknown_preview_failures_do_not_try_another_date(self):
        for error in (ValueError('LIVE_PREVIEW_NOT_ACCEPTED'),RuntimeError('PRIVATE_RESPONSE')):
            provider,f,capital,market,first,next_contract,third=self.fixture(primary_valid=True)
            capital.authorize.side_effect=error
            with self.assertRaises(type(error)):provider(f.rows[0])
            provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_called_once()

    def test_only_two_expirations_are_considered_even_if_third_is_eligible(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        bad_next=replace(next_contract,snapshot=replace(next_contract.snapshot,bid=99.97,ask=100.))
        provider.market.get_catalog_chain.return_value=replace(market,chain=replace(market.chain,contracts=(first,bad_next,third)))
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(f.rows[0])
        self.assertEqual(provider.market.get_catalog_chain.call_count,2);capital.authorize.assert_not_called()

    def test_expired_original_signal_blocks_before_next_lookup(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        read=provider.reader._signal;calls=[]
        def signal(symbol):
            calls.append(symbol)
            if len(calls)>=3:raise ValueError('SIGNAL_ENTRY_WINDOW_EXPIRED')
            return read(symbol)
        provider.reader._signal=signal
        with self.assertRaisesRegex(ValueError,'SIGNAL_ENTRY_WINDOW_EXPIRED'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()

    def test_default_policy_does_not_silently_select_another_expiration(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        provider.allow_next_expiration=False
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(f.rows[0])
        provider.market.get_catalog_chain.assert_called_once();capital.authorize.assert_not_called()

    def test_shared_preview_budget_stops_after_two_funds_rejections(self):
        provider,f,capital,market,first,next_contract,third=self.fixture(primary_valid=True)
        capital.authorize.side_effect=ValueError('LIVE_SETTLED_CASH_INSUFFICIENT')
        with self.assertRaisesRegex(ValueError,'LIVE_SETTLED_CASH_INSUFFICIENT'):provider(f.rows[0])
        self.assertEqual(capital.authorize.call_count,2)
        self.assertEqual(provider.market.get_catalog_chain.call_count,2)
        self.assertNotIn(third.snapshot.symbol,[c.args[0].contract for c in capital.authorize.call_args_list])

    def test_next_put_is_revalidated_as_put_without_changing_original_signal(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        contracts=tuple(replace(c,snapshot=replace(c.snapshot,
            symbol=c.snapshot.symbol[:-9]+'P'+c.snapshot.symbol[-8:],option_type='PUT'))
            for c in market.chain.contracts)
        provider.market.get_catalog_chain.return_value=replace(market,side='PUT',
            chain=replace(market.chain,underlying_price=96.,contracts=contracts))
        f.state['tick']['signal'].update(side='INFERIOR',price=96.)
        f.state['tick']['geometry'].update(price=96.,upper=102.25,lower=96.5,mid=99.375)
        result=provider(f.rows[0])
        self.assertEqual(result['draft'].contract,contracts[1].snapshot.symbol)
        self.assertEqual(result['first_signal_at'],f.h.f.now)
        self.assertEqual(provider.market.get_catalog_chain.call_args.args[1],'PUT')

    def test_stale_next_quote_does_not_allow_third_date_or_preview(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        stale=replace(next_contract,snapshot=replace(next_contract.snapshot,
            quote_timestamp=f.h.f.now-timedelta(seconds=31)))
        provider.market.get_catalog_chain.return_value=replace(market,
            chain=replace(market.chain,contracts=(first,stale,third)))
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(f.rows[0])
        self.assertEqual(provider.market.get_catalog_chain.call_count,2)
        capital.authorize.assert_not_called()

    def test_cutoff_uses_next_two_listed_dates_without_inventing_weekend_date(self):
        et=ZoneInfo('America/New_York');friday=date(2026,11,27)
        dates=(friday,date(2026,11,30),date(2026,12,2))
        at=datetime(2026,11,27,14,0,tzinfo=et)
        self.assertEqual(entry_expiration_choices(dates,at,allow_next=True),dates[:2])
        self.assertEqual(entry_expiration_choices(dates,at+timedelta(seconds=1),allow_next=True),dates[1:])
        with self.assertRaisesRegex(ValueError,'EXPIRATION_NONE_AFTER_CUTOFF'):
            entry_expiration_choices((friday,),at+timedelta(seconds=1),allow_next=True)

    def test_canonical_override_rejects_unlisted_or_third_expiration(self):
        provider,f,capital,market,first,next_contract,third=self.fixture()
        for expiry,enabled in ((next_contract.snapshot.expiration,False),(third.snapshot.expiration,True),
                (date(2027,1,1),True)):
            with self.assertRaisesRegex(ValueError,'EXPIRATION'):
                entry_candidates([c.snapshot for c in market.chain.contracts],symbol='AMZN',side='CALL',
                    underlying_price=market.chain.underlying_price,underlying_stamp=market.chain.underlying_timestamp,
                    as_of=f.h.f.now,listed_expirations=market.expirations,strike_inventory=market.strike_inventory,
                    expiration=expiry,allow_next_expiration=enabled)
