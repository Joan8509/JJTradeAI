from datetime import datetime,timezone,timedelta
from unittest import TestCase
from real_readiness import readiness

NOW=datetime(2026,11,20,15,tzinfo=timezone.utc)


class ReadinessTests(TestCase):
    def status(self,**kwargs):return dict(ready_to_arm=True,blockers=[],**kwargs)
    def plan(self,**kwargs):
        p=dict(session_open=(NOW-timedelta(minutes=30)).isoformat(),session_close=(NOW+timedelta(hours=5)).isoformat(),paused=False,entry_consumed=False,rows=[dict(symbol='IWM',state='ARMED')])
        return dict(p,**kwargs)

    def test_connected_does_not_claim_a_queue_has_been_activated(self):
        self.assertEqual(readiness(self.status(),None,now=NOW)['state'],'PREPARE')
        self.assertEqual(readiness(self.status(),self.plan(),now=NOW)['state'],'ARMED')

    def test_pause_consumption_and_session_are_separate_from_connection(self):
        self.assertEqual(readiness(self.status(),self.plan(paused=True),now=NOW)['state'],'PAUSED')
        self.assertEqual(readiness(self.status(),self.plan(entry_consumed=True),now=NOW)['state'],'CONSUMED')
        self.assertEqual(readiness(self.status(),self.plan(session_close=(NOW-timedelta(minutes=1)).isoformat()),now=NOW)['state'],'FINISHED')
        text=readiness(self.status(),self.plan(session_open=(NOW+timedelta(hours=1)).isoformat()),now=NOW)['text']
        self.assertIn('esperando la apertura',text)

    def test_expired_account_identifies_exact_connection_and_action(self):
        result=readiness(dict(ready_to_arm=False,blockers=['LIVE_ACCOUNT_REAUTHORIZE']),self.plan(),now=NOW)
        self.assertEqual(result['state'],'BLOCKED')
        self.assertIn('JJTradeAI-Cuenta',result['action'])

    def test_unhealthy_monitor_overrules_inconsistent_ready_flag(self):
        result=readiness(self.status(worker=dict(entries_current=False)),self.plan(),now=NOW)
        self.assertEqual(result['state'],'BLOCKED')
        self.assertIn('monitor de entradas',result['text'])

    def test_dead_collector_never_shows_armed_even_with_current_account_and_workers(self):
        result=readiness(self.status(collector_health=dict(current=False,state='DETENIDO')),self.plan(),now=NOW)
        self.assertEqual(result['state'],'BLOCKED');self.assertIn('receptor de precios',result['text'])

    def test_zero_settled_funds_explains_without_requesting_reauthorization(self):
        result=readiness(self.status(budget=dict(available='0')),self.plan(),now=NOW)
        self.assertEqual(result['state'],'FUNDS')
        self.assertNotIn('reconect',result['action'])

    def test_unknown_or_bad_documents_never_show_ready(self):
        self.assertEqual(readiness({},self.plan(),now=NOW)['state'],'WAITING')
        self.assertEqual(readiness(self.status(),False,now=NOW)['state'],'WAITING')
        self.assertEqual(readiness(self.status(),dict(rows=None),now=NOW)['state'],'WAITING')
        self.assertEqual(readiness(dict(ready_to_arm=False,blockers=['unknown secret text']),self.plan(),now=NOW)['state'],'BLOCKED')
        self.assertNotIn('secret',str(readiness(dict(blockers=['unknown secret text']),now=NOW)))

    def test_pending_order_never_prompts_another_activation(self):
        result=readiness(self.status(),self.plan(entry_owner='reserved'),now=NOW)
        self.assertEqual(result['state'],'IN_PROGRESS')
        self.assertNotIn('Activar',result['action'])
