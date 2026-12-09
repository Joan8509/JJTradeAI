"""Confirmed cancellation, price refresh and original-clock race regressions."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime,timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock

from real_automatic_queue import RealAutomaticQueue
from real_order_ledger import RealOrderBlocked
from schwab_option_order_request import prepare_option_limit
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal
from tests import test_real_live_adapters as adapters


class RequoteTests(TestCase):
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()
        self.f.service.entry_requote_enabled=True
        self.vault=journal.Vault()
        self.queue=RealAutomaticQueue(store_factory=lambda:self.vault,clock=lambda:self.f.now)
        self.queue.arm(journal.BINDING,[dict(symbol='AAPL',quantity=2,target='20'),dict(symbol='MSFT',quantity=1,target='10')],
            session_open=self.f.now,session_close=self.f.end,execution_ready=lambda:True,first_entry_only=True)
        self.f.now+=timedelta(seconds=1);self.first=self.f.now
        self.provider=Mock(side_effect=self.proposal)
        self.step()
        self.buy=self.f.ledger.requests(journal.BINDING)[0]

    def proposal(self,row):
        if row['symbol']!='AAPL':return None
        draft=prepare_option_limit(self.f.quote(self.buy['contract'] if hasattr(self,'buy') else cycle.options.contract().snapshot.symbol),
            instruction='BUY_TO_OPEN',quantity=2,now=self.f.now,valid_until=min(self.first+timedelta(seconds=30),self.f.now+timedelta(seconds=10)))
        return dict(signal_key='SYNTHETIC_SIGNAL',draft=draft,first_signal_at=self.first,
            source_at=self.f.now,session_close=self.f.end,target='20')

    def step(self):return self.queue.step(journal.BINDING,self.f.service,self.provider,monitor=False)

    def cancel(self,amount=0):
        self.f.now+=timedelta(seconds=3)
        payload=self.f.broker(self.buy,amount,'CANCELED')
        return self.f.ledger.reconcile_snapshot(journal.BINDING,self.buy['id'],payload,account_number='12345678')

    def test_zero_fill_cancel_reprices_once_without_releasing_first_company_or_renewing_clock(self):
        self.cancel();self.f.ask='1.01';self.f.bid='1.00';self.step()
        rows=self.f.ledger.requests(journal.BINDING);self.assertEqual(len(rows),2)
        second=rows[-1];self.assertEqual(second['entry_retry_of'],self.buy['id'])
        self.assertEqual(second['limit'],'1.01');self.assertEqual(second['entry_signal']['first_at'],self.first.isoformat())
        self.assertLessEqual(datetime.fromisoformat(second['expires_at']),self.first+timedelta(seconds=30))
        plan=self.queue.read(journal.BINDING)
        self.assertEqual(plan['entry_owner'],plan['rows'][0]['id']);self.assertFalse(plan['entry_consumed'])
        self.assertEqual(plan['rows'][0]['used_signals'],['SYNTHETIC_SIGNAL'])
        self.assertEqual(plan['rows'][1]['state'],'ARMED')
        payload=self.f.broker(second,2,'FILLED',price='1.01')
        self.f.ledger.reconcile_snapshot(journal.BINDING,second['id'],payload,account_number='12345678')
        self.step();self.assertTrue(self.queue.read(journal.BINDING)['entry_consumed'])
        self.assertEqual(self.queue.read(journal.BINDING)['rows'][1]['state'],'EXCLUDED_FIRST_ENTRY')
        self.assertEqual(self.f.gateway.submit.call_count,2)

    def test_second_zero_fill_cancellation_does_not_create_third_buy(self):
        self.cancel();self.step();second=self.f.ledger.requests(journal.BINDING)[-1]
        self.f.ledger.reconcile_snapshot(journal.BINDING,second['id'],self.f.broker(second,0,'CANCELED'),account_number='12345678')
        self.step();self.step();self.assertEqual(self.f.gateway.submit.call_count,2)
        self.assertIsNone(self.queue.read(journal.BINDING)['rows'][0]['pending_retry_of'])

    def test_pending_uncertain_rejected_expired_and_partial_fill_never_requote(self):
        original=deepcopy(self.f.vault.data);queue=deepcopy(self.vault.data)
        for state in ('WORKING','PENDING_CANCEL','CANCEL_UNCERTAIN','UNCERTAIN','REJECTED','EXPIRED'):
            with self.subTest(state=state):
                self.f.vault.data=deepcopy(original);self.vault.data=deepcopy(queue)
                self.f.vault.data['requests'][self.buy['id']]['state']=state
                self.step();self.assertEqual(self.f.gateway.submit.call_count,1)
        self.f.vault.data=original;self.vault.data=queue;self.cancel(amount=1);self.step()
        self.assertEqual(self.f.gateway.submit.call_count,1);self.assertTrue(self.queue.read(journal.BINDING)['entry_consumed'])

    def test_pause_before_or_during_preview_and_original_deadline_block_retry(self):
        self.cancel();self.queue.pause(journal.BINDING);self.step()
        self.assertEqual(self.provider.call_count,1);self.assertEqual(self.f.gateway.submit.call_count,1)
        # A separate case pauses from inside refreshed preparation, before claim admission.
        self.setUp();self.cancel()
        def paused(row):
            proposal=self.proposal(row);self.queue.pause(journal.BINDING);return proposal
        self.provider.side_effect=paused;self.step()
        self.assertEqual(self.f.gateway.submit.call_count,1)
        self.setUp();self.cancel();self.f.now=self.first+timedelta(seconds=30);self.step()
        self.assertEqual(self.provider.call_count,1);self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_changed_signal_quantity_target_contract_or_failed_preview_has_no_retry_post(self):
        self.cancel();original_queue=deepcopy(self.vault.data)
        for change in ('signal','quantity','target','contract','preview'):
            with self.subTest(change=change):
                self.vault.data=deepcopy(original_queue)
                def changed(row):
                    p=self.proposal(row)
                    if change=='signal':p['signal_key']='OTHER_SIGNAL'
                    elif change=='quantity':p['draft']=replace(p['draft'],quantity=1)
                    elif change=='target':p['target']='10'
                    elif change=='contract':p['draft']=replace(p['draft'],contract=p['draft'].contract.replace('AAPL','MSFT'))
                    else:raise ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
                    return p
                self.provider.side_effect=changed;self.step();self.step()
                self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_expiry_during_refreshed_preview_does_not_post_or_try_again(self):
        self.cancel()
        def expired(row):
            p=self.proposal(row);self.f.now=self.first+timedelta(seconds=30);return p
        self.provider.side_effect=expired;self.step();self.step()
        self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_retry_timeout_remains_uncertain_and_is_never_retried(self):
        self.cancel();self.f.gateway.submit.side_effect=TimeoutError('SYNTHETIC_TIMEOUT')
        self.step();self.step();self.step()
        rows=self.f.ledger.requests(journal.BINDING)
        self.assertEqual(rows[-1]['state'],'UNCERTAIN');self.assertEqual(self.f.gateway.submit.call_count,2)
        self.assertEqual(self.queue.read(journal.BINDING)['rows'][0]['state'],'REQUIRES_REVIEW')

    def test_receipt_recovered_after_queue_save_failure_never_posts_again(self):
        self.cancel();change=self.queue._change
        def fail_after_ack(*args):
            if self.f.gateway.submit.call_count>=2:raise OSError('SYNTHETIC_QUEUE_SAVE_FAILED')
            return change(*args)
        self.queue._change=fail_after_ack
        with self.assertRaisesRegex(OSError,'SYNTHETIC_QUEUE_SAVE_FAILED'):self.step()
        self.assertEqual(self.queue.read(journal.BINDING)['rows'][0]['state'],'SUBMITTING')
        self.queue._change=change;self.step();self.step()
        plan=self.queue.read(journal.BINDING)
        self.assertEqual(plan['rows'][0]['state'],'ORDER_SENT')
        self.assertEqual(plan['rows'][0]['request_id'],self.f.ledger.requests(journal.BINDING)[-1]['id'])
        self.assertEqual(self.f.gateway.submit.call_count,2)

    def test_late_prior_fill_between_prepare_and_submit_blocks_new_post(self):
        self.cancel();original=self.f.ledger.begin_submit
        def race(binding,identity):
            self.f.vault.data['requests'][self.buy['id']]['fills']={'late':dict(quantity=1,price='1')}
            return original(binding,identity)
        self.f.ledger.begin_submit=race;self.step()
        self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_final_guard_reads_fresh_parent_and_blocks_later_fill_or_changed_proof(self):
        self.cancel()
        def dispatch(row):
            self.assertTrue(self.f.service.commit_guard(row,'SUBMIT'))
            self.f.vault.data['requests'][self.buy['id']]['fills']={'late':dict(quantity=1,price='1')}
            self.assertFalse(self.f.service.commit_guard(row,'SUBMIT'))
            return '101'
        self.f.gateway.submit.side_effect=dispatch;self.step()

    def test_pending_watch_only_after_two_seconds_uses_fresh_ask_and_no_extra_buy(self):
        self.f.responses[self.buy['broker_id']]=self.f.broker(self.buy,0)
        self.f.service.quote_contract=Mock(side_effect=self.f.quote)
        self.f.service.observe_orders();self.f.service.observe_pending_entry_quotes();self.f.service.quote_contract.assert_not_called()
        self.f.now+=timedelta(seconds=2);self.f.ask='1.01';self.f.bid='1.00'
        self.f.service.observe_pending_entry_quotes();self.f.service.quote_contract.assert_called_once()
        self.f.gateway.cancel.assert_not_called();self.f.service.observe_orders()
        self.f.gateway.cancel.assert_called_once();self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_slow_pending_quote_does_not_block_fill_observation(self):
        from threading import Event,Thread
        self.f.responses[self.buy['broker_id']]=self.f.broker(self.buy,0)
        self.f.service.observe_orders();self.f.now+=timedelta(seconds=2)
        started=Event();release=Event();observed=Event()
        def slow(symbol):started.set();release.wait(2);return self.f.quote(symbol)
        self.f.service.quote_contract=slow
        watcher=Thread(target=self.f.service.observe_pending_entry_quotes)
        observer=Thread(target=lambda:(self.f.service.observe_orders(),observed.set()))
        try:
            watcher.start();self.assertTrue(started.wait(1))
            self.f.responses[self.buy['broker_id']]=self.f.broker(self.buy,2,'FILLED')
            observer.start();self.assertTrue(observed.wait(1),'fill observation waited on quote HTTP')
            self.assertEqual(self.f.ledger.requests(journal.BINDING)[0]['state'],'FILLED')
        finally:release.set();watcher.join(3);observer.join(3)

    def test_unchanged_stale_or_failed_pending_quotes_never_cancel_early(self):
        for mode in ('unchanged','stale','failure'):
            with self.subTest(mode=mode):
                self.f.service._entry_quote_checks.clear();self.f.now=self.first+timedelta(seconds=3)
                self.f.ask='1.01' if mode!='unchanged' else '1'
                def quote(symbol):
                    if mode=='failure':raise TimeoutError('SYNTHETIC_ERROR')
                    c=self.f.quote(symbol)
                    return replace(c,snapshot=replace(c.snapshot,quote_timestamp=self.f.now-timedelta(seconds=4))) if mode=='stale' else c
                self.f.service.quote_contract=quote
                self.assertFalse(self.f.service._pending_entry_price_changed(self.buy,self.f.now))
        self.f.gateway.cancel.assert_not_called()

    def test_provider_refreshes_same_expiry_and_contract_and_preserves_preview_checks(self):
        fixture=adapters.LiveAdapterTests();fixture.setUp()
        provider,f,first,second,capital=fixture.two_choices(Decimal('100000'))
        provider.allow_next_expiration=True
        p=provider(f.rows[0]);row=dict(f.rows[0],_entry_retry_contract=p['draft'].contract,_entry_retry_signal=p['signal_key'])
        capital.authorize.reset_mock();provider.market.get_catalog_chain.reset_mock()
        again=provider(row)
        self.assertEqual(again['draft'].contract,p['draft'].contract);capital.authorize.assert_called_once()
        provider.market.get_catalog_chain.assert_called_once()
        capital.authorize.side_effect=ValueError('LIVE_PREVIEW_NOT_ACCEPTED')
        with self.assertRaisesRegex(ValueError,'LIVE_PREVIEW_NOT_ACCEPTED'):provider(row)

    def test_pinned_contract_beyond_five_otm_does_not_become_first_candidate(self):
        fixture=adapters.LiveAdapterTests();fixture.setUp()
        provider,f,itm,otm,capital=fixture.mixed_money_choices('CALL')
        provider.allow_next_expiration=True;p=provider(f.rows[0])
        market=provider.market.get_catalog_chain.return_value
        far=replace(otm,snapshot=replace(otm.snapshot,strike=110.,symbol=otm.snapshot.symbol[:-8]+'00110000'))
        inventory=tuple((otm.snapshot.expiration,float(k)) for k in range(105,111))
        provider.market.get_catalog_chain.return_value=replace(market,strike_inventory=inventory,
            chain=replace(market.chain,contracts=(otm,far)))
        row=dict(f.rows[0],_entry_retry_contract=far.snapshot.symbol,_entry_retry_signal=p['signal_key'])
        capital.authorize.reset_mock()
        with self.assertRaisesRegex(ValueError,'NO_ELIGIBLE_EXPIRATION_OR_RANGE'):provider(row)
        capital.authorize.assert_not_called()
