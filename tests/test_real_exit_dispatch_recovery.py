"""Fresh exit recovery, exact durable no-HTTP proof and guarded transport."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock,patch

from real_execution_runtime import connect_live_execution
from real_order_ledger import RealOrderBlocked
from schwab_order_gateway import OrderNotDispatched,SchwabOrderGateway
from tests import test_real_execution_service as cycle
from tests import test_real_order_ledger as journal
from tests.test_schwab_order_gateway import Response,ACCOUNT


class ExitFixture:
    def setUp(self):
        self.f=cycle.RealExecutionCycleTests();self.f.setUp()
        self.buy=self.f.own(target='STEP10')
        self.f.now+=timedelta(seconds=1)
        self.f.ledger.observe_step_profit(journal.BINDING,self.buy['id'],bid='1.25',quote_at=self.f.now.isoformat(),increment='.01')
        self.f.bid='1.10';self.f.ask='1.12'
        self.f.now+=timedelta(seconds=1)
        self.f.gateway.submit.reset_mock()

    def expire(self,row):
        self.f.now+=timedelta(seconds=4)
        raise OrderNotDispatched('ORDER_REQUEST_NOT_CURRENT')

    def children(self):
        return [r for r in self.f.ledger.requests(journal.BINDING) if r.get('parent_id')==self.buy['id']]


class ExitRecoveryTests(ExitFixture,TestCase):
    def test_one_immediate_new_quote_reprices_in_same_monitor_turn(self):
        def submit(row):
            if self.f.gateway.submit.call_count==1:return self.expire(row)
            return '201'
        self.f.gateway.submit.side_effect=submit
        quote=self.f.service.quote_contract
        def refreshed(symbol):
            if self.children():self.f.bid='1.08';self.f.ask='1.10'
            return quote(symbol)
        self.f.service.quote_contract=refreshed
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['state'],'ACKNOWLEDGED');self.assertEqual(result['limit'],'1.08')
        self.assertEqual([r['state'] for r in self.children()],['EXPIRED','ACKNOWLEDGED'])
        self.assertEqual(self.f.gateway.submit.call_count,2)
        self.assertFalse(self.f.service._active_exit_submissions)
        self.assertEqual(self.f.ledger.available_to_close(journal.BINDING,self.buy['contract']),0)

    def test_two_expiries_stop_without_recursion_or_reusing_quote(self):
        self.f.gateway.submit.side_effect=self.expire
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['state'],'EXPIRED');self.assertEqual(len(self.children()),2)
        self.assertEqual(self.f.gateway.submit.call_count,2)
        self.f.service.monitor_positions()  # fallback cooldown remains for later turns
        self.assertEqual(self.f.gateway.submit.call_count,2)

    def test_stale_or_repeated_or_future_quote_never_creates_replacement(self):
        for mode in ('stale','future'):
            with self.subTest(mode=mode):
                self.setUp();first=self.f.quote(self.buy['contract']);quote=self.f.quote;calls=0
                def changed(symbol):
                    nonlocal calls
                    calls+=1
                    if calls==1:return first
                    if mode=='stale':return first
                    c=quote(symbol)
                    return replace(c,snapshot=replace(c.snapshot,quote_timestamp=self.f.now+timedelta(seconds=1)))
                self.f.service.quote_contract=changed;self.f.gateway.submit.side_effect=self.expire
                result=self.f.service.monitor_positions()[-1]
                self.assertEqual(result['state'],'LIVE_EXIT_REQUIRES_REVIEW')
                self.assertEqual(self.f.gateway.submit.call_count,1);self.assertEqual(len(self.children()),1)

    def test_new_manual_hold_after_expiry_prevents_second_attempt(self):
        def expire_with_hold(row):
            self.f.vault.data['requests'][self.buy['id']]['external_close_hold']=['SYNTHETIC']
            return self.expire(row)
        self.f.gateway.submit.side_effect=expire_with_hold
        self.assertEqual(self.f.service.monitor_positions(),[])
        self.assertEqual(self.f.gateway.submit.call_count,1);self.assertEqual(len(self.children()),1)

    def test_stop_supersedes_step_during_immediate_refresh(self):
        def submit(row):
            if self.f.gateway.submit.call_count==1:
                self.f.bid='.79';self.f.ask='.81';return self.expire(row)
            return '201'
        self.f.gateway.submit.side_effect=submit
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['limit'],'0.79')
        parent=self.f.ledger.requests(journal.BINDING)[0]
        self.assertEqual(parent['exit_trigger'],'STOP')

    def test_confirmed_fill_during_refresh_reduces_remaining_quantity(self):
        def submit(row):
            if self.f.gateway.submit.call_count==1:
                manual=dict(deepcopy(row),id='f'*32,broker_id='999',state='FILLED',
                    fills={'manual':dict(quantity=1,price='1.1',time=self.f.now.isoformat())})
                self.f.vault.data['requests'][manual['id']]=manual
                return self.expire(row)
            return '201'
        self.f.gateway.submit.side_effect=submit
        result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['quantity'],1)
        self.assertEqual(self.f.ledger.available_to_close(journal.BINDING,self.buy['contract']),0)

    def test_uncertain_or_other_no_http_failure_cannot_immediately_retry(self):
        for failure in (TimeoutError(),OrderNotDispatched('ORDER_GATEWAY_NOT_READY'),OrderNotDispatched('ORDER_AUTHORIZATION_UNAVAILABLE')):
            with self.subTest(failure=type(failure).__name__):
                self.setUp();self.f.gateway.submit.side_effect=failure
                result=self.f.service.monitor_positions()[-1]
                self.assertIn(result['state'],('UNCERTAIN','EXPIRED'))
                self.assertEqual(self.f.gateway.submit.call_count,1);self.assertEqual(len(self.children()),1)

    def test_tampered_durable_proof_cannot_authorize_replacement(self):
        original=self.f.ledger.submission_not_attempted
        def tamper(*args):
            result=original(*args)
            self.f.vault.data['requests'][result['id']]['broker_id']='999'
            return result
        self.f.gateway.submit.side_effect=self.expire
        with patch.object(self.f.ledger,'submission_not_attempted',side_effect=tamper):
            result=self.f.service.monitor_positions()[-1]
        self.assertEqual(result['code'],'LIVE_EXIT_RECOVERY_PROOF_INVALID')
        self.assertEqual(self.f.gateway.submit.call_count,1)

    def test_end_of_session_prevents_replacement(self):
        self.f.service.exit_session_provider=lambda now:(self.f.end-timedelta(hours=6),self.f.end)
        self.f.now=self.f.end-timedelta(seconds=1);self.f.gateway.submit.side_effect=self.expire
        self.assertEqual(self.f.service.monitor_positions(),[])
        self.assertEqual(self.f.gateway.submit.call_count,1)


class ExitWireTests(ExitFixture,TestCase):
    def wire(self):
        oauth=Mock();oauth.access.return_value='SYNTHETIC_ACCESS'
        context=SimpleNamespace(binding=journal.BINDING,account_hash=ACCOUNT,account_number='12345678',oauth=oauth)
        self.http=Mock();self.http.open.side_effect=lambda *a,**k:Response(201,headers={'Location':'/trader/v1/accounts/'+ACCOUNT+'/orders/201'})
        self.elapsed=100.
        def sleep(seconds):
            self.elapsed+=seconds;self.f.now+=timedelta(seconds=seconds)
        def gateway(**kwargs):
            self.gw=SchwabOrderGateway(**kwargs,opener=self.http,clock=lambda:self.elapsed,sleeper=sleep)
            return self.gw
        self.service=connect_live_execution(context,ledger=self.f.ledger,clock=lambda:self.f.now,gateway_factory=gateway,
            quote_contract=self.f.quote,entry_ready=lambda:False,signal_current=lambda key:False)
        return oauth

    def test_exact_active_close_preflight_skips_only_redundant_read(self):
        self.wire();grant=self.service.coordinator.grant
        def checked(binding,identity,action):
            with patch.object(self.f.ledger,'requests',wraps=self.f.ledger.requests) as reads:
                self.assertTrue(grant(binding,identity,action));reads.assert_not_called()
                self.assertFalse(self.service.active_exit_grant('b'*64,identity))
                self.assertFalse(self.service.active_exit_grant(binding,'f'*32))
            return True
        self.service.coordinator.grant=checked
        with patch.object(self.service,'commit_guard',wraps=self.service.commit_guard) as guard:
            self.gw._guard=guard
            result=self.service.monitor_positions()[-1]
        self.assertEqual(result['state'],'ACKNOWLEDGED');self.assertEqual(guard.call_count,2)
        self.http.open.assert_called_once()
        self.assertFalse(self.service._active_exit_submissions)
        self.assertFalse(self.service.active_exit_grant(journal.BINDING,result['id']))

    def test_expiry_during_oauth_refreshes_once_and_only_one_http_is_sent(self):
        oauth=self.wire();calls=0
        def token(now):
            nonlocal calls
            calls+=1
            if calls==1:self.f.now+=timedelta(seconds=4);self.elapsed+=4
            return 'SYNTHETIC_ACCESS'
        oauth.access.side_effect=token
        result=self.service.monitor_positions()[-1]
        self.assertEqual(result['state'],'ACKNOWLEDGED');self.assertEqual(calls,2)
        self.http.open.assert_called_once()
        first=self.children()[0]
        self.assertEqual(first['issues'],['ORDER_HTTP_NOT_ATTEMPTED','ORDER_REQUEST_NOT_CURRENT'])
        stages=self.service.entry_metrics.snapshot()[result['id']]['stages']
        self.assertTrue({'transport_initial_guard','authorization','rate_wait','transport_final_guard','order_http'}<=stages.keys())

    def test_hold_during_oauth_blocks_post_despite_local_preflight(self):
        oauth=self.wire()
        def token(now):
            self.f.vault.data['requests'][self.buy['id']]['external_close_hold']=['SYNTHETIC']
            return 'SYNTHETIC_ACCESS'
        oauth.access.side_effect=token
        result=self.service.monitor_positions()[-1]
        self.assertEqual(result['state'],'EXPIRED');self.assertIn('ORDER_GATEWAY_NOT_READY',result['issues'])
        self.http.open.assert_not_called();self.assertEqual(len(self.children()),1)

    def test_expired_and_mutated_local_preflight_never_grants(self):
        self.wire();row={}
        def submit(value):
            row.update(value)
            self.assertTrue(self.service.active_exit_grant(journal.BINDING,value['id']))
            draft=self.service._drafts[value['id']]
            self.service._drafts[value['id']]=replace(draft,quantity=draft.quantity+1)
            self.assertFalse(self.service.active_exit_grant(journal.BINDING,value['id']))
            self.service._drafts[value['id']]=draft
            self.f.now=draft.expires_at
            with self.assertRaises(ValueError):self.service.active_exit_grant(journal.BINDING,value['id'])
            return '201'
        self.service.coordinator.gateway=Mock();self.service.coordinator.gateway.submit.side_effect=submit
        self.service.monitor_positions()
        self.assertFalse(self.service._active_exit_submissions)
