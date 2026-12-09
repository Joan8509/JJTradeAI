from unittest import TestCase
from streamlit.testing.v1 import AppTest


def page():
    import streamlit as st
    import builtins
    from unittest.mock import patch
    import dashboard_entry
    def render(brand):
        brand();st.subheader('Operar en Real');st.caption('Contenido REAL listo')
    original=builtins.__import__
    def guarded(name,*args,**kwargs):
        if name in ('pandas','analysis_pipeline','assessment_service','market_store'):
            raise AssertionError('REAL loaded unnecessary analysis: '+name)
        return original(name,*args,**kwargs)
    with patch.object(builtins,'__import__',side_effect=guarded),patch.object(dashboard_entry,'render_operating_mode',side_effect=render):
        st.session_state['fast_handled']=dashboard_entry.render_fast_entry()


class DashboardEntryTests(TestCase):
    def test_real_renders_with_analysis_imports_blocked(self):
        app=AppTest.from_function(page,default_timeout=20)
        app.query_params['modo']='real';app.run(timeout=20)
        self.assertFalse(app.exception);self.assertTrue(app.session_state['fast_handled'])
        self.assertIn('Operar en Real',[s.value for s in app.subheader])

    def test_simulation_continues_to_original_app(self):
        app=AppTest.from_function(page,default_timeout=20)
        app.query_params['modo']='simulacion';app.run(timeout=20)
        self.assertFalse(app.exception);self.assertFalse(app.session_state['fast_handled'])
        self.assertEqual(len(app.subheader),0)
