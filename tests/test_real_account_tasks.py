"""Blocked broker reads cannot block UI or publish a different account choice."""
from threading import Event
from time import monotonic,sleep
from unittest import TestCase
from unittest.mock import Mock,patch
from real_account_tasks import AccountReadTask


class AccountReadTaskTests(TestCase):
    def finish(self,task):
        deadline=monotonic()+2
        while task.busy and monotonic()<deadline:sleep(.005)
        self.assertFalse(task.busy)
        return task.take_result()

    def test_slow_read_returns_immediately_and_repeated_click_cannot_queue_more(self):
        entered=Event();release=Event();reader=Mock()
        def load(reference):
            entered.set();release.wait(2)
        reader.load_snapshot.side_effect=load
        task=AccountReadTask()
        try:
            self.assertTrue(task.start(reader,'snapshot','chosen'))
            self.assertTrue(entered.wait(1))
            self.assertTrue(task.busy)
            self.assertIsNone(task.take_result())
            self.assertFalse(task.start(reader,'snapshot','other'))
            reader.load_snapshot.assert_called_once_with('chosen')
        finally:release.set()
        result=self.finish(task)
        self.assertEqual(result,dict(operation='snapshot',reference='chosen',error=False))
        self.assertIsNone(task.take_result())

    def test_inventory_never_chooses_a_first_account_implicitly(self):
        reader=Mock();reader.load_accounts.return_value=dict(state='ACCOUNTS_READABLE',choices=[dict(ref='one')])
        task=AccountReadTask();task.start(reader,'inventory')
        self.assertIsNone(self.finish(task)['reference'])
        reader.load_snapshot.assert_not_called()

    def test_inventory_refreshes_only_explicit_reference_still_linked(self):
        for reference,expected in [('one','one'),('gone',None)]:
            reader=Mock();reader.load_accounts.return_value=dict(state='ACCOUNTS_READABLE',choices=[dict(ref='one')])
            task=AccountReadTask();task.start(reader,'inventory',reference)
            self.assertEqual(self.finish(task)['reference'],expected)
            if expected:reader.load_snapshot.assert_called_once_with(reference)
            else:reader.load_snapshot.assert_not_called()

    def test_failed_inventory_and_private_errors_do_not_register_or_escape(self):
        reader=Mock();reader.load_accounts.side_effect=RuntimeError('PRIVATE_RESPONSE')
        task=AccountReadTask();task.start(reader,'inventory','chosen')
        result=self.finish(task)
        self.assertTrue(result['error']);self.assertNotIn('PRIVATE_RESPONSE',str(result))
        reader.load_snapshot.assert_not_called()

    def test_unconsumed_completion_cannot_be_overwritten_by_another_read(self):
        reader=Mock();task=AccountReadTask();task.start(reader,'snapshot','one')
        deadline=monotonic()+2
        while task.busy and monotonic()<deadline:sleep(.005)
        self.assertFalse(task.start(reader,'snapshot','two'))
        self.assertEqual(task.take_result()['reference'],'one')

    def test_changed_or_cleared_choice_discards_a_completed_read(self):
        from streamlit.testing.v1 import AppTest
        def page():
            import streamlit as st
            from unittest.mock import Mock
            from real_account_panel import _finish_account_read
            task=Mock();task.take_result.return_value=dict(operation='snapshot',reference='old',error=False)
            st.session_state['real_account_read_task']=task
            st.session_state['real_account_reader']=Mock()
            st.session_state['real_selected_account_ref']=None
            _finish_account_read()
        with patch('real_account_panel._register_account_read') as register:
            app=AppTest.from_function(page).run(timeout=20)
            self.assertFalse(app.exception);register.assert_not_called()


def slow_account_page():
    import streamlit as st
    from real_account_panel import render_real_account_panel
    render_real_account_panel()


class SlowAccountNavigationTests(TestCase):
    def test_blocked_identity_read_does_not_block_render_or_register_before_completion(self):
        from streamlit.testing.v1 import AppTest
        from real_account_readonly import AccountReadOnlySession
        from tests.test_real_account_readonly import client_fixture,NOW
        client=client_fixture();reader=AccountReadOnlySession(lambda:client,lambda:NOW)
        reference=reader.load_accounts()['choices'][0]['ref']
        entered=Event();release=Event();original=client.positions.return_value
        def positions(*args):entered.set();release.wait(5);return original
        client.positions.side_effect=positions
        with patch('real_live_control.register_selected_account') as register:
            app=AppTest.from_function(slow_account_page,default_timeout=2)
            app.session_state['real_account_reader']=reader
            app.run(timeout=2)
            try:
                app.selectbox(key='real_account_choice').select(reference).run(timeout=2)
                self.assertTrue(entered.wait(1));self.assertFalse(app.exception)
                self.assertTrue(any('Puedes seguir navegando' in e.value for e in app.info))
                self.assertTrue(app.button(key='real_accounts_connect').disabled)
                register.assert_not_called()
            finally:release.set()
            task=app.session_state['real_account_read_task'];deadline=monotonic()+2
            while task.busy and monotonic()<deadline:sleep(.005)
            app.run(timeout=2)
            self.assertFalse(app.exception)
            self.assertEqual(register.call_count,1,dict(snapshot=reader.snapshot,
                selected=app.session_state.get('real_selected_account_ref'),
                error=app.session_state.get('real_account_connection_error')))
