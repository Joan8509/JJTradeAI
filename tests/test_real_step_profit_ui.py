from unittest import TestCase
from streamlit.testing.v1 import AppTest
from tests.test_real_preparation_panel import page

class StepProfitUITests(TestCase):
    def prepared(self,revision):
        app=AppTest.from_function(page,default_timeout=20).run(timeout=20)
        runtime=app.session_state['real_execution_runtime'];runtime.can_arm.return_value=True
        runtime.status.return_value={'ready_to_arm':True,'blockers':[],'worker':{'step_profit_revision':revision}}
        app.multiselect(key='real_prep_symbols').set_value(['SLV']).run()
        app.selectbox(key='real_prep_common_target').select('STEP10').run()
        self.assertIn('Ganancia escalonada',app.selectbox(key='real_prep_common_target').options)
        app.button(key='real_prep_apply').click().run()
        return app,runtime
    def test_select_apply_and_activate_preserves_step_mode(self):
        app,runtime=self.prepared(2)
        self.assertEqual(len(app.exception),0);self.assertFalse(app.button(key='real_prep_activate').disabled)
        self.assertTrue(any('primer piso del +5%' in info.value for info in app.info))
        app.button(key='real_prep_activate').click().run()
        self.assertEqual(len(app.exception),0)
        self.assertEqual(runtime.arm.call_args.args[0],[{'symbol':'SLV','quantity':1,'target':'STEP10'}])
        self.assertTrue(runtime.arm.call_args.kwargs['first_entry_only'])
        self.assertFalse(runtime.arm.call_args.kwargs['repeat_new_signals'])
    def test_old_executor_cannot_activate_new_mode(self):
        app,runtime=self.prepared(1)
        self.assertTrue(app.button(key='real_prep_activate').disabled);runtime.arm.assert_not_called()
