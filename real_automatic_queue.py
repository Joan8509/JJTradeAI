"""Encrypted daily REAL queue, separate from automatic simulation.

The host must supply a verified execution service and a current strategy/quote
provider. Constructors do no I/O and do not start threads. A durable queue
claim precedes entry; an interrupted claim is never automatically retried.
"""
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import secrets
import time
from threading import RLock

from real_order_ledger import RealOrderBlocked, TERMINAL, UNCERTAIN
from real_trade_preparation import normalize_rows, _binding
from schwab_connection import aware
from real_live_storage import RealEncryptedStore as EncryptedSchwabStore,load_display_document
from real_entry_latency import phase

PURPOSE='REAL_AUTOMATIC_QUEUE_V1'
CURRENT_PLAN_READ_REVISION=1
SCHEDULING_PUBLICATION_REVISION=1
UNSENT_CLEANUP_REVISION=1


class RealAutomationStore(EncryptedSchwabStore):
    reuse_identical_publication=True
    def __init__(self):
        self.path=Path(__file__).resolve().parent/'exports/private_runtime/real_automation.dpapi'


class RealAutomaticQueue:
    def __init__(self, *, store_factory=RealAutomationStore, clock=lambda:datetime.now(timezone.utc)):
        self.store_factory=store_factory;self.clock=clock;self._lock=RLock()
        # Process-local proof only. A restart or an ambiguous send must never
        # turn a durable SUBMITTING claim into permission to buy again.
        self._unsent_cleanup={}

    def _finish_unsent_cleanup(self,binding,execution):
        if not self._unsent_cleanup:return
        for token,owner in tuple(self._unsent_cleanup.items()):
            account,plan_id,row_id,key=token
            if account!=binding or owner is not execution:continue
            # The preparing call already returned RealEntryNotDispatched and
            # the original handler proved there was no journal row. Re-read
            # now: a newly discovered request defeats this narrow proof.
            journal=execution.ledger.requests(binding)
            if not isinstance(journal,list):continue
            if any(r.get('intent')==key or (r.get('entry_signal') or {}).get('key')==key for r in journal):
                self._unsent_cleanup.pop(token,None);continue
            def release(plan,row):
                # Respect a successful-but-unacknowledged prior cleanup, a
                # removal, a later claim, manual intervention or another plan.
                if (row.get('state')!='SUBMITTING' or row.get('claim')!=key
                        or row.get('request_id') or row.get('pending_retry_of')
                        or key not in row.get('used_signals',[])
                        or plan.get('entry_consumed')
                        or (plan.get('first_entry_only') and plan.get('entry_owner')!=row_id)):
                    return
                expired=aware(self.clock())>=aware(datetime.fromisoformat(plan['session_close']))
                row.update(state='EXPIRED' if expired else 'PAUSED' if plan['paused'] else 'ARMED',
                    claim=None,local_cleanup_at=aware(self.clock()).isoformat(),
                    local_cleanup_reason='PREPARATION_FAILED_BEFORE_DISPATCH')
                # Keep the original signal spent. This recovery releases the
                # queue; it does not retry a historical pulse or reset clocks.
                if plan.get('first_entry_only'):plan['entry_owner']=None
            try:self._change(binding,plan_id,row_id,release)
            except RealOrderBlocked as error:
                if str(error)!='LIVE_QUEUE_CHANGED':raise
            except StopIteration:pass # selected row was removed/replaced
            self._unsent_cleanup.pop(token,None)

    @staticmethod
    def _document(store):
        doc=store.load() if store.path.exists() else dict(purpose=PURPOSE,profiles={})
        if doc.get('purpose')!=PURPOSE or not isinstance(doc.get('profiles'),dict):
            raise RealOrderBlocked('LIVE_QUEUE_INVALID')
        return doc

    def read(self,binding):
        _binding(binding);store=self.store_factory()
        with store.locked():return deepcopy(self._document(store)['profiles'].get(binding))

    def read_current(self,binding):
        """Fresh locked plan for scheduling, without copying archival history.

        History stays intact in the encrypted document and the full read/UI.
        This is not a cache and cannot authorize a claim from an old plan.
        """
        _binding(binding);store=self.store_factory()
        with store.locked():
            plan=self._document(store)['profiles'].get(binding)
            return deepcopy({k:v for k,v in plan.items() if k!='history'}) if plan else None

    def read_for_scheduling(self,binding):
        """Fresh atomic publication, advisory only; every claim still locks anew."""
        _binding(binding);store=self.store_factory()
        try:doc=load_display_document(store)
        except FileNotFoundError:return None
        if doc.get('purpose')!=PURPOSE or not isinstance(doc.get('profiles'),dict):
            raise RealOrderBlocked('LIVE_QUEUE_INVALID')
        plan=doc['profiles'].get(binding)
        return deepcopy({k:v for k,v in plan.items() if k!='history'}) if plan else None

    def arm(self,binding,rows,*,session_open,session_close,execution_ready,repeat_new_signals=True,first_entry_only=False):
        """Only an explicit UI action may arm a verified, connected executor."""
        _binding(binding);rows=normalize_rows(rows)
        if type(repeat_new_signals) is not bool:raise RealOrderBlocked('LIVE_REPEAT_SELECTION_INVALID')
        if type(first_entry_only) is not bool:raise RealOrderBlocked('LIVE_FIRST_ENTRY_SELECTION_INVALID')
        if first_entry_only:repeat_new_signals=False
        start=aware(session_open);end=aware(session_close);now=aware(self.clock())
        if start>=end or now>=end:raise RealOrderBlocked('LIVE_QUEUE_SESSION_INVALID')
        if execution_ready() is not True:raise RealOrderBlocked('LIVE_EXECUTOR_NOT_VERIFIED')
        store=self.store_factory()
        with store.locked():
            doc=self._document(store);old=doc['profiles'].get(binding)
            if old and any(r['state'] not in ('PAUSED','EXPIRED','COMPLETED','EXCLUDED_FIRST_ENTRY','REMOVED') for r in old['rows']):
                raise RealOrderBlocked('LIVE_QUEUE_ALREADY_EXISTS')
            # Keep the prior plan/audit; arming is never a destructive reset.
            history=(old.get('history',[])+[{k:v for k,v in old.items() if k!='history'}]) if old else []
            plan=dict(id=secrets.token_hex(16),armed_at=now.isoformat(),session_open=start.isoformat(),
                session_close=end.isoformat(),paused=False,history=history,
                first_entry_only=first_entry_only,entry_owner=None,entry_consumed=False,
                winning_symbol=None,winning_request_id=None,
                rows=[dict(r,id=secrets.token_hex(16),state='ARMED',repeat_new_signals=repeat_new_signals,
                    request_id=None,claim=None,used_signals=[],completed_at=None) for r in rows])
            doc['profiles'][binding]=plan;store.save(doc)
            return deepcopy(plan)

    def pause(self,binding):
        """Stop new entries; never disables exit monitoring or deletes history."""
        _binding(binding);store=self.store_factory()
        with store.locked():
            doc=self._document(store);plan=doc['profiles'].get(binding)
            if not plan:return None
            plan['paused']=True
            for row in plan['rows']:
                row['repeat_new_signals']=False
                if row['state']=='ARMED':row['state']='PAUSED'
            store.save(doc);return deepcopy(plan)

    def _change(self,binding,plan_id,row_id,change):
        store=self.store_factory()
        with store.locked():
            doc=self._document(store);plan=doc['profiles'].get(binding)
            if not plan or plan['id']!=plan_id:raise RealOrderBlocked('LIVE_QUEUE_CHANGED')
            row=next(r for r in plan['rows'] if r['id']==row_id)
            result=change(plan,row);store.save(doc)
            return deepcopy(result)

    def resume(self,binding,plan_id,*,execution_ready):
        """Explicitly resume only untouched paused rows in the same daily plan.

        Keep the original signal boundary, used signals, claims and first-fill
        decision. This does not create a new plan or renew any signal lifetime.
        """
        _binding(binding)
        if execution_ready() is not True:raise RealOrderBlocked('LIVE_EXECUTOR_NOT_VERIFIED')
        store=self.store_factory()
        with store.locked():
            doc=self._document(store);plan=doc['profiles'].get(binding)
            if not plan or plan['id']!=plan_id:raise RealOrderBlocked('LIVE_QUEUE_CHANGED')
            if not plan['paused']:raise RealOrderBlocked('LIVE_QUEUE_NOT_PAUSED')
            if aware(self.clock())>=aware(datetime.fromisoformat(plan['session_close'])):
                raise RealOrderBlocked('LIVE_QUEUE_SESSION_INVALID')
            if plan.get('entry_consumed') or plan.get('entry_owner') or any(
                    r['state'] in ('SUBMITTING','ORDER_SENT','REQUIRES_REVIEW') for r in plan['rows']):
                raise RealOrderBlocked('LIVE_FIRST_ENTRY_RESERVED')
            pending=[r for r in plan['rows'] if r['state']=='PAUSED' and not r.get('claim') and not r.get('request_id')]
            if not pending:raise RealOrderBlocked('LIVE_NO_PAUSED_COMPANIES')
            for row in pending:row.update(state='ARMED',repeat_new_signals=False)
            plan.update(paused=False,resumed_at=aware(self.clock()).isoformat())
            store.save(doc);return deepcopy(plan)

    def remove_waiting(self,binding,plan_id):
        """Atomically remove all unclaimed waiting rows; never cancel an order."""
        _binding(binding);store=self.store_factory()
        with store.locked():
            doc=self._document(store);plan=doc['profiles'].get(binding)
            if not plan or plan['id']!=plan_id:raise RealOrderBlocked('LIVE_QUEUE_CHANGED')
            now=aware(self.clock()).isoformat()
            for row in plan['rows']:
                if (row['state'] in ('ARMED','PAUSED') and not row.get('request_id') and
                        not row.get('claim') and plan.get('entry_owner')!=row['id']):
                    row.update(state='REMOVED',repeat_new_signals=False,removed_at=now)
            plan.update(paused=True,cleared_at=now)
            store.save(doc);return deepcopy(plan)

    def remove(self,binding,plan_id,row_id):
        """Withdraw only an unclaimed row; preserve its audit and other rows.

        The existing atomic claim guard refuses any row no longer ARMED, even
        if an entry worker was already preparing a proposal from an old read.
        No broker cancellation, exposure change, pause or rearming occurs here.
        """
        _binding(binding)
        def withdraw(plan,row):
            if row['state']=='REMOVED':return plan
            if (row['state'] not in ('ARMED','PAUSED') or row.get('request_id') or
                row.get('claim') or plan.get('entry_owner')==row['id']):
                raise RealOrderBlocked('LIVE_QUEUE_ROW_ALREADY_IN_PROGRESS')
            row.update(state='REMOVED',repeat_new_signals=False,removed_at=aware(self.clock()).isoformat())
            return plan
        return self._change(binding,plan_id,row_id,withdraw)

    def _requote_zero_fill(self,binding,plan,row,buy,execution,prepare_entry,events):
        """Retain this company's reservation while trying one confirmed no-fill."""
        from real_entry_requote import eligible,intent_for
        if (getattr(execution,'entry_requote_enabled',False) is not True or not plan.get('first_entry_only')
                or plan['paused'] or plan.get('entry_consumed') or not eligible(buy,self.clock())
                or buy.get('entry_requote_request')):return False
        key=buy['entry_signal']['key']
        if key!=row.get('claim') or key in row.get('requotes_used',()):return False
        # No network/preview/recovery attempt is spent on a stale or retracted
        # signal. Keep the same reserved company until fresh evidence arrives
        # within the ORIGINAL 30s; eligible() above still expires that window.
        try:current=execution.signal_current(key) is True
        except Exception:current=False
        if not current:
            events.append(dict(id=row['id'],state='LIVE_REQUOTE_WAITING_FOR_SIGNAL'))
            return True
        def claim(current,item):
            if (current['paused'] or current.get('entry_consumed') or current.get('entry_owner')!=item['id']
                    or item['state']!='ORDER_SENT' or item.get('request_id')!=buy['id']
                    or item.get('claim')!=key or key in item.get('requotes_used',())):
                raise RealOrderBlocked('LIVE_FIRST_ENTRY_RESERVED')
            item.setdefault('requotes_used',[]).append(key)
            item.update(state='REQUIRES_REVIEW',pending_retry_of=buy['id'])
        try:self._change(binding,plan['id'],row['id'],claim)
        except RealOrderBlocked:return False
        candidate=deepcopy(row)
        candidate.update(_signal_after=row['completed_at'] or plan['armed_at'],
            _entry_retry_contract=buy['contract'],_entry_retry_signal=key,
            used_signals=[s for s in row['used_signals'] if s!=key])
        entering=False;request=None
        try:
            proposal=prepare_entry(candidate)
            if proposal is None:raise RealOrderBlocked('ENTRY_REQUOTE_NOT_CURRENT')
            if (proposal['signal_key']!=key or proposal['draft'].contract!=buy['contract']
                    or proposal['draft'].quantity!=buy['quantity'] or proposal['target']!=row['target']
                    or aware(proposal['first_signal_at'])!=aware(datetime.fromisoformat(buy['entry_signal']['first_at']))
                    or aware(proposal['session_close'])!=aware(datetime.fromisoformat(plan['session_close']))):
                raise RealOrderBlocked('LIVE_QUEUE_SELECTION_CHANGED')
            def admit(current,item):
                if (current['paused'] or current.get('entry_consumed') or current.get('entry_owner')!=item['id']
                        or item.get('pending_retry_of')!=buy['id'] or item['state']!='REQUIRES_REVIEW'
                        or not eligible(buy,self.clock())
                        or aware(self.clock())>=aware(datetime.fromisoformat(current['session_close']))):
                    raise RealOrderBlocked('LIVE_QUEUE_PAUSED')
                item['state']='SUBMITTING'
            self._change(binding,plan['id'],row['id'],admit)
            entering=True
            order=execution.enter(**proposal,entry_retry_of=buy['id'])
        except Exception as error:
            safe=not entering
            if entering:
                try:
                    request=next((r for r in execution.ledger.requests(binding)
                        if r.get('intent')==intent_for(key,buy['id'])),None)
                    from real_execution_service import RealEntryNotDispatched
                    if request is None and isinstance(error,RealEntryNotDispatched):safe=True
                    elif request is not None and request['state']=='PREPARED' and not request.get('broker_id'):
                        execution.ledger.abandon_prepared(binding,request['id']);safe=True
                except Exception:pass
            def failed(current,item):
                item['state']='ORDER_SENT' if safe else 'REQUIRES_REVIEW'
                if safe:item['pending_retry_of']=None;item['request_id']=buy['id']
                elif request is not None:item['request_id']=request['id']
            self._change(binding,plan['id'],row['id'],failed)
            events.append(dict(id=row['id'],state='LIVE_REQUOTE_NOT_DISPATCHED' if safe else 'LIVE_QUEUE_REQUIRES_REVIEW'))
            return True
        self._change(binding,plan['id'],row['id'],lambda p,r:r.update(
            state='ORDER_SENT' if order.get('broker_id') or order.get('state') in TERMINAL else 'REQUIRES_REVIEW',
            request_id=order['id']))
        events.append(order);return True

    def step(self,binding,execution,prepare_entry,*,monitor=True,signal_symbols=None):
        """One bounded scheduler turn. Exits run even if queue is paused/empty.

        prepare_entry(row) supplies the exact arguments of execution.enter,
        backed by the shared current detector and current eligible option quote.
        It must return None if there is no eligible opportunity.
        """
        _binding(binding)
        if execution.binding!=binding:raise RealOrderBlocked('LIVE_QUEUE_ACCOUNT_MISMATCH')
        scan_started=time.monotonic();scan_at=datetime.now(timezone.utc).isoformat()
        with self._lock:
            events=execution.poll() if monitor else []
            self._finish_unsent_cleanup(binding,execution)
            plan=self.read_for_scheduling(binding)
            if not plan:return events
            now=aware(self.clock())
            hints=None;hints_read=False
            for row in plan['rows']:
                if (row['state']=='REQUIRES_REVIEW' or (row['state']=='SUBMITTING' and row.get('pending_retry_of'))) and row.get('request_id'):
                    from real_entry_requote import intent_for
                    expected=intent_for(row.get('claim'),row.get('pending_retry_of'))
                    recovered=next((r for r in execution.ledger.requests(binding)
                        if r.get('intent')==expected and (row.get('pending_retry_of') or r['id']==row['request_id'])),None)
                    if recovered and recovered.get('broker_id') and recovered['state'] not in UNCERTAIN:
                        self._change(binding,plan['id'],row['id'],lambda p,r:r.update(state='ORDER_SENT',request_id=recovered['id']))
                        row.update(state='ORDER_SENT',request_id=recovered['id'])
                if row['state']=='ORDER_SENT':
                    orders=execution.ledger.requests(binding)
                    buy=next((r for r in orders if r['id']==row['request_id']),None)
                    if buy is None:continue
                    bought=sum(f['quantity'] for f in buy['fills'].values())
                    if plan.get('first_entry_only') and bought>0:
                        def consume(current,item):
                            current['entry_consumed']=True
                            current['winning_symbol']=item['symbol'];current['winning_request_id']=buy['id']
                            for other in current['rows']:
                                if other['id']!=item['id'] and other['state'] in ('ARMED','PAUSED'):
                                    other['state']='EXCLUDED_FIRST_ENTRY';other['repeat_new_signals']=False
                        self._change(binding,plan['id'],row['id'],consume)
                    if buy['state'] not in TERMINAL:continue
                    closes=[r for r in orders if r.get('parent_id')==buy['id']]
                    sold=sum(f['quantity'] for r in closes for f in r['fills'].values())
                    if bought!=sold or any(r['state'] not in TERMINAL for r in closes):continue
                    if bought==0 and self._requote_zero_fill(binding,plan,row,buy,execution,prepare_entry,events):continue
                    def complete(current,item):
                        item['completed_at']=now.isoformat();item['request_id']=None;item['claim']=None;item['pending_retry_of']=None
                        item['state']='ARMED' if item['repeat_new_signals'] and not current['paused'] else 'COMPLETED'
                        if current.get('first_entry_only') and not current.get('entry_consumed'):
                            # Terminal zero-fill evidence releases the reservation.
                            current['entry_owner']=None
                            item['state']='PAUSED' if current['paused'] else 'ARMED'
                    self._change(binding,plan['id'],row['id'],complete)
                    # A later turn must observe a new signal after completion.
                    continue
                if row['state']!='ARMED' or plan['paused']:continue
                if plan.get('first_entry_only') and (plan.get('entry_owner') or plan.get('entry_consumed')):continue
                if now>=aware(datetime.fromisoformat(plan['session_close'])):
                    self._change(binding,plan['id'],row['id'],lambda p,r:r.update(state='EXPIRED'))
                    continue
                if now<aware(datetime.fromisoformat(plan['session_open'])):continue
                if signal_symbols is not None:
                    if not hints_read:
                        hints_read=True
                        try:
                            hints=signal_symbols(tuple(r['symbol'] for r in plan['rows'] if r['state']=='ARMED'))
                            if not isinstance(hints,(set,frozenset)):hints=None
                        except Exception:hints=None
                    if hints is not None and row['symbol'] not in hints:continue
                # Give the provider the existing signal boundary before any
                # chain/preview HTTP. The authoritative check below remains.
                candidate=deepcopy(row)
                candidate['_signal_after']=row['completed_at'] or plan['armed_at']
                preparation_at=datetime.now(timezone.utc).isoformat();scan_seconds=time.monotonic()-scan_started
                try:proposal=prepare_entry(candidate)
                except Exception:
                    events.append(dict(id=row['id'],state='LIVE_OPPORTUNITY_UNAVAILABLE'));continue
                if proposal is None:continue
                # A provider cannot change the selected quantity or objective.
                if proposal['draft'].quantity!=row['quantity'] or proposal['target']!=row['target']:
                    raise RealOrderBlocked('LIVE_QUEUE_SELECTION_CHANGED')
                from option_market_data import _parse_occ_symbol
                import re
                _parse_occ_symbol(proposal['draft'].contract.replace(' ',''))
                root=re.match(r'([A-Z0-9.]{1,8}) *\d{6}[CP]\d{8}',proposal['draft'].contract).group(1)
                if root!=row['symbol'] or aware(proposal['session_close'])!=aware(datetime.fromisoformat(plan['session_close'])):
                    raise RealOrderBlocked('LIVE_QUEUE_SELECTION_CHANGED')
                first=aware(proposal['first_signal_at']);key=proposal['signal_key']
                try:
                    metrics=getattr(execution,'entry_metrics',None)
                    if metrics is not None:metrics.record(key,'queue_scan',scan_at,scan_seconds,None,finished_at=preparation_at)
                except Exception:pass
                after=aware(datetime.fromisoformat(row['completed_at'] or plan['armed_at']))
                if first<=after or key in row['used_signals']:continue
                def claim(current,item):
                    if current.get('first_entry_only'):
                        if current.get('entry_owner') or current.get('entry_consumed'):
                            raise RealOrderBlocked('LIVE_FIRST_ENTRY_RESERVED')
                        current['entry_owner']=item['id']
                    if current['paused'] or item['state']!='ARMED':raise RealOrderBlocked('LIVE_QUEUE_PAUSED')
                    if aware(self.clock())>=aware(datetime.fromisoformat(current['session_close'])):
                        raise RealOrderBlocked('LIVE_QUEUE_SESSION_INVALID')
                    if key in item['used_signals']:raise RealOrderBlocked('LIVE_SIGNAL_ALREADY_USED')
                    item['state']='SUBMITTING';item['claim']=key;item['used_signals'].append(key);item['pending_retry_of']=None
                try:
                    with phase(getattr(execution,'entry_metrics',None),key,'queue_claim'):
                        self._change(binding,plan['id'],row['id'],claim)
                except RealOrderBlocked as error:
                    if str(error)=='LIVE_FIRST_ENTRY_RESERVED':return events
                    raise
                try:order=execution.enter(**proposal)
                except Exception as error:
                    # Includes a crash/failed journal save/ambiguous broker send.
                    # Never renew this signal or clear its durable claim.
                    safe=False;retry_same=False;recover_unsent=False
                    request=None
                    try:
                        journal=execution.ledger.requests(binding)
                        if isinstance(journal,list):
                            request=next((r for r in journal if r.get('intent')==key),None)
                            from real_execution_service import RealEntryNotDispatched
                            if request is None and isinstance(error,RealEntryNotDispatched):safe=True;retry_same=True
                            elif request is not None and request['state']=='PREPARED' and not request.get('broker_id'):
                                request=execution.ledger.abandon_prepared(binding,request['id']);safe=True
                                from real_entry_requote import eligible
                                recover_unsent=(getattr(execution,'entry_requote_enabled',False) is True
                                    and plan.get('first_entry_only') and eligible(request,self.clock()))
                    except Exception:pass
                    def failed(current,item):
                        if recover_unsent:
                            # Only abandon_prepared's durable no-HTTP proof can
                            # keep this exact event for its one recovery attempt.
                            item.update(state='ORDER_SENT',request_id=request['id'])
                            return
                        item['state']='ARMED' if safe and not current['paused'] else 'REQUIRES_REVIEW'
                        if request is not None and not safe:item['request_id']=request['id']
                        if safe:item['claim']=None
                        if retry_same:item['used_signals'].remove(key)
                        if safe and current.get('first_entry_only') and not current.get('entry_consumed'):
                            current['entry_owner']=None
                    cleanup_token=(binding,plan['id'],row['id'],key)
                    # Retain proof BEFORE attempting the failing storage path.
                    # Only this exact process/call, typed no-dispatch error and
                    # absent journal qualify. No PREPARED/uncertain-row retry.
                    if retry_same and request is None and len(self._unsent_cleanup)<100:
                        self._unsent_cleanup[cleanup_token]=execution
                    self._change(binding,plan['id'],row['id'],failed)
                    self._unsent_cleanup.pop(cleanup_token,None)
                    events.append(dict(id=row['id'],state='LIVE_NOT_DISPATCHED' if safe else 'LIVE_QUEUE_REQUIRES_REVIEW'))
                    if plan.get('first_entry_only'):return events
                    continue
                self._change(binding,plan['id'],row['id'],lambda p,r:r.update(
                    state='ORDER_SENT' if order.get('broker_id') or order.get('state') in TERMINAL else 'REQUIRES_REVIEW',request_id=order['id']))
                events.append(order)
                # Do not prepare/preview other companies while a purchase is pending.
                if plan.get('first_entry_only'):return events
            return events
