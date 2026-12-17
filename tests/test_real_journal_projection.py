"""Current journal projections retain authority, isolation and both guards."""
from contextlib import contextmanager
from copy import deepcopy
import json,tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import real_live_storage as storage
from real_order_ledger import RealOrderStore,RealOrderLedger,RealOrderBlocked,PURPOSE
from schwab_connection import SchwabError

BINDING='a'*64
SID='S-1-5-21-500'

class Store(RealOrderStore):
    def __init__(self,path):self.path=path;self.held=False
    def _owner(self):return SID
    @contextmanager
    def locked(self):
        self.held=True
        try:yield
        finally:self.held=False
    def load_owned_requests(self,binding):
        assert self.held,'journal lock omitted'
        return super().load_owned_requests(binding)

class JournalProjectionTests(TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/'journal';self.store=Store(self.path)
        self.ledger=RealOrderLedger(lambda:self.store)
        self.doc=dict(purpose=PURPOSE,owner_sid=SID,format=1,events=[{'state':'HISTORY'}],requests={
            'one':dict(id='one',account=BINDING,state='SUBMITTING',fills={},nested={'x':[1]}),
            'hold':dict(id='hold',account=BINDING,external_close_hold=['MANUAL']),
            'other':dict(id='other',account='b'*64,state='UNCERTAIN')})
        self.write()
        self.decrypt=self.enterContext(patch('telegram_alerts._protect',side_effect=lambda value,**kw:value))
        self.enterContext(patch.dict(storage._decoded_publications,{},clear=True))
    def write(self):self.path.write_bytes(json.dumps(self.doc).encode())
    def test_current_rows_preserve_holds_and_all_states(self):
        self.assertEqual(self.ledger.requests(BINDING),[self.doc['requests']['one'],self.doc['requests']['hold']])
    def test_changed_bytes_are_read_after_first_guard(self):
        self.ledger.requests(BINDING)
        self.doc['requests']['one']['state']='UNCERTAIN';self.write()
        self.assertEqual(self.ledger.requests(BINDING)[0]['state'],'UNCERTAIN')
        self.assertEqual(self.decrypt.call_count,2)
    def test_same_bytes_only_skip_decryption_not_read_or_owner(self):
        original=Path.read_bytes
        with patch.object(self.store,'_owner',wraps=self.store._owner) as owner,patch.object(Path,'read_bytes',autospec=True,side_effect=original) as reads:
            self.ledger.requests(BINDING);self.ledger.requests(BINDING)
        self.assertEqual(owner.call_count,2);self.assertEqual(reads.call_count,2)
        self.assertEqual(self.decrypt.call_count,1)
    def test_returned_nested_rows_cannot_mutate_next_read(self):
        rows=self.ledger.requests(BINDING);rows[0]['nested']['x'].append(2);rows[1]['external_close_hold'].clear()
        self.assertEqual(self.ledger.requests(BINDING)[0]['nested']['x'],[1])
        self.assertEqual(self.ledger.requests(BINDING)[1]['external_close_hold'],['MANUAL'])
    def test_full_load_remains_isolated_from_projection(self):
        doc=self.store.load();doc['requests']['one']['state']='FILLED';doc['events'].clear()
        self.assertEqual(self.ledger.requests(BINDING)[0]['state'],'SUBMITTING')
        self.assertEqual(len(self.store.load()['events']),1)
    def test_no_fallback_after_current_file_read_failure(self):
        self.ledger.requests(BINDING)
        with patch.object(Path,'read_bytes',side_effect=PermissionError('SYNTHETIC')):
            with self.assertRaises(PermissionError):self.ledger.requests(BINDING)
    def test_changed_current_owner_rejects_cached_document(self):
        self.ledger.requests(BINDING)
        with patch.object(self.store,'_owner',return_value='S-1-5-21-OTHER-500'):
            with self.assertRaisesRegex(SchwabError,'VAULT_IDENTITY_MISMATCH'):self.ledger.requests(BINDING)
    def test_invalid_journal_shape_rejects_each_current_publication(self):
        self.ledger.requests(BINDING)
        for key,value in [('purpose','OTHER'),('events',{}),('requests',[])]:
            old=deepcopy(self.doc[key]);self.doc[key]=value;self.write()
            with self.assertRaisesRegex(RealOrderBlocked,'ORDER_JOURNAL_INVALID'):self.ledger.requests(BINDING)
            self.doc[key]=old
    def test_archival_events_not_copied_or_removed(self):
        self.ledger.requests(BINDING)
        class NoCopy(dict):
            def __deepcopy__(self,memo):raise AssertionError('HISTORY_COPIED')
        key=next(iter(storage._decoded_publications));cached=storage._decoded_publications[key][2]
        cached['events'].append(NoCopy(state='HISTORY'))
        self.assertEqual(len(self.ledger.requests(BINDING)),2)
        self.assertEqual(len(cached['events']),2)
    def test_absent_journal_stays_empty_without_reviving_cache(self):
        self.ledger.requests(BINDING);self.path.unlink()
        self.assertEqual(self.ledger.requests(BINDING),[])
