"""Historical alert is context, never an authorization or activation grant."""
from datetime import datetime,timezone,timedelta
from unittest import TestCase
from unittest.mock import patch
from schwab_connection_notice import notice_context

NOW=datetime(2026,12,8,12,30,tzinfo=timezone.utc)
AT='2026-12-08T08:00:56.697180+00:00'


def record(kind='check_failed',state='SENT'):
    item=dict(state=state,at=AT)
    return dict(checked_at=NOW.isoformat(),last_notice=item,notices={kind+':2026-12-08:HASH':dict(item)})


class NoticeContextTests(TestCase):
    def test_failed_check_and_valid_connections_explain_recovery(self):
        result=notice_context(record(),dict(data='CURRENT',account='CURRENT'),now=NOW)
        self.assertEqual(result['state'],'RESOLVED')
        self.assertIn('03:00:56 ET',result['text'])
        self.assertIn('no se pudo comprobar',result['text'])
        self.assertIn('no hay una reconexión pendiente',result['text'])

    def test_current_reauthorization_cannot_be_hidden_by_prior_notice(self):
        result=notice_context(record(),dict(data='CURRENT',account='REAUTHORIZE'),now=NOW)
        self.assertEqual(result['state'],'PENDING');self.assertEqual(result['severity'],'warning')

    def test_unknown_current_host_cannot_reuse_watcher_success(self):
        value=record();value['profiles']=dict(data=dict(state='CURRENT'),account=dict(state='CURRENT'))
        result=notice_context(value,{},now=NOW)
        self.assertEqual(result['state'],'UNKNOWN');self.assertNotIn('están autorizadas',result['text'])

    def test_reauthorization_that_recovered_has_distinct_original_message(self):
        result=notice_context(record('authorization'),dict(data='CURRENT',account='CURRENT'),now=NOW)
        self.assertIn('se solicitó renovar',result['text']);self.assertEqual(result['state'],'RESOLVED')

    def test_preventive_age_reminder_is_not_a_connection_outage(self):
        self.assertIsNone(notice_context(record('reminder'),dict(data='CURRENT',account='CURRENT'),now=NOW))

    def test_undelivered_invalid_or_future_notices_do_not_invent_history(self):
        for state in ('CLAIMED','UNCONFIRMED','RETRY_AFTER'):
            self.assertIsNone(notice_context(record(state=state),{},now=NOW))
        for value in (None,{},dict(last_notice=None),dict(last_notice=dict(state='SENT',at=None)),dict(last_notice=dict(state='SENT',at='bad'))):
            self.assertIsNone(notice_context(value,{},now=NOW))
        self.assertIsNone(notice_context(record(),{},now=NOW-timedelta(days=1)))


class NoticePanelTests(TestCase):
    def test_dashboard_explains_recovered_telegram_notice_without_network(self):
        from streamlit.testing.v1 import AppTest
        def page():
            from real_schwab_connection_panel import render_schwab_connection_status
            render_schwab_connection_status()
        with patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='CURRENT',option_market_authorization_current=True)),\
             patch('real_schwab_connection_panel.preventive_status',return_value=record()),\
             patch('schwab_reauthorization.receiver_ready',side_effect=AssertionError('NO_NETWORK')):
            app=AppTest.from_function(page).run(timeout=20)
        self.assertFalse(app.exception)
        self.assertTrue(any('Aviso de Telegram' in e.value and 'no hay una reconexión pendiente' in e.value for e in app.info))
        self.assertFalse(any('bloqueadas hasta reconectar' in e.value for e in app.error))

    def test_preparation_names_account_authorization_and_does_not_arm(self):
        from streamlit.testing.v1 import AppTest
        from tests.test_real_preparation_panel import page
        app=AppTest.from_function(page,default_timeout=20).run()
        runtime=app.session_state['real_execution_runtime']
        # Contradictory display readiness must not hide explicit reauthorization.
        runtime.can_arm.return_value=True
        runtime.status.return_value=dict(ready_to_arm=True,account_authorization_state='REAUTHORIZE',blockers=['LIVE_ACCOUNT_REAUTHORIZE'])
        app.multiselect(key='real_prep_symbols').set_value(['AMZN']).run()
        self.assertFalse(app.exception)
        self.assertTrue(any('Falta renovar la autorización de JJTradeAI-Cuenta' in e.value for e in app.warning))
        self.assertTrue(app.button(key='real_prep_activate').disabled)
        runtime.arm.assert_not_called()
