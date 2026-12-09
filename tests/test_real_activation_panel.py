from unittest import TestCase
from streamlit.testing.v1 import AppTest


def page():
    import streamlit as st
    from unittest.mock import Mock
    from real_activation_panel import render_real_activation_status
    st.session_state['real_execution_runtime']=Mock()
    render_real_activation_status()


class ActivationPanelTests(TestCase):
    def test_parameter_information_does_not_need_a_server_roundtrip_or_second_status(self):
        app=AppTest.from_function(page,default_timeout=20).run()
        self.assertFalse(app.exception)
        self.assertTrue(any('El estado operativo actualizado aparece arriba' in item.value for item in app.caption))
        self.assertTrue(any('20%' in item.value for item in app.markdown))
        runtime=app.session_state['real_execution_runtime']
        runtime.can_arm.assert_not_called();runtime.status.assert_not_called()
        runtime.display_status.assert_not_called()
