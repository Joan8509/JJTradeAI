"""Clear connection actions, independent of trading readiness and old notices."""
from unittest import TestCase
from unittest.mock import patch
from streamlit.testing.v1 import AppTest
from real_schwab_connection_panel import connection_summary,current_account_error
from datetime import datetime,timezone,timedelta


def page():
    from real_schwab_connection_panel import render_schwab_connection_status
    render_schwab_connection_status()


class ConnectionClarityTests(TestCase):
    def test_both_current_explicitly_require_no_reconnection(self):
        s=connection_summary('CURRENT','CURRENT')
        self.assertEqual(s['severity'],'success');self.assertFalse(s['required'])
        self.assertIn('No necesitas reconectar',s['text'])

    def test_each_missing_profile_is_named_exactly(self):
        for data,account,required in (('CURRENT','REAUTHORIZE',['account']),
             ('REAUTHORIZE','CURRENT',['data']),('REAUTHORIZE','REAUTHORIZE',['account','data'])):
            s=connection_summary(data,account)
            self.assertEqual(s['required'],required);self.assertEqual(s['severity'],'error')
            for profile in required:self.assertIn('JJTradeAI-'+('Cuenta' if profile=='account' else 'Datos'),s['text'])

    def test_unknown_does_not_claim_expiry_or_current(self):
        for data,account in (('UNKNOWN','CURRENT'),('CURRENT','UNKNOWN'),('UNKNOWN','UNKNOWN')):
            s=connection_summary(data,account)
            self.assertEqual(s['severity'],'info');self.assertEqual(s['required'],[])
            self.assertIn('Comprobando',s['text']);self.assertNotIn('están autorizadas',s['text'])

    def run_panel(self,status,watch=None):
        with patch('real_schwab_connection_panel.current_status',return_value=status),\
             patch('real_schwab_connection_panel.current_plan',return_value=None),\
             patch('real_schwab_connection_panel.preventive_status',return_value=watch),\
             patch('schwab_reauthorization.receiver_ready',return_value=True) as probe:
            app=AppTest.from_function(page).run(timeout=25)
            self.assertFalse(app.exception)
            return app,probe.call_args_list

    def test_only_missing_account_has_a_login_link(self):
        app,calls=self.run_panel(dict(account_authorization_state='REAUTHORIZE',option_market_authorization_current=True))
        self.assertEqual(len(app.get('link_button')),1)
        self.assertEqual(calls[0].args,('account',))
        self.assertTrue(any('Datos ya está autorizada' in c.value for c in app.caption))

    def test_only_missing_data_has_a_login_link(self):
        app,calls=self.run_panel(dict(account_authorization_state='CURRENT',blockers=['LIVE_OPTION_DATA_REAUTHORIZE']))
        self.assertEqual(len(app.get('link_button')),1)
        self.assertEqual(calls[0].args,('data',))

    def test_age_reminder_cannot_request_reconnection_when_authorized(self):
        watch=dict(checked_at='2026-12-14T12:00:00+00:00',profiles=dict(
            data=dict(renewal_recommended=True),account=dict(renewal_recommended=True)))
        app,calls=self.run_panel(dict(account_authorization_state='CURRENT',option_market_authorization_current=True,ready_to_arm=True),watch)
        self.assertFalse(app.error);self.assertFalse(app.warning);self.assertFalse(app.button)
        self.assertFalse(calls)
        self.assertTrue(any('No necesitas reconectar' in s.value for s in app.success))
        self.assertTrue(any('opcional' in c.value for c in app.caption))

    def test_old_account_tab_error_cannot_become_new_reconnection_request(self):
        now=datetime(2026,12,14,13,tzinfo=timezone.utc)
        for seconds in (5,60,-1):
            old=dict(state='REAUTHORIZATION_REQUIRED',checked_at=(now-timedelta(seconds=seconds)).isoformat())
            self.assertIsNone(current_account_error(old,{},now=now))
        fresh=dict(state='REAUTHORIZATION_REQUIRED',checked_at=now.isoformat())
        self.assertEqual(current_account_error(fresh,{},now=now),'REAUTHORIZATION_REQUIRED')
        self.assertIsNone(current_account_error(fresh,dict(account_authorization_state='CURRENT'),now=now))
        self.assertIsNone(current_account_error(dict(state='REAUTHORIZATION_REQUIRED'),{},now=now))

    def test_account_tab_old_failure_does_not_contradict_fresh_authorization(self):
        def account_error():
            from real_account_panel import _render_read_failure
            _render_read_failure('REAUTHORIZATION_REQUIRED')
        with patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='CURRENT')):
            app=AppTest.from_function(account_error).run(timeout=25)
        self.assertFalse(app.exception);self.assertFalse(app.warning)
        self.assertTrue(any('ya está autorizada' in x.value for x in app.info))

    def test_account_tab_still_reports_confirmed_missing_authorization(self):
        def account_error():
            from real_account_panel import _render_read_failure
            _render_read_failure('REAUTHORIZATION_REQUIRED')
        with patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='REAUTHORIZE')):
            app=AppTest.from_function(account_error).run(timeout=25)
        self.assertFalse(app.exception);self.assertTrue(app.warning)

    def test_account_readiness_failure_is_not_authorization_expiry(self):
        app,calls=self.run_panel(dict(account_authorization_state='CURRENT',option_market_authorization_current=True,
            ready_to_arm=False,blockers=['LIVE_ACCOUNT_NOT_CURRENT']))
        self.assertTrue(any('No necesitas reconectar' in s.value for s in app.success))
        self.assertTrue(any('lectura de cuenta' in s.value for s in app.warning))
        self.assertFalse(calls)
