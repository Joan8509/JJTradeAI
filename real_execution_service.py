"""Independent real execution cycle. Dependencies must be explicitly connected.

No production factory, scheduler, UI side effects or simulated broker fallback.
Confirmed option executions alone establish owned quantities. Entry readiness
does not prevent monitoring/canceling/closing an already-owned position.
"""
from datetime import datetime, timedelta, timezone
from threading import RLock,local

from real_order_ledger import RealOrderBlocked, TERMINAL
from schwab_connection import aware
from schwab_contracts import decimal, price_on_tick
from schwab_option_order_request import OptionLimitRequest, prepare_option_limit,prepare_observed_limit
from real_entry_latency import phase

STOP_EXIT_RECOVERY_REVISION = 1
STEP_EXIT_WATCH_REVISION = 1
ENTRY_GUARD_SNAPSHOT_REVISION = 2
EXIT_DISPATCH_RECOVERY_REVISION = 1
ORDER_CONFIRMATION_FAST_REVISION = 2
EXIT_SCHEDULING_PUBLICATION_REVISION = 1


class RealEntryNotDispatched(RealOrderBlocked):
    '''Raised only while preparing, before any order coordinator call.'''


class RealExecutionService:
    def __init__(self, *, binding, account_number, ledger, coordinator, read_order,
                 quote_contract, entry_ready, signal_current,
                 clock=lambda: datetime.now(timezone.utc),entry_admission=None,exit_session_provider=None,entry_quote_provider=None,
                 entry_cost=None,entry_signal_source=None,pending_entry_quote_provider=None):
        self.binding=binding;self._account_number=account_number
        self.ledger=ledger;self.coordinator=coordinator;self.read_order=read_order
        self.quote_contract=quote_contract;self.entry_ready=entry_ready
        self.signal_current=signal_current;self.clock=clock;self._lock=RLock()
        self._entry_lock=RLock()
        self._order_observation_lock=RLock()
        self._drafts={}
        self._entry_signals={}
        self._active_entry_submissions=set()
        self.entry_atomic_claim_enabled=False
        self._entry_claims={}
        self._active_exit_submissions={}
        self._target_permits={}
        self._exit_retry_permits={}
        self._exit_retry_after={}
        self.entry_admission=entry_admission or (lambda draft:True)
        self.exit_session_provider=exit_session_provider
        self.entry_quote_provider=entry_quote_provider
        self.entry_signal_source=entry_signal_source
        self.pending_entry_quote_provider=pending_entry_quote_provider
        self.entry_cost=entry_cost or (lambda draft:None)
        self.exit_admission=lambda contract:True
        self.exit_admission_rows=None
        self._guard_diagnostic=local()
        self.exit_retry_proof=lambda parent,rejected,quantity:None
        self.exit_observations={}
        self.entry_metrics=None
        self.entry_requote_enabled=False
        self.exit_atomic_claim_enabled=False
        self.entry_requote_scope=lambda row:True
        self._entry_quote_checks={}
        self._working_entry_rows=()
        self._entry_requote_prices={}
        self._entry_quote_wakeup=lambda:None
        self.order_observation_observer=None
        self._monitor_trace_key=None  # Measurements only; never position authority.

    def __repr__(self):return '<RealExecutionService: explicit dependencies, durable orders>'

    def owns_active_submission(self,row):
        """Only this process's exact live dispatch may be its own reservation.

        A restart, an uncertain outcome or another request never gets this
        exception. The transport still checks the durable row and fresh signal.
        """
        return (row.get('id') in self._active_entry_submissions
            and row.get('state')=='SUBMITTING' and not row.get('broker_id')
            and row.get('instruction')=='BUY_TO_OPEN'
            and row.get('account')==self.binding
            and row.get('id') in self._drafts
            and (row.get('contract'),row.get('quantity'),decimal(row.get('limit')))==(
                self._drafts[row['id']].contract,self._drafts[row['id']].quantity,self._drafts[row['id']].limit)
            and aware(self.clock())<aware(datetime.fromisoformat(row['expires_at'])))

    def draft_for(self,row):
        # A restart does not revive an uncommitted stale entry or sell price.
        draft=self._drafts.get(row['id'])
        if draft is None:raise RealOrderBlocked('LIVE_DRAFT_NOT_CURRENT')
        draft.payload(aware(self.clock()))
        return draft

    def active_entry_grant(self,binding,identity):
        """Local preflight for this process's exact enter() call, not a claim.

        The coordinator still claims the durable row atomically. Both transport
        guards subsequently read the journal afresh, including after OAuth.
        Avoid a third, redundant journal read before that authoritative path.
        """
        draft=self._drafts.get(identity);key=self._entry_signals.get(identity)
        if (binding!=self.binding or identity not in self._active_entry_submissions
                or type(draft) is not OptionLimitRequest or draft.instruction!='BUY_TO_OPEN'
                or key is None):return False
        draft.payload(aware(self.clock()))
        if self.entry_ready() is not True:raise RealOrderBlocked('LIVE_ENTRY_READINESS_CHANGED')
        if self.signal_current(key) is not True:raise RealOrderBlocked('LIVE_ENTRY_SIGNAL_NOT_CURRENT')
        if self.entry_admission(draft) is not True:raise RealOrderBlocked('LIVE_ENTRY_PREVIEW_NOT_CURRENT')
        return True

    def active_exit_grant(self,binding,identity):
        """Exact local close in progress; durable claim and both guards follow.

        No grant survives the coordinator call, an expiry or a process restart.
        Native broker targets use their existing independent authorization.
        """
        draft=self._drafts.get(identity);proof=self._active_exit_submissions.get(identity)
        if (binding!=self.binding or proof is None or type(draft) is not OptionLimitRequest
                or draft.instruction!='SELL_TO_CLOSE'
                or (draft.contract,draft.quantity,draft.limit,draft.expires_at,draft.price_validation)!=proof[1:]):return False
        draft.payload(aware(self.clock()))
        return bool(proof[0])

    def _submit_owned_exit(self,row,draft):
        # Only a freshly prepared owned close gets this short-lived preflight.
        # The journal still reserves size and claims SUBMITTING atomically.
        identity=row['id']
        if identity in self._active_exit_submissions:raise RealOrderBlocked('LIVE_EXIT_ALREADY_SUBMITTING')
        self._active_exit_submissions[identity]=(row['parent_id'],draft.contract,draft.quantity,
            draft.limit,draft.expires_at,draft.price_validation)
        try:return self.coordinator.submit(self.binding,identity)
        finally:self._active_exit_submissions.pop(identity,None)

    def _prepare_submit_owned_exit(self,draft,arguments,retry_proof):
        registered=[]
        def register(row):
            identity=row['id'];registered.append(identity)
            self._drafts[identity]=draft
            self._active_exit_submissions[identity]=(row['parent_id'],draft.contract,draft.quantity,
                draft.limit,draft.expires_at,draft.price_validation)
            if retry_proof is not None:self._exit_retry_permits[identity]=dict(retry_proof)
        prepared=False
        try:
            with phase(self.entry_metrics,arguments['parent_id'],'exit_prepare_claim'):
                claim=self.ledger.prepare_exit_submission(self.binding,register=register,**arguments)
            prepared=True;row=claim.snapshot()
            return self.coordinator.submit(self.binding,row['id'],prepared_claim=claim)
        finally:
            for identity in registered:
                self._active_exit_submissions.pop(identity,None)
                if not prepared:
                    self._drafts.pop(identity,None);self._exit_retry_permits.pop(identity,None)

    @staticmethod
    def _expired_unsent_exit(row,buy):
        return (row.get('state')=='EXPIRED' and row.get('instruction')=='SELL_TO_CLOSE'
            and row.get('parent_id')==buy['id'] and row.get('contract')==buy['contract']
            and not row.get('broker_id') and not row.get('fills')
            and row.get('issues')==['ORDER_HTTP_NOT_ATTEMPTED','ORDER_REQUEST_NOT_CURRENT']
            and row.get('exit_recovery_proof') is None)

    def commit_guard(self,row,action):
        """Transport calls this again after OAuth/waits; no cached UI grant."""
        self._guard_diagnostic.value=(row.get('id'),action,None)
        def deny(code):
            self._guard_diagnostic.value=(row.get('id'),action,code)
            return False
        rows=self.ledger.requests(self.binding)
        owned=next((r for r in rows if r['id']==row.get('id')),None)
        if owned!=row:return deny('LIVE_DURABLE_REQUEST_CHANGED')
        if action=='CANCEL':return row['state']=='CANCEL_SUBMITTING'
        if action!='SUBMIT' or row['state']!='SUBMITTING':return deny('LIVE_SUBMISSION_STATE_CHANGED')
        self.draft_for(row)
        if row['instruction']=='BUY_TO_OPEN':
            # One fresh, locked snapshot for this check. The gateway invokes
            # us again after OAuth/backoff; nothing is reused across checks.
            if any(r.get('external_close_hold') for r in rows):return deny('LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION')
            if row.get('entry_retry_of'):
                from real_entry_requote import parent_matches
                prior=next((r for r in rows if r['id']==row['entry_retry_of']),{})
                if not parent_matches(prior,row,self.clock()):return deny('LIVE_ENTRY_RECOVERY_CHANGED')
            key=self._entry_signals.get(row['id'])
            if key is None:return deny('LIVE_ENTRY_SIGNAL_UNKNOWN')
            if self.entry_ready() is not True:return deny('LIVE_ENTRY_READINESS_CHANGED')
            if self.signal_current(key) is not True:
                owner=getattr(self.signal_current,'__self__',None)
                reason=getattr(owner,'signal_failure_code',None)
                return deny(reason(key) if callable(reason) else 'LIVE_ENTRY_SIGNAL_NOT_CURRENT')
            if self.entry_admission(self.draft_for(row)) is not True:return deny('LIVE_ENTRY_PREVIEW_NOT_CURRENT')
            return True
        parent=next((r for r in rows if r['id']==row.get('parent_id')),None)
        if parent and parent.get('external_close_hold'):return deny('LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION')
        if row.get('exit_recovery_proof') is not None:
            from real_exit_recovery import validate_retry_proof
            proof=row['exit_recovery_proof']
            if (not parent or proof!=self._exit_retry_permits.get(row['id'])
                    or parent.get('exit_recovery_request')!=row['id']):return False
            rejected=[r for r in rows if r.get('parent_id')==parent['id']
                and r['id'] in proof['rejected_ids'] and r['state']=='REJECTED']
            try:
                validate_retry_proof(proof,binding=self.binding,parent=dict(parent,exit_recovery_used=False),
                    rejected=rejected,quantity=row['quantity'],now=self.clock())
            except RealOrderBlocked:return False
        if row.get('exit_role')=='BROKER_TARGET':
            if row.get('price_proof')!=self._target_permits.get(row['id']):return False
            if not parent or parent.get('exit_trigger') in ('STOP','MANUAL'):return False
        return row.get('parent_id') is not None and self._exit_permitted(row['contract'],rows) is True

    def guard_failure_code(self,row,action):
        """Diagnostic of this thread's last exact guard call, never permission."""
        identity,saved_action,code=getattr(self._guard_diagnostic,'value',(None,None,None))
        return code if (identity,saved_action)==(row.get('id'),action) else None

    def _exit_permitted(self,contract,rows):
        if self.exit_admission_rows is not None:return self.exit_admission_rows(contract,rows=rows)
        return self.exit_admission(contract)

    def place_broker_target(self,buy_id,draft,proof):
        """Reserve a validated profit limit; no slow HTTP holds the exit lock."""
        from schwab_target_limit import TARGET_PRICE_MODE
        with self._lock:
            draft.payload(aware(self.clock()))
            if draft.price_validation!=TARGET_PRICE_MODE or draft.instruction!='SELL_TO_CLOSE':
                raise RealOrderBlocked('BROKER_TARGET_DRAFT_REQUIRED')
            rows=self.ledger.requests(self.binding)
            buy=next(r for r in rows if r['id']==buy_id and r['instruction']=='BUY_TO_OPEN')
            children=[r for r in rows if r.get('parent_id')==buy_id]
            if (buy['state'] not in TERMINAL or not buy['fills'] or buy.get('external_close_hold') or buy.get('exit_trigger') in ('STOP','MANUAL')
                    or any(r['state'] not in TERMINAL or r['state']=='REJECTED' for r in children)):
                raise RealOrderBlocked('BROKER_TARGET_POSITION_CHANGED')
            quantity=sum(f['quantity'] for f in buy['fills'].values())
            cost=sum(decimal(f['price'])*f['quantity'] for f in buy['fills'].values())/quantity
            target=buy['exit_plan']['target']
            if target in ('MANUAL','STEP10') or draft.limit<cost*(1+decimal(target)/100):
                raise RealOrderBlocked('BROKER_TARGET_BELOW_GOAL')
            if self.exit_admission(buy['contract']) is not True:raise RealOrderBlocked('LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION')
            row=self.ledger.prepare(self.binding,intent=buy_id+':BROKER_TARGET:'+str(len(children)),
                contract=draft.contract,instruction=draft.instruction,quantity=draft.quantity,limit=draft.limit,
                price_increment=None,expires_at=draft.expires_at,parent_id=buy_id,
                price_validation=TARGET_PRICE_MODE,price_proof=proof,exit_role='BROKER_TARGET')
            self._drafts[row['id']]=draft
            from copy import deepcopy
            self._target_permits[row['id']]=deepcopy(proof)
        # The stop can latch during OAuth/POST; the final transport guard checks
        # it again and cancels/observes any accepted order before another sell.
        return self.coordinator.submit(self.binding,row['id'])

    def enter(self, *, signal_key, draft, first_signal_at, source_at, session_close, target,entry_retry_of=None):
        with self._entry_lock:
            try:
                with phase(self.entry_metrics,signal_key,'prepare_entry'):
                    row,current=self._prepare_entry(signal_key=signal_key,draft=draft,first_signal_at=first_signal_at,
                        source_at=source_at,session_close=session_close,target=target,entry_retry_of=entry_retry_of)
            except Exception as error:
                import re
                code=str(error) if re.fullmatch('[A-Z_]{1,100}',str(error)) else 'LIVE_ENTRY_NOT_DISPATCHED'
                raise RealEntryNotDispatched(code) from None
            with phase(self.entry_metrics,signal_key,'entry_dispatch_handoff'):
                self._drafts[row['id']]=current
                self._entry_signals[row['id']]=signal_key
                if self.entry_metrics is not None:
                    try:self.entry_metrics.bind_request(row['id'],signal_key)
                    except Exception:pass
                self._active_entry_submissions.add(row['id'])
            try:
                claim=self._entry_claims.pop(row['id'],None)
                if claim is not None:return self.coordinator.submit(self.binding,row['id'],prepared_claim=claim)
                return self.coordinator.submit(self.binding,row['id'])
            finally:
                self._active_entry_submissions.discard(row['id'])
                self._entry_claims.pop(row['id'],None)

    def _prepare_entry(self, *, signal_key, draft, first_signal_at, source_at, session_close, target,entry_retry_of=None):
        now=aware(self.clock());first=aware(first_signal_at);source=aware(source_at)
        end=aware(session_close)
        if (type(draft) is not OptionLimitRequest or draft.instruction!='BUY_TO_OPEN'
                or draft.price_validation not in ('VERIFIED_INCREMENT','OBSERVED_SCHWAB_QUOTE')):
            raise RealOrderBlocked('LIVE_ENTRY_DRAFT_REQUIRED')
        if not first<=source<=now:
            raise RealOrderBlocked('LIVE_SIGNAL_NOT_CURRENT')
        # A durable queue claim can outlive the source captured during preview.
        # Re-read this exact still-qualified signal instead of restarting the
        # entire preparation. Identity, first clock and session cannot change.
        source_verified=False
        if self.entry_signal_source is not None:
            if now>=min(first+timedelta(seconds=30),end,aware(draft.expires_at)):
                raise RealOrderBlocked('LIVE_SIGNAL_EXPIRED')
            with phase(self.entry_metrics,signal_key,'entry_signal_refresh'):
                proof=self.entry_signal_source(signal_key)
            if (not isinstance(proof,dict) or set(proof)!={'first_signal_at','source_at','session_close'}
                    or aware(proof['first_signal_at'])!=first or aware(proof['session_close'])!=end
                    or aware(proof['source_at'])<source):
                raise RealOrderBlocked('LIVE_SIGNAL_NOT_CURRENT')
            source=aware(proof['source_at']);now=aware(self.clock());source_verified=True
        if not first<=source<=now or now-source>timedelta(seconds=3):
            raise RealOrderBlocked('LIVE_SIGNAL_NOT_CURRENT')
        deadline=min(first+timedelta(seconds=30),end,aware(draft.expires_at),now+timedelta(seconds=10))
        if now>=deadline:raise RealOrderBlocked('LIVE_SIGNAL_EXPIRED')
        if (self.entry_ready() is not True or (not source_verified and self.signal_current(signal_key) is not True)
                or self.entry_admission(draft) is not True):
            raise RealOrderBlocked('LIVE_ENTRY_NOT_READY')
        # Exact limit was validated by the draft provider. No tick inference.
        contract=(self.entry_quote_provider or self.quote_contract)(draft.contract);contract.validate_identity()
        if (contract.snapshot.symbol!=draft.contract or decimal(contract.snapshot.ask)!=draft.limit):
            raise RealOrderBlocked('LIVE_ENTRY_QUOTE_CHANGED')
        builder=prepare_option_limit if draft.price_validation=='VERIFIED_INCREMENT' else prepare_observed_limit
        current=builder(contract,instruction='BUY_TO_OPEN',quantity=draft.quantity,
            now=now,valid_until=deadline)
        from real_entry_requote import intent_for
        arguments=dict(intent=intent_for(signal_key,entry_retry_of),contract=current.contract,
            instruction=current.instruction,quantity=current.quantity,limit=current.limit,
            expires_at=deadline,price_increment=contract.price_increment,enforce_symbol_exposure=True,
            exit_plan=dict(target=target,stop='20',session_close=end.isoformat()),price_validation=current.price_validation,
            estimated_cost=self.entry_cost(current),entry_signal=dict(key=signal_key,first_at=first.isoformat()),entry_retry_of=entry_retry_of,
            require_no_external_close_hold=True)
        if self.entry_atomic_claim_enabled:
            registered=[]
            def register(row):
                self._drafts[row['id']]=current;self._entry_signals[row['id']]=signal_key
                self._active_entry_submissions.add(row['id']);registered.append(row['id'])
            try:
                with phase(self.entry_metrics,signal_key,'journal_prepare_claim'):
                    claim=self.ledger.prepare_submission(self.binding,register=register,**arguments)
                row=claim.snapshot();self._entry_claims[row['id']]=claim
            except Exception:
                for identity in registered:
                    self._active_entry_submissions.discard(identity)
                    self._drafts.pop(identity,None);self._entry_signals.pop(identity,None)
                raise
        else:row=self.ledger.prepare(self.binding,**arguments)
        return row,current

    def poll(self):
        """Poll known IDs only; no adoption or resend of uncertain submissions."""
        return self.observe_orders()+self.monitor_positions()

    def observe_orders(self):
        """Account GET/cancel observation never holds the price-monitor lock."""
        with self._order_observation_lock:
            results=[]
            rows=self.ledger.requests(self.binding)
            try:
                if self.coordinator.recover_receipts(self.binding,rows=rows):
                    rows=self.ledger.requests(self.binding)
            except Exception:
                results.append(dict(state='LIVE_ORDER_READ_UNAVAILABLE',code='ORDER_RECEIPT_RECOVERY_PENDING'))
            for index,row in enumerate(rows):
                if not row.get('broker_id') or row['state'] in TERMINAL:continue
                try:
                    with phase(self.entry_metrics,row['id'],'order_get'):
                        payload=self.read_order(row['broker_id'])
                    with phase(self.entry_metrics,row['id'],'order_reconcile'):
                        observed=self.ledger.reconcile_snapshot(self.binding,row['id'],payload,
                            account_number=self._account_number)
                    rows[index]=observed;results.append(observed)
                    if observed['instruction']=='BUY_TO_OPEN' and observed.get('fills'):
                        self._monitor_trace_key=observed['id']
                    if callable(self.order_observation_observer):
                        try:self.order_observation_observer(observed)
                        except Exception:pass
                except Exception:
                    # One unavailable read must not suspend other positions' exits.
                    results.append(dict(id=row['id'],state='LIVE_ORDER_READ_UNAVAILABLE'))
            now=aware(self.clock())
            self._working_entry_rows=tuple(r for r in rows if r['instruction']=='BUY_TO_OPEN'
                and r['state'] in ('ACKNOWLEDGED','WORKING') and not r.get('fills') and not r.get('entry_retry_of'))
            for row in rows:
                if (row['instruction']=='BUY_TO_OPEN' and row['state'] in
                    ('ACKNOWLEDGED','WORKING','PARTIALLY_FILLED') and
                    now>=aware(datetime.fromisoformat(row['expires_at']))):
                    results.append(self.coordinator.cancel(self.binding,row['id']))
                elif self.entry_requote_enabled is True and self._requote_requested(row,now):
                    results.append(self.coordinator.cancel(self.binding,row['id']))
            return results

    def set_entry_quote_wakeup(self,callback):self._entry_quote_wakeup=callback

    def observe_pending_entry_quotes(self):
        # Advisory HTTP has its own worker. It cannot hold up order GETs, fill
        # reconciliation, entries or exits. Only the order observer cancels.
        if self.entry_requote_enabled is not True:return
        for row in self._working_entry_rows:
            if self._pending_entry_price_changed(row,aware(self.clock())):self._entry_quote_wakeup()

    def _requote_requested(self,row,now):
        quote=self._entry_requote_prices.get(row['id'])
        if (not quote or row.get('instruction')!='BUY_TO_OPEN' or row.get('state') not in ('ACKNOWLEDGED','WORKING')
                or row.get('fills') or row.get('entry_retry_of')):return False
        return (timedelta(0)<=now-aware(quote.quote_timestamp)<timedelta(seconds=3)
            and decimal(quote.ask)>decimal(row['limit']))

    def _pending_entry_price_changed(self,row,now):
        # This runs only after the first POST, on the independent order observer.
        # A failed quote leaves the existing limit and normal expiry untouched.
        if (row.get('instruction')!='BUY_TO_OPEN' or row.get('state') not in ('ACKNOWLEDGED','WORKING')
                or row.get('fills') or row.get('entry_retry_of') or not row.get('entry_signal')):return False
        last,count=self._entry_quote_checks.get(row['id'],(aware(datetime.fromisoformat(row['created_at'])),0))
        if count>=3 or now-last<timedelta(seconds=2):return False
        self._entry_quote_checks[row['id']]=(now,count+1)
        if len(self._entry_quote_checks)>64:self._entry_quote_checks.pop(next(iter(self._entry_quote_checks)))
        try:
            if self.entry_requote_scope(row) is not True:return False
            if self.signal_current(row['entry_signal']['key']) is not True:return False
            # Pending BUYs have no owned position yet. The exit-only reader
            # intentionally cannot quote them; keep this separate from exits.
            contract=(self.pending_entry_quote_provider or self.quote_contract)(row['contract']);contract.validate_identity()
            quote=contract.snapshot;at=aware(self.clock())
            if quote.symbol!=row['contract'] or not timedelta(0)<=at-aware(quote.quote_timestamp)<timedelta(seconds=3):return False
            if decimal(quote.ask)>decimal(row['limit']):
                self._entry_quote_checks[row['id']]=(at,3)
                self._entry_requote_prices[row['id']]=quote
                if len(self._entry_requote_prices)>64:self._entry_requote_prices.pop(next(iter(self._entry_requote_prices)))
                return True
            self._entry_requote_prices.pop(row['id'],None);return False
        except Exception:return False

    def monitor_positions(self):
        # Independent of account GET latency, browser, notices and entry pause.
        with self._lock:
            results=[]
            with phase(self.entry_metrics,self._monitor_trace_key,'exit_journal'):
                # Selection only: a closed historical position must not join
                # the writer lock every 200ms. _exit reads the authoritative
                # current parent and both transport guards still read afresh.
                rows=self.ledger.display_requests(self.binding)
            changed=False
            for row in rows:
                if (row['instruction']=='SELL_TO_CLOSE' and row.get('parent_id') and row['state']=='PREPARED'
                        and aware(self.clock())>=aware(datetime.fromisoformat(row['expires_at']))):
                    self._abandon_unsent_exit(row)
                    changed=True
            if changed:rows=self.ledger.requests(self.binding)
            children={}
            for row in rows:
                if row.get('parent_id'):children.setdefault(row['parent_id'],[]).append(row)
            for row in rows:
                if row['instruction']=='BUY_TO_OPEN' and row.get('exit_plan') and row['fills']:
                    related=children.get(row['id'],[])
                    bought=sum(f['quantity'] for f in row['fills'].values())
                    sold=sum(f['quantity'] for child in related for f in child['fills'].values())
                    # A confirmed terminal, fully sold historical position
                    # cannot need another quote or a second journal decryption.
                    # Live/uncertain children and manual holds keep the old path.
                    if (row['state'] in TERMINAL and sold>=bought and not row.get('external_close_hold')
                            and all(child['state'] in TERMINAL for child in related)):
                        if self.exit_observations.get(row['contract'],{}).get('parent_id')==row['id']:
                            self.exit_observations.pop(row['contract'],None)
                        continue
                    try:
                        with phase(self.entry_metrics,row['id'],'exit_check'):
                            result=self._exit(row)
                        if result is not None:results.append(result)
                    except Exception as error:
                        code=str(error)
                        import re
                        if not re.fullmatch('[A-Z_]{1,100}',code):
                            code='LIVE_STORAGE_LOCK_UNAVAILABLE' if isinstance(error,PermissionError) else 'LIVE_EXIT_CHECK_FAILED'
                        self.exit_observations[row['contract']]=dict(self.exit_observations.get(row['contract'],{}),
                            checked_at=aware(self.clock()).isoformat(),state=code,parent_id=row['id'],
                            reason=self.exit_observations.get(row['contract'],{}).get('reason',row.get('exit_trigger')),
                            error_type=type(error).__name__ if type(error).__name__ in
                                ('TypeError','ValueError','KeyError','PermissionError','OSError','RuntimeError','RealOrderBlocked','SchwabError','StopIteration','OperationalError') else 'OtherError')
                        if code=='LIVE_EXIT_QUOTE_PENDING':
                            self.exit_observations[row['contract']]['state']='WAITING_FOR_POSITION_QUOTE'
                            continue
                        results.append(dict(id=row['id'],state='LIVE_EXIT_REQUIRES_REVIEW',code=code))
            return results

    def _abandon_unsent_exit(self,row):
        # Atomic ledger state check competes with begin_submit. An order that
        # crossed into SUBMITTING is never released or submitted a second time.
        try:return self.ledger.abandon_prepared(self.binding,row['id'])
        except RealOrderBlocked as error:
            if str(error)!='REQUEST_MAY_HAVE_BEEN_DISPATCHED':raise
            return next(r for r in self.ledger.requests(self.binding) if r['id']==row['id'])

    def _exit(self,buy,*,_allow_unsent_retry=True,_unsent_retry=None):
        now=aware(self.clock());parent_id=buy['id']
        with phase(self.entry_metrics,buy['id'],'exit_snapshot'):
            rows=self.ledger.requests(self.binding)
        buy=next((r for r in rows if r['id']==parent_id),None)
        if buy is None or buy['instruction']!='BUY_TO_OPEN' or not buy.get('exit_plan'):
            raise RealOrderBlocked('LIVE_EXIT_PARENT_NOT_CURRENT')
        plan=buy['exit_plan']
        if _unsent_retry is not None:
            # Recheck durable proof and parent after the previous local expiry.
            # A timeout/unknown delivery or broker rejection never takes this path.
            prior=next((r for r in rows if r['id']==_unsent_retry[0]),None)
            if buy is None or prior is None or not self._expired_unsent_exit(prior,buy):
                raise RealOrderBlocked('LIVE_EXIT_RECOVERY_PROOF_INVALID')
        children=[r for r in rows if r.get('parent_id')==buy['id']]
        bought=sum(f['quantity'] for f in buy['fills'].values())
        sold=sum(f['quantity'] for r in children for f in r['fills'].values())
        if sold>=bought:
            if self.exit_observations.get(buy['contract'],{}).get('parent_id')==buy['id']:
                self.exit_observations.pop(buy['contract'],None)
            return None
        # Closed historical buys must not wait on the market calendar.
        end=aware(datetime.fromisoformat(plan['session_close']))
        if self.exit_session_provider:
            with phase(self.entry_metrics,buy['id'],'exit_calendar'):
                start,end=self.exit_session_provider(now)
            if not aware(start)<=now<aware(end):return None
        elif now>=end:return None
        if buy.get('external_close_hold'):
            self.exit_observations[buy['contract']]=dict(checked_at=now.isoformat(),state='EXTERNAL_MANUAL_CLOSE_DETECTED')
            return None
        with phase(self.entry_metrics,buy['id'],'exit_admission'):
            permitted=self._exit_permitted(buy['contract'],rows)
        if permitted is not True:
            raise RealOrderBlocked('LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION')
        if buy.get('exit_trigger')=='STOP':
            # A previously confirmed stop does not need another quote to
            # retire its profit order. New sells still require a fresh Bid.
            for row in children:
                if row.get('exit_role')!='BROKER_TARGET':continue
                if row['state']=='PREPARED':return self._abandon_unsent_exit(row)
                if row['state'] in ('ACKNOWLEDGED','WORKING','PARTIALLY_FILLED'):
                    return self.coordinator.cancel(self.binding,row['id'])
        contract=self.quote_contract(buy['contract']);contract.validate_identity()
        # The quote may have changed while the GET was in flight. Evaluate its
        # actual provider timestamp against the clock AFTER receiving it.
        now=aware(self.clock())
        if now>=aware(end):return None
        if contract.snapshot.symbol!=buy['contract']:raise RealOrderBlocked('LIVE_EXIT_QUOTE_MISMATCH')
        quote=contract.snapshot;stamp=aware(quote.quote_timestamp)
        freshness=3 if plan['target']=='STEP10' else 30
        if not timedelta(0)<=now-stamp<timedelta(seconds=freshness):raise RealOrderBlocked('LIVE_EXIT_QUOTE_NOT_CURRENT')
        if _unsent_retry is not None and stamp<=_unsent_retry[1]:
            raise RealOrderBlocked('LIVE_EXIT_REFRESH_NOT_NEW')
        cost=sum(decimal(f['price'])*f['quantity'] for f in buy['fills'].values())/bought
        bid=decimal(quote.bid);reason=buy.get('exit_trigger')
        self.exit_observations[buy['contract']]=dict(checked_at=now.isoformat(),state='CURRENT',
            parent_id=buy['id'],
            quote_at=stamp.isoformat(),bid=str(bid),entry_average=str(cost),
            target=plan['target'],stop=plan['stop'],stop_bid=str(cost*decimal('.8')),
            target_bid=None if plan['target'] in ('MANUAL','STEP10') else str(cost*(1+decimal(plan['target'])/100)))
        if bid<=cost*decimal('.8'):reason='STOP'
        elif not reason and plan['target']=='STEP10' and buy['state'] in TERMINAL:
            buy=self.ledger.observe_step_profit(self.binding,buy['id'],bid=bid,
                quote_at=stamp.isoformat(),increment=contract.price_increment)
            reason=buy.get('exit_trigger')
            self.exit_observations[buy['contract']]['step_profit']=buy.get('step_profit')
        elif not reason and plan['target'] not in ('MANUAL','STEP10') and bid>=cost*(1+decimal(plan['target'])/100):reason='TARGET'
        from real_exit_recovery import unresolved_rejections
        rejected=unresolved_rejections(buy,children)
        if not reason:
            if rejected:raise RealOrderBlocked('LIVE_EXIT_REJECTION_REQUIRES_REVIEW')
            return None
        self.exit_observations[buy['contract']].update(state='EXIT_TRIGGERED',reason=reason)
        if reason!=buy.get('exit_trigger'):buy=self.ledger.trigger_exit(self.binding,buy['id'],reason)
        if buy['state'] in ('ACKNOWLEDGED','WORKING','PARTIALLY_FILLED'):
            return self.coordinator.cancel(self.binding,buy['id'])
        # Keep the gain floor tied to final confirmed entry cost. Late buy
        # fills during cancellation must not lower the chosen percentage.
        if reason=='TARGET' and buy['state'] not in TERMINAL:return None
        active=[r for r in children if r['state'] not in TERMINAL]
        # Cancel an outstanding gain order when a stop takes priority. Never
        # replace until a subsequent GET proves final fills and remaining size.
        if active:
            for row in active:
                if reason=='STOP' and row['state']=='PREPARED' and row.get('exit_role')=='BROKER_TARGET':
                    return self._abandon_unsent_exit(row)
                lower_to_bid=(decimal(row['limit'])>bid and (reason in ('STOP','MANUAL','STEP') or
                    (reason=='TARGET' and row.get('exit_role')!='BROKER_TARGET' and bid>=cost*(1+decimal(plan['target'])/100))))
                if (row['state'] in ('ACKNOWLEDGED','WORKING','PARTIALLY_FILLED') and
                        ((row.get('exit_role')!='BROKER_TARGET' and now>=aware(datetime.fromisoformat(row['expires_at']))) or
                         lower_to_bid)):
                    return self.coordinator.cancel(self.binding,row['id'])
            if reason in ('STOP','STEP') and any(r['state'] in ('SUBMITTING','UNCERTAIN','CANCEL_UNCERTAIN','RECONCILIATION_REQUIRED')
                    or now-aware(datetime.fromisoformat(r['updated_at']))>=timedelta(seconds=5) for r in active):
                code='LIVE_STOP_EXIT_CONFIRMATION_PENDING' if reason=='STOP' else 'LIVE_STEP_EXIT_CONFIRMATION_PENDING'
                self.exit_observations[buy['contract']].update(state=code)
                return dict(id=buy['id'],state='LIVE_EXIT_REQUIRES_REVIEW',code=code)
            return None
        quantity=min(bought-sold,self.ledger.available_to_close(self.binding,buy['contract']))
        if quantity<=0:return None
        if _unsent_retry is None and now<self._exit_retry_after.get(buy['id'],now):
            self.exit_observations[buy['contract']].update(state='LIVE_EXIT_NOT_DISPATCHED')
            return dict(id=buy['id'],state='LIVE_EXIT_REQUIRES_REVIEW',code='LIVE_EXIT_NOT_DISPATCHED')
        retry_proof=None
        if rejected:
            retry_proof=self.exit_retry_proof(buy,rejected,quantity)
            if retry_proof is None:raise RealOrderBlocked('LIVE_EXIT_REJECTION_REQUIRES_REVIEW')
        until=min(stamp+timedelta(seconds=freshness),aware(end))
        if contract.price_increment is None:
            if reason=='TARGET' and bid<cost*(1+decimal(plan['target'])/100):return None
            draft=prepare_observed_limit(contract,instruction='SELL_TO_CLOSE',quantity=quantity,now=now,valid_until=until)
        else:
            limit=bid if reason!='TARGET' else price_on_tick(cost*(1+decimal(plan['target'])/100),contract.price_increment,up=True)
            draft=prepare_option_limit(contract,instruction='SELL_TO_CLOSE',quantity=quantity,now=now,valid_until=until,close_limit=limit)
        arguments=dict(intent=buy['id']+':EXIT:'+str(len(children)),
            contract=draft.contract,instruction=draft.instruction,quantity=quantity,limit=draft.limit,
            price_increment=contract.price_increment,expires_at=draft.expires_at,parent_id=buy['id'],price_validation=draft.price_validation,
            exit_retry_proof=retry_proof)
        if self.exit_atomic_claim_enabled:
            result=self._prepare_submit_owned_exit(draft,arguments,retry_proof)
        else:
            row=self.ledger.prepare(self.binding,**arguments)
            self._drafts[row['id']]=draft
            if retry_proof is not None:self._exit_retry_permits[row['id']]=dict(retry_proof)
            result=self._submit_owned_exit(row,draft)
        self.exit_observations[buy['contract']].update(state='EXIT_ORDER_'+result['state'],limit=result['limit'])
        if result['state']=='EXPIRED' and 'ORDER_HTTP_NOT_ATTEMPTED' in result.get('issues',[]):
            self.exit_observations[buy['contract']].update(state='LIVE_EXIT_NOT_DISPATCHED')
            self._exit_retry_after[buy['id']]=aware(self.clock())+timedelta(seconds=1)
            if _allow_unsent_retry and self._expired_unsent_exit(result,buy):
                # One immediate refresh, not another monitor turn or blind POST.
                # _exit repeats ownership, manual-hold, quantity, session, quote,
                # stop-priority, reservation and transport checks with new data.
                return self._exit(buy,_allow_unsent_retry=False,_unsent_retry=(result['id'],stamp))
        return result

    def close_manually(self,buy_id):
        with self._lock:
            row=self.ledger.trigger_exit(self.binding,buy_id,'MANUAL')
            return self._exit(row)
