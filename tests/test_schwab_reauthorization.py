import unittest
from unittest.mock import Mock, patch
import schwab_reauthorization as reconnect
from real_schwab_connection_panel import connection_states


class ReauthorizationTests(unittest.TestCase):
    def setUp(self):
        reconnect._launches.clear()

    def test_existing_ready_receiver_does_not_start_another(self):
        with patch.object(reconnect, 'receiver_ready', return_value=True), patch.object(reconnect.subprocess, 'Popen') as launch:
            self.assertEqual(reconnect.prepare_receiver('data'), 'READY')
            launch.assert_not_called()

    def test_start_is_hidden_fixed_profile_and_repeat_click_is_idempotent(self):
        child = Mock(); child.poll.return_value = None
        with patch.object(reconnect, 'receiver_ready', return_value=False), patch.object(reconnect.sys, 'platform', 'win32'), patch.object(reconnect.socket, 'create_connection', side_effect=OSError), patch.object(reconnect.subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True), patch.object(reconnect.subprocess, 'Popen', return_value=child) as launch:
            self.assertEqual(reconnect.prepare_receiver('data'), 'STARTING')
            self.assertEqual(reconnect.prepare_receiver('data'), 'STARTING')
            launch.assert_called_once()
            args, kwargs = launch.call_args
            self.assertIn('start_schwab_local_https.ps1', args[0][3])
            self.assertEqual(args[0][-2:], ['-DurationSeconds', '1800'])
            self.assertEqual(kwargs['creationflags'], 0x08000000)

    def test_occupied_wrong_receiver_is_not_replaced(self):
        with patch.object(reconnect, 'receiver_ready', return_value=False), patch.object(reconnect.sys, 'platform', 'win32'), patch.object(reconnect.socket, 'create_connection') as connection, patch.object(reconnect.subprocess, 'Popen') as launch:
            self.assertEqual(reconnect.prepare_receiver('account'), 'UNAVAILABLE')
            connection.assert_called_once_with(('127.0.0.1', 8186), timeout=.2)
            launch.assert_not_called()

    def test_completed_helper_is_not_reported_as_still_starting(self):
        self.assertFalse(reconnect.receiver_launch_finished('data'))
        child=Mock();child.poll.return_value=None;reconnect._launches['data']=child
        self.assertFalse(reconnect.receiver_launch_finished('data'))
        child.poll.return_value=2
        self.assertTrue(reconnect.receiver_launch_finished('data'))

    def test_arbitrary_profile_rejected_before_any_call(self):
        with patch.object(reconnect, 'receiver_ready') as probe:
            with self.assertRaises(KeyError):reconnect.prepare_receiver('other.ps1')
            probe.assert_not_called()

    def test_authorization_failure_is_not_a_price_or_account_failure(self):
        self.assertEqual(connection_states(dict(account_current=True, blockers=['LIVE_OPTION_DATA_REAUTHORIZE'])), ('REAUTHORIZE', 'CURRENT'))
        self.assertEqual(connection_states({}, 'REAUTHORIZATION_REQUIRED'), ('UNKNOWN', 'REAUTHORIZE'))
        self.assertEqual(connection_states({}), ('UNKNOWN', 'UNKNOWN'))
        self.assertEqual(connection_states(dict(account_current=False,account_authorization_state='CURRENT')),('UNKNOWN','CURRENT'))
        self.assertEqual(connection_states(dict(blockers=['LIVE_ACCOUNT_REAUTHORIZE'])),('UNKNOWN','REAUTHORIZE'))
        self.assertEqual(connection_states(dict(account_current=True,account_authorization_state='UNKNOWN')),('UNKNOWN','UNKNOWN'))

    def test_links_are_separate_loopback_profiles(self):
        self.assertEqual(reconnect.start_url('data'), 'https://127.0.0.1:8182/schwab/start')
        self.assertEqual(reconnect.start_url('account'), 'https://127.0.0.1:8186/schwab/start')

    def test_health_only_receiver_never_exposes_login_link(self):
        response = Mock(status=200)
        response.read.return_value = b'LOCAL_RECEIVER_READY; real_orders_enabled=false; authorization_enabled=false'
        context = Mock(); context.__enter__ = Mock(return_value=response); context.__exit__ = Mock(return_value=False)
        opener = Mock(); opener.open.return_value = context
        with patch.object(reconnect, 'build_opener', return_value=opener):
            self.assertFalse(reconnect.receiver_ready('data'))
            opener.open.assert_called_once_with('https://127.0.0.1:8182/schwab/health', timeout=1)

    def test_stale_authorization_success_is_not_displayed_as_current(self):
        from datetime import datetime, timezone, timedelta
        from real_schwab_connection_panel import current_status
        old = dict(purpose='REAL_HOST_STATUS_V1', checked_at=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat(), account_current=True, option_market_authorization_current=True)
        with patch('real_live_storage.load_display_document', return_value=old):
            self.assertEqual(current_status(), {})


def panel_page():
    import builtins
    from unittest.mock import patch
    from real_schwab_connection_panel import render_schwab_connection_status
    original = builtins.__import__
    def lightweight(name, *args, **kwargs):
        if name in ('numpy', 'pandas'):
            raise AssertionError('Connection status must not load analysis modules')
        return original(name, *args, **kwargs)
    with patch.object(builtins, '__import__', side_effect=lightweight), patch('real_schwab_connection_panel.current_status', return_value=dict(account_current=True, blockers=['LIVE_OPTION_DATA_REAUTHORIZE'])), patch('schwab_reauthorization.prepare_receiver', return_value='READY'), patch('schwab_reauthorization.receiver_ready', return_value=True):
        render_schwab_connection_status()


class ReauthorizationPanelTests(unittest.TestCase):
    def test_closed_reconnect_panel_never_probes_local_https_while_navigating(self):
        from streamlit.testing.v1 import AppTest
        def page():
            from real_schwab_connection_panel import render_schwab_connection_status
            render_schwab_connection_status()
        with patch('real_schwab_connection_panel.current_status',return_value=dict(account_authorization_state='CURRENT',option_market_authorization_current=True)),\
             patch('schwab_reauthorization.receiver_ready',side_effect=AssertionError('NO_HIDDEN_NETWORK')) as probe:
            app=AppTest.from_function(page).run(timeout=20)
            self.assertFalse(app.exception)
            probe.assert_not_called()

    def test_verified_existing_receivers_show_direct_links_without_another_prepare_click(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_function(panel_page, default_timeout=25).run()
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any('compras automáticas están bloqueadas' in item.value for item in app.error))
        self.assertEqual(len(app.get('link_button')), 1)
        self.assertEqual(len(app.button),0)
        self.assertTrue(any('navegador de la VPS' in item.value for item in app.caption))
