"""Fault injection for atomic entry claims and bounded, non-blocking searches."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import Mock,patch
from threading import Event,Thread

from real_entry_claim import PreparedEntryClaim
from real_entry_request_pacing import EntrySearchPacing
from real_order_ledger import RealOrderBlocked,RealOrderLedger,RealOrderCoordinator
from tests import test_real_order_ledger as journal
from tests import test_real_execution_service as cycle
from tests import test_real_entry_deep_audit as audit
from tests import test_real_live_adapters as adapters


class AtomicClaimTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()
        self.f.service.entry_atomic_claim_enabled=True

    def prepare(self,**changes):
        arguments=dict(intent='NEW',contract=journal.CONTRACT,instruction='BUY_TO_OPEN',quantity=1,limit='1',
            price_increment='.01',expires_at=self.f.now+timedelta(seconds=10),
            entry_signal=dict(key='SIGNAL',first_at=self.f.now.isoformat()),require_no_external_close_hold=True)
        arguments.update(changes)
        return self.f.ledger.prepare_submission(journal.BINDING,register=lambda row:None,**arguments)

    def test_single_durable_write_before_dispatch_contains_both_transitions(self):
        save=Mock(wraps=self.f.vault.save);self.f.vault.save=save
        def gateway(row):
            self.assertEqual(save.call_count,1)
            self.assertEqual(row['state'],'SUBMITTING')
            self.assertEqual([e['state'] for e in self.f.vault.data['events']],['PREPARED','SUBMITTING'])
            self.assertTrue(self.f.service.owns_active_submission(row))
            return '101'
        self.f.gateway.submit.side_effect=gateway
        result=self.f.enter();self.assertEqual(result['state'],'ACKNOWLEDGED')
        self.assertEqual(save.call_count,2);self.assertFalse(self.f.service._active_entry_submissions)

    def test_registration_precedes_publication_and_account_refresh_can_identify_owner(self):
        save=self.f.vault.save;seen=[]
        def publish(doc):
            for row in doc['requests'].values():
                if row['state']=='SUBMITTING':seen.append(self.f.service.owns_active_submission(row))
            save(doc)
        self.f.vault.save=publish;self.f.enter()
        self.assertEqual(seen,[True])

    def test_save_failure_never_issues_ticket_sends_or_leaves_ephemeral_owner(self):
        self.f.vault.save=Mock(side_effect=OSError('SYNTHETIC_SAVE_FAILURE'))
        with self.assertRaises(RealOrderBlocked):self.f.enter()
        self.f.gateway.submit.assert_not_called()
        self.assertFalse(self.f.service._active_entry_submissions);self.assertFalse(self.f.service._entry_claims)
        self.assertFalse(self.f.service._drafts);self.assertIsNone(self.f.vault.data)

    def test_one_ticket_cannot_authorize_concurrent_dispatches(self):
        claim=self.prepare();identity=claim.snapshot()['id']
        def take(_):
            try:return claim.take(self.f.ledger,journal.BINDING,identity)['id']
            except ValueError:return None
        with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(take,range(12)))
        self.assertEqual(results.count(identity),1)

    def test_wrong_identity_account_ledger_and_seal_cannot_consume_ticket(self):
        claim=self.prepare();identity=claim.snapshot()['id']
        for ledger,binding,key in ((self.f.ledger,'b'*64,identity),(self.f.ledger,journal.BINDING,'f'*32),
                (RealOrderLedger(lambda:self.f.vault),journal.BINDING,identity)):
            with self.assertRaises(ValueError):claim.take(ledger,binding,key)
        with self.assertRaises(ValueError):PreparedEntryClaim(self.f.ledger,claim.snapshot(),object())
        self.assertEqual(claim.take(self.f.ledger,journal.BINDING,identity)['id'],identity)

    def test_snapshot_mutation_cannot_change_ticket_or_durable_row(self):
        claim=self.prepare();row=claim.snapshot();identity=row['id'];row['quantity']=99
        self.assertEqual(claim.take(self.f.ledger,journal.BINDING,identity)['quantity'],1)
        self.assertEqual(self.f.ledger.requests(journal.BINDING)[0]['quantity'],1)

    def test_crash_after_claim_cannot_be_recovered_as_another_submission(self):
        claim=self.prepare();identity=claim.snapshot()['id']
        with self.assertRaisesRegex(RealOrderBlocked,'REQUEST_ALREADY_DISPATCHED'):self.f.ledger.begin_submit(journal.BINDING,identity)
        restarted=RealOrderLedger(lambda:self.f.vault,lambda:self.f.now)
        coordinator=RealOrderCoordinator(restarted,self.f.gateway,lambda *args:True)
        with self.assertRaises(ValueError):coordinator.submit(journal.BINDING,identity,prepared_claim=claim)
        self.f.gateway.submit.assert_not_called();self.assertEqual(self.f.vault.data['requests'][identity]['state'],'SUBMITTING')

    def test_duplicate_intent_never_claims_existing_request(self):
        self.prepare()
        with self.assertRaises(RealOrderBlocked):self.prepare()
        self.assertEqual(len(self.f.vault.data['requests']),1)

    def test_uncertain_account_and_external_close_hold_block_new_atomic_claim(self):
        for change in (dict(state='UNCERTAIN'),dict(state='EXPIRED',external_close_hold=True)):
            with self.subTest(change=change):
                self.setUp();old=self.f.ledger.prepare(journal.BINDING,intent='OLD',contract=journal.CONTRACT,
                    instruction='BUY_TO_OPEN',quantity=1,limit='1',price_increment='.01',expires_at=self.f.now+timedelta(seconds=10))
                self.f.vault.data['requests'][old['id']].update(change)
                with self.assertRaises(RealOrderBlocked):self.prepare()
                self.assertEqual(len(self.f.vault.data['requests']),1)

    def test_grant_failure_has_durable_no_http_proof_and_no_ambiguous_dispatch(self):
        self.f.coordinator.grant=lambda *args:False
        row=self.f.enter()
        self.assertEqual(row['state'],'EXPIRED');self.assertEqual(row['issues'][0],'ORDER_HTTP_NOT_ATTEMPTED')
        self.assertIsNone(row['broker_id']);self.assertFalse(row['fills']);self.f.gateway.submit.assert_not_called()

    def test_stale_signal_before_preparation_still_cannot_create_a_claim(self):
        with self.assertRaises(RealOrderBlocked):self.f.enter(source_at=self.f.now-timedelta(seconds=4),first_signal_at=self.f.now-timedelta(seconds=5))
        self.f.gateway.submit.assert_not_called();self.assertIsNone(self.f.vault.data)

    def test_fresh_data_deadline_expiring_during_save_cannot_reach_gateway(self):
        save=self.f.vault.save;first=self.f.now
        def slow(doc):save(doc);self.f.now=first+timedelta(seconds=4)
        self.f.vault.save=slow
        self.f.coordinator.grant=lambda *args:self.f.now-first<timedelta(seconds=3)
        row=self.f.enter();self.assertEqual(row['state'],'EXPIRED');self.f.gateway.submit.assert_not_called()


class AtomicTransportTests(TestCase):
    def setUp(self):
        self.fixture=audit.ActiveEntryGrantTests();self.fixture.setUp();self.f=self.fixture.f
        self.f.service.entry_atomic_claim_enabled=True

    def test_production_wiring_keeps_both_authoritative_transport_reads(self):
        with patch.object(self.f.ledger,'requests',wraps=self.f.ledger.requests) as reads:
            row=self.f.enter()
        self.assertEqual(row['state'],'ACKNOWLEDGED');self.assertEqual(reads.call_count,2)
        self.assertEqual(self.fixture.signal.call_count,4);self.assertEqual(self.fixture.admission.call_count,4)
        self.fixture.t.opener.open.assert_called_once()

    def test_signal_retracted_after_atomic_claim_produces_no_http_proof(self):
        self.fixture.signal.side_effect=[True,False]
        row=self.f.enter();self.assertEqual(row['state'],'EXPIRED')
        self.assertEqual(row['guard_failure'],'LIVE_ENTRY_SIGNAL_NOT_CURRENT')
        self.fixture.t.opener.open.assert_not_called()

    def test_durable_row_change_before_gateway_cannot_send(self):
        original=self.f.service.coordinator.grant
        def grant(binding,identity,action):
            result=original(binding,identity,action)
            self.f.vault.data['requests'][identity]['quantity']=99
            return result
        self.f.service.coordinator.grant=grant
        row=self.f.enter();self.assertEqual(row['state'],'EXPIRED');self.fixture.t.opener.open.assert_not_called()

    def test_oauth_retraction_is_still_checked_by_final_transport_guard(self):
        self.fixture.signal.side_effect=[True,True,True,False]
        row=self.f.enter();self.assertEqual(row['state'],'EXPIRED')
        self.fixture.t.opener.open.assert_not_called()

    def test_one_fewer_durable_save_preserves_same_original_three_second_price_gate(self):
        observations=[]
        for atomic in (False,True):
            self.setUp();self.f.service.entry_atomic_claim_enabled=atomic
            first=self.f.now;save=self.f.vault.save
            self.f.now=first+timedelta(seconds=2.2)
            def slow(doc):save(doc);self.f.now+=timedelta(seconds=.35)
            self.f.vault.save=slow
            self.fixture.signal.side_effect=lambda key:self.f.now-first<timedelta(seconds=3)
            original=self.f.ledger.requests
            def read(binding):self.f.now+=timedelta(seconds=.1);return original(binding)
            self.f.ledger.requests=read
            row=self.f.enter();observations.append((row['state'],self.fixture.t.opener.open.call_count))
        self.assertEqual(observations,[('EXPIRED',0),('ACKNOWLEDGED',1)])


class SearchPrecisionTests(TestCase):
    def setUp(self):
        fixture=adapters.LiveAdapterTests();fixture.setUp()
        self.provider,self.f,self.first,self.second,self.capital=fixture.two_choices(Decimal('100000'))
        self.addCleanup(self.f.doCleanups);self.time=0.
        self.provider.search_pacing=EntrySearchPacing(monotonic=lambda:self.time)

    def test_first_search_immediate_then_bounded_nonblocking_gap_after_no_contract(self):
        with patch('option_contract_selection.entry_candidates',return_value=[]):
            with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE'):self.provider(self.f.rows[0])
            calls=self.provider.market.get_catalog_chain.call_count
            self.assertIsNone(self.provider(self.f.rows[0]));self.assertEqual(self.provider.market.get_catalog_chain.call_count,calls)
            self.time=.75
            with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE'):self.provider(self.f.rows[0])
            self.assertGreater(self.provider.market.get_catalog_chain.call_count,calls)
        self.capital.authorize.assert_not_called()

    def test_new_company_and_new_signal_do_not_inherit_failed_search_gap(self):
        pacer=self.provider.search_pacing;pacer.unavailable(('AAPL','OLD',1))
        self.assertFalse(pacer.due(('AAPL','OLD',1)))
        self.assertTrue(pacer.due(('MSFT','OLD',1)));self.assertTrue(pacer.due(('AAPL','NEW',1)))

    def test_pacing_does_not_bypass_current_signal_or_extend_thirty_seconds(self):
        with patch('option_contract_selection.entry_candidates',return_value=[]):
            with self.assertRaises(ValueError):self.provider(self.f.rows[0])
        self.provider.reader._signal=Mock(side_effect=ValueError('SIGNAL_ENTRY_WINDOW_EXPIRED'))
        with self.assertRaisesRegex(ValueError,'SIGNAL_ENTRY_WINDOW_EXPIRED'):self.provider(self.f.rows[0])

    def test_provider_backoff_error_is_not_rewritten_as_a_selection_failure(self):
        self.provider.market.get_catalog_chain.side_effect=ValueError('MARKET_DATA_COOLDOWN')
        for _ in range(2):
            with self.assertRaisesRegex(ValueError,'MARKET_DATA_COOLDOWN'):self.provider(self.f.rows[0])
        self.assertEqual(self.provider.market.get_catalog_chain.call_count,2)

    def test_busy_pacing_and_bounded_map_never_wait_or_create_workers(self):
        p=EntrySearchPacing(capacity=4,monotonic=lambda:self.time)
        for n in range(30):p.unavailable(n)
        self.assertEqual(p.status()['tracked'],4)
        p._lock.acquire()
        try:self.assertFalse(p.due('new'));self.assertTrue(p.status()['busy'])
        finally:p._lock.release()

    def test_exact_recovery_refreshes_pinned_option_instead_of_full_catalog(self):
        p=self.provider;p.allow_next_expiration=True;first=p(self.f.rows[0])
        market=p.market.get_catalog_chain.return_value
        p.market.get_entry_chain=Mock(return_value=market);p.exact_recovery_quotes=True
        p.market.get_catalog_chain.reset_mock();self.capital.authorize.reset_mock()
        row=dict(self.f.rows[0],_entry_retry_contract=first['draft'].contract,_entry_retry_signal=first['signal_key'])
        second=p(row);self.assertEqual(second['draft'].contract,first['draft'].contract)
        p.market.get_catalog_chain.assert_not_called();p.market.get_entry_chain.assert_called_once()
        self.capital.authorize.assert_called_once()

    def test_pinned_sixth_otm_is_still_ineligible_in_narrow_quote_response(self):
        p=self.provider;p.allow_next_expiration=True;first=p(self.f.rows[0])
        market=p.market.get_catalog_chain.return_value;c=market.chain.contracts[0]
        spot=market.chain.underlying_price;strike=float(spot)+6
        symbol=c.snapshot.symbol[:-8]+f'{int(strike*1000):08d}'
        far=replace(c,snapshot=replace(c.snapshot,symbol=symbol,strike=strike))
        inventory=tuple((far.snapshot.expiration,float(spot)+i) for i in range(1,7))
        p.market.get_entry_chain=Mock(return_value=replace(market,strike_inventory=inventory,chain=replace(market.chain,contracts=(far,))))
        p.exact_recovery_quotes=True;self.capital.authorize.reset_mock()
        row=dict(self.f.rows[0],_entry_retry_contract=symbol,_entry_retry_signal=first['signal_key'])
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):p(row)
        self.capital.authorize.assert_not_called()
