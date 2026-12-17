"""Synthetic clocks and senders; no broker, vault, real notices or orders."""
from copy import deepcopy
from datetime import datetime,timedelta,timezone
from unittest import TestCase
from unittest.mock import Mock,patch,call
from schwab_connection_watch import (ConnectionWatch,PURPOSE,checkpoint,next_checkpoint,
    host_states,current_watch,APP_URL,OpeningCache)

OPEN=datetime(2026,12,8,14,30,tzinfo=timezone.utc)


class OpeningCacheTests(TestCase):
    def test_same_day_heartbeat_reuses_official_calendar_without_database_access(self):
        source=Mock(return_value=OPEN);cache=OpeningCache(source)
        now=OPEN-timedelta(minutes=60)
        self.assertEqual(cache(now),OPEN)
        self.assertEqual(cache(now+timedelta(minutes=30)),OPEN)
        source.assert_called_once()

    def test_new_et_date_reloads_even_if_next_opening_is_still_future(self):
        source=Mock(return_value=OPEN);cache=OpeningCache(source)
        cache(OPEN-timedelta(days=1));cache(OPEN-timedelta(hours=2))
        self.assertEqual(source.call_count,2)

    def test_failure_backoff_retries_without_retaining_old_or_invented_calendar(self):
        source=Mock(side_effect=[OSError(),OPEN]);cache=OpeningCache(source)
        now=OPEN-timedelta(hours=1)
        self.assertIsNone(cache(now));self.assertIsNone(cache(now+timedelta(seconds=30)))
        self.assertEqual(cache(now+timedelta(seconds=61)),OPEN)
        self.assertEqual(source.call_count,2)

    def test_passed_opening_is_not_reused(self):
        source=Mock(side_effect=[OPEN,None]);cache=OpeningCache(source)
        cache(OPEN-timedelta(minutes=1))
        self.assertIsNone(cache(OPEN));self.assertEqual(source.call_count,2)


class ConnectionWatchTests(TestCase):
    def setUp(self):
        self.now=OPEN+timedelta(hours=1)
        self.states=dict(data='CURRENT',account='CURRENT')
        self.saved={};self.history=[]
        self.meta={p:dict(authorization_started_at=(OPEN-timedelta(days=1)).isoformat()) for p in self.states}
        self.verify=Mock(return_value=dict(state='CURRENT'))
        self.send=Mock()

    def host(self):
        return dict(checked_at=self.now.isoformat(),account_authorization_state=self.states['account'],
            option_market_authorization_current=self.states['data']=='CURRENT',
            blockers=['LIVE_OPTION_DATA_REAUTHORIZE'] if self.states['data']=='REAUTHORIZE' else [])

    def save(self,value):
        self.saved=deepcopy(value);self.history.append(deepcopy(value))

    def watch(self):
        return ConnectionWatch(deepcopy(self.saved),save=self.save,host=self.host,
            metadata=lambda:deepcopy(self.meta),opening=lambda now:OPEN,
            verify=self.verify,send=self.send,clock=lambda:self.now,pid=123)

    def test_four_checkpoints_follow_official_opening_and_never_regular_session(self):
        for minutes in (60,30,10,5):
            self.assertTrue(checkpoint(OPEN-timedelta(minutes=minutes),OPEN).endswith(':'+str(minutes)))
        self.assertIsNone(checkpoint(OPEN,OPEN));self.assertIsNone(checkpoint(OPEN+timedelta(minutes=5),OPEN))
        self.assertIsNone(checkpoint(OPEN-timedelta(hours=1),None))
        self.assertEqual(next_checkpoint(OPEN-timedelta(minutes=40),OPEN),(OPEN-timedelta(minutes=30)).isoformat())

    def test_no_regular_session_provider_calls_even_with_old_authorization(self):
        self.meta['data']['authorization_started_at']=(OPEN-timedelta(days=6)).isoformat()
        result=self.watch().cycle()
        self.verify.assert_not_called()
        self.assertTrue(result['profiles']['data']['renewal_recommended'])
        self.assertFalse(result['regular_session_extra_requests'])
        self.assertFalse(result['orders_enabled'])
        text=self.send.call_args.args[0]
        self.assertIn('no es una fecha de vencimiento',text)
        self.assertIn('JJTradeAI-Datos',text)

    def test_premarket_checks_both_profiles_once_across_restart(self):
        self.now=OPEN-timedelta(minutes=60)
        self.watch().cycle();self.watch().cycle()
        self.assertEqual(self.verify.call_args_list,[call('data'),call('account')])
        self.send.assert_not_called()

    def test_first_profile_failure_cannot_skip_second_profile(self):
        self.now=OPEN-timedelta(minutes=30)
        self.verify.side_effect=[TimeoutError('PRIVATE_RESPONSE'),dict(state='CURRENT')]
        result=self.watch().cycle()
        self.assertEqual(self.verify.call_count,2)
        self.assertEqual(result['profiles']['data']['state'],'UNKNOWN')
        self.assertEqual(result['profiles']['account']['state'],'CURRENT')
        self.assertNotIn('PRIVATE_RESPONSE',str(result))

    def test_calendar_error_does_not_hide_an_actual_reauthorization_request(self):
        self.states['account']='REAUTHORIZE'
        watch=self.watch();watch.opening=Mock(side_effect=OSError('PRIVATE_PATH'))
        value=watch.cycle()
        self.assertFalse(value['calendar_available'])
        self.assertEqual(value['profiles']['account']['state'],'REAUTHORIZE')
        self.verify.assert_not_called()
        self.assertIn('RECONEXIÓN NECESARIA',self.send.call_args.args[0])

    def test_final_check_confirms_connections_only_once(self):
        self.now=OPEN-timedelta(minutes=5)
        self.watch().cycle();self.watch().cycle()
        self.send.assert_called_once()
        self.assertIn('CONEXIONES VERIFICADAS',self.send.call_args.args[0])
        self.assertIn(APP_URL,self.send.call_args.args[0])

    def test_authorization_failure_has_profile_and_link_and_is_deduplicated(self):
        self.states['account']='REAUTHORIZE'
        self.watch().cycle();self.watch().cycle()
        self.send.assert_called_once()
        text=self.send.call_args.args[0]
        self.assertIn('JJTradeAI-Cuenta',text);self.assertIn('RECONEXIÓN NECESARIA',text)
        self.assertIn('selección y cola se conservan',text)
        self.assertIn(APP_URL,text)
        self.assertNotIn('órdenes reales siguen deshabilitadas',text)

    def test_claim_precedes_send_and_uncertain_delivery_is_not_replayed(self):
        self.states['data']='REAUTHORIZE'
        def send(text):
            self.assertEqual(next(iter(self.saved['notices'].values()))['state'],'CLAIMED')
            self.assertEqual(self.saved['last_notice']['state'],'CLAIMED')
            raise TimeoutError('PRIVATE')
        self.send.side_effect=send
        self.watch().cycle();self.watch().cycle()
        self.send.assert_called_once()
        self.assertEqual(next(iter(self.saved['notices'].values()))['state'],'UNCONFIRMED')
        self.assertNotIn('PRIVATE',str(self.saved))

    def test_429_only_retries_after_backoff_while_problem_remains(self):
        error=RuntimeError();error.code='HTTP_429';error.retry_after_seconds=60
        self.states['account']='REAUTHORIZE';self.send.side_effect=[error,None]
        self.watch().cycle();self.now+=timedelta(seconds=30);self.watch().cycle()
        self.assertEqual(self.send.call_count,1)
        self.now+=timedelta(seconds=31);self.watch().cycle()
        self.assertEqual(self.send.call_count,2)

    def test_resolved_problem_does_not_retry_obsolete_notice(self):
        error=RuntimeError();error.code='HTTP_429';error.retry_after_seconds=60
        self.states['account']='REAUTHORIZE';self.send.side_effect=error
        self.watch().cycle();self.states['account']='CURRENT'
        self.now+=timedelta(seconds=61);result=self.watch().cycle()
        self.send.assert_called_once()
        self.assertEqual(result['profiles']['account']['state'],'CURRENT')

    def test_stale_host_waits_then_warns_without_reusing_an_old_success(self):
        watch=self.watch();watch.host=lambda:dict(self.host(),checked_at=(self.now-timedelta(minutes=3)).isoformat())
        self.assertEqual(watch.cycle()['profiles']['account']['state'],'UNKNOWN')
        self.send.assert_not_called()
        self.now+=timedelta(seconds=121);watch.cycle()
        self.assertIn('REVISAR CONEXIÓN',self.send.call_args.args[0])
        self.verify.assert_not_called()

    def test_no_second_provider_request_if_first_response_reaches_opening(self):
        self.now=OPEN-timedelta(minutes=5)
        def verify(profile):self.now=OPEN;return dict(state='CURRENT')
        self.verify.side_effect=verify
        self.watch().cycle()
        self.verify.assert_called_once_with('data')
        self.assertNotIn('CONEXIONES VERIFICADAS',self.send.call_args.args[0])

    def test_unknown_or_future_authorization_age_never_invents_an_expiration(self):
        self.meta['data']={};self.meta['account']['authorization_started_at']=(self.now+timedelta(days=1)).isoformat()
        value=self.watch().cycle()
        self.send.assert_not_called()
        self.assertFalse(any(p['renewal_recommended'] for p in value['profiles'].values()))

    def test_publication_expiry_and_invalid_timestamp_do_not_claim_current(self):
        self.assertIsNone(current_watch(dict(purpose=PURPOSE,checked_at=(self.now-timedelta(seconds=120)).isoformat()),self.now))
        self.assertIsNone(current_watch(None,self.now))
        self.assertEqual(host_states(dict(checked_at=None),self.now),dict(data='UNKNOWN',account='UNKNOWN'))


class PreventivePanelTests(TestCase):
    def test_preventive_warning_does_not_override_live_authorization_or_make_network_calls(self):
        from streamlit.testing.v1 import AppTest
        def page():
            from real_schwab_connection_panel import render_schwab_connection_status
            render_schwab_connection_status()
        watch=dict(checked_at=OPEN.isoformat(),profiles={'data':dict(renewal_recommended=True)})
        with patch('real_schwab_connection_panel.preventive_status',return_value=watch),\
             patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='CURRENT',option_market_authorization_current=True)),\
             patch('schwab_reauthorization.receiver_ready',side_effect=AssertionError('NO_HIDDEN_NETWORK')):
            app=AppTest.from_function(page).run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(any('No necesitas reconectar' in e.value for e in app.success))
        self.assertTrue(any('Recordatorio preventivo opcional' in e.value for e in app.caption))

    def test_direct_reconnect_link_opens_controls_without_starting_oauth_or_receiver(self):
        from streamlit.testing.v1 import AppTest
        def page():
            from real_schwab_connection_panel import render_schwab_connection_status
            render_schwab_connection_status()
        with patch('real_schwab_connection_panel.preventive_status',return_value=None),\
             patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='CURRENT',option_market_authorization_current=True)),\
             patch('schwab_reauthorization.receiver_ready',return_value=False),\
             patch('schwab_reauthorization.prepare_receiver') as launch:
            app=AppTest.from_function(page);app.query_params['reconectar']='1';app.run(timeout=20)
            self.assertFalse(app.exception)
            self.assertEqual(len(app.button),2);launch.assert_not_called()
