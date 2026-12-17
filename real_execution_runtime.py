"""Explicit wiring and independent entry/exit loops for the real module.

Nothing starts on import or when the dashboard mode changes. The application
host must provide current, server-verified readiness and signal/quote adapters.
No boolean from a widget is a readiness source.
"""
from datetime import datetime, timezone
from threading import Event, Lock, Thread
import time

from real_execution_service import RealExecutionService
from real_order_ledger import RealOrderLedger, RealOrderCoordinator
from schwab_connection import SchwabReadOnlyClient
from schwab_order_gateway import SchwabOrderGateway


def connect_live_execution(context, *, quote_contract, entry_ready, signal_current,
                           ledger=None, clock=lambda:datetime.now(timezone.utc), gateway_factory=SchwabOrderGateway,
                           entry_admission=None,exit_session_provider=None,entry_quote_provider=None,entry_cost=None,
                           submission_receipts=None,entry_signal_source=None,pending_entry_quote_provider=None):
    """Wire only this explicit private account; construction never sends an order."""
    ledger=ledger if ledger is not None else RealOrderLedger(clock=clock)
    reader=SchwabReadOnlyClient(context.oauth)
    service=RealExecutionService(binding=context.binding,account_number=context.account_number,
        ledger=ledger,coordinator=None,
        read_order=lambda identity:reader.order(context.account_hash,identity,clock()),
        quote_contract=quote_contract,entry_ready=entry_ready,signal_current=signal_current,clock=clock,
        entry_admission=entry_admission,exit_session_provider=exit_session_provider,entry_quote_provider=entry_quote_provider,entry_cost=entry_cost,
        entry_signal_source=entry_signal_source,pending_entry_quote_provider=pending_entry_quote_provider)
    gateway=gateway_factory(account_hash=context.account_hash,account_binding=context.binding,oauth=context.oauth,
        draft_provider=service.draft_for,commit_guard=service.commit_guard,utcnow=clock)
    from real_entry_latency import EntryLatency
    metrics=EntryLatency(clock=clock)
    service.entry_metrics=metrics;gateway.entry_metrics=metrics

    def grant(binding,identity,action):
        if binding!=context.binding:return False
        if action=='SUBMIT' and identity in service._active_entry_submissions:
            return service.active_entry_grant(binding,identity)
        if action=='SUBMIT' and identity in service._active_exit_submissions:
            return service.active_exit_grant(binding,identity)
        row=next((r for r in ledger.requests(binding) if r['id']==identity),None)
        if row is None:return False
        if action=='CANCEL':return row['broker_id'] is not None
        if action!='SUBMIT':return False
        service.draft_for(row)
        if row['instruction']=='BUY_TO_OPEN':
            # An old prepared row or a restarted process is not a live dispatch.
            return False
        return row.get('parent_id') is not None

    service.coordinator=RealOrderCoordinator(ledger,gateway,grant,receipts=submission_receipts)
    service.coordinator.entry_metrics=metrics
    return service


class RealExecutionWorker:
    """Two bounded loops; slow GET/cancel observation never holds the entry loop.

    The process supervisor still has to own/restart this worker. A browser tab
    is not a supervisor. This class does not install or change Windows tasks.
    """
    def __init__(self,queue,execution,prepare_entry,*,monotonic=time.monotonic,preparation=None,
                 separate_observation=False,notices=None,signal_wakeup=None,signal_symbols=None):
        self.queue=queue;self.execution=execution;self.prepare_entry=prepare_entry
        self._clock=monotonic;self._stop=Event();self._wake=signal_wakeup if signal_wakeup is not None else Event();self._mutex=Lock()
        self._order_wake=Event();self._target_wake=Event();self._notice_wake=Event();self._exit_wake=Event()
        self._price_wake=Event()
        coordinator=getattr(execution,'coordinator',None)
        if coordinator is not None:coordinator.submission_observer=self._order_wake.set
        self._threads=[];self._heartbeat={};self._last_errors={};self._turn_seconds={}
        from real_live_commands import CommandExecution
        observation_target=execution.execution if isinstance(execution,CommandExecution) else execution
        observation_target.order_observation_observer=self._observed_order
        self._running_since={};self._slow_turns={}
        self.preparation=preparation
        self.separate_observation=separate_observation;self.notices=notices
        self.targets=None
        self.signal_symbols=signal_symbols
        self.external_closes=None
        self.commands=None
        self.diagnostics=None
        self.position_prices=None;self.exit_calendar=None
        if getattr(execution,'entry_requote_enabled',False) is True:
            execution.set_entry_quote_wakeup(self._order_wake.set)

    def start(self):
        with self._mutex:
            if self._threads:raise RuntimeError('LIVE_WORKER_ALREADY_STARTED')
            roles=[('exits',.2 if self.separate_observation else 1.),('entries',.2)]
            if self.separate_observation:roles.append(('orders',1.))
            if getattr(self.execution,'entry_requote_enabled',False) is True:roles.append(('entry_quotes',.5))
            if self.notices is not None:roles.append(('notices',.5))
            if self.targets is not None:roles.append(('targets',.2))
            if self.external_closes is not None:roles.append(('external_closes',2.))
            if self.preparation is not None:roles.append(('preparation',2.))
            if self.commands is not None:roles.append(('commands',.2))
            if self.diagnostics is not None:roles.append(('diagnostics',.2))
            if self.position_prices is not None:roles.append(('position_quotes',.2))
            if self.exit_calendar is not None:roles.append(('exit_calendar',.5))
            for role,interval in roles:
                thread=Thread(target=self._loop,args=(role,interval),name='JJTrade-real-'+role,daemon=True)
                self._threads.append(thread)
            for thread in self._threads:thread.start()

    def notify_signal(self):self._wake.set()

    def _observed_order(self,row):
        # Called AFTER one exact broker snapshot has been durably reconciled.
        # Event signals only: a slow later GET cannot postpone exits or notices.
        if row.get('fills'):
            self._exit_wake.set();self._notice_wake.set();self._target_wake.set()
            self._price_wake.set()
        if row.get('fills') or row.get('state') in ('CANCELED','REJECTED','EXPIRED'):
            self._wake.set()

    def _loop(self,role,interval):
        while not self._stop.is_set():
            event=(self._wake if role=='entries' else
                {'orders':self._order_wake,'targets':self._target_wake,'notices':self._notice_wake,
                 'exits':self._exit_wake,'position_quotes':self._price_wake}.get(role))
            # This turn handles the state that woke it. Consume manual-reset
            # hints BEFORE reading that state; a new quote/fill arriving during
            # the turn must survive and start the next check without a timer.
            # SignalWakeup.clear is deliberately a no-op for native auto-reset.
            if event is not None:event.clear()
            started=self._clock()
            with self._mutex:self._running_since[role]=started
            error=None
            try:
                if role=='exits':
                    events=self.execution.monitor_positions() if self.separate_observation else self.execution.poll()
                    if any(r.get('state') in ('LIVE_ORDER_READ_UNAVAILABLE','LIVE_EXIT_REQUIRES_REVIEW')
                            or 'ORDER_HTTP_NOT_ATTEMPTED' in r.get('issues',[]) for r in events):
                        error='LIVE_MONITOR_REQUIRES_REVIEW'
                elif role=='orders':
                    events=self.execution.observe_orders()
                    if any(r.get('state')=='LIVE_ORDER_READ_UNAVAILABLE' for r in events):error='LIVE_ORDER_MONITOR_REQUIRES_REVIEW'
                    if any(r.get('fills') for r in events):
                        self._target_wake.set();self._notice_wake.set()
                    if any(r.get('fills') or r.get('state') in ('CANCELED','REJECTED','EXPIRED') for r in events):
                        # Confirmed evidence can release a reservation or change
                        # owned size. Check exits without the periodic wait.
                        self._exit_wake.set()
                        self._wake.set()
                elif role=='notices':self.notices.step()
                elif role=='targets':self.targets.step()
                elif role=='external_closes':self.external_closes.step()
                elif role=='preparation':self.preparation.step()
                elif role=='entry_quotes':self.execution.observe_pending_entry_quotes()
                elif role=='commands':self.commands()
                elif role=='diagnostics':self.diagnostics()
                elif role=='position_quotes':self.position_prices.step()
                elif role=='exit_calendar':self.exit_calendar.step()
                else:
                    kwargs=dict(monitor=False)
                    if self.signal_symbols is not None:kwargs['signal_symbols']=self.signal_symbols
                    self.queue.step(self.execution.binding,self.execution,self.prepare_entry,**kwargs)
            except Exception:
                error=('LIVE_MONITOR_REQUIRES_REVIEW' if role=='exits' else
                    'LIVE_ORDER_MONITOR_REQUIRES_REVIEW' if role=='orders' else
                    'LIVE_EXECUTION_NOTICE_UNAVAILABLE' if role=='notices' else
                    'LIVE_BROKER_TARGET_UNAVAILABLE' if role=='targets' else
                    'LIVE_EXTERNAL_CLOSE_MONITOR_UNAVAILABLE' if role=='external_closes' else
                    'LIVE_MANUAL_COMMANDS_UNAVAILABLE' if role=='commands' else
                    'LIVE_ENTRY_DIAGNOSTICS_UNAVAILABLE' if role=='diagnostics' else
                    'LIVE_POSITION_QUOTES_UNAVAILABLE' if role=='position_quotes' else
                    'LIVE_EXIT_CALENDAR_NOT_CURRENT' if role=='exit_calendar' else
                    'LIVE_PREPARATION_UNAVAILABLE' if role=='preparation' else 'LIVE_ENTRY_REQUIRES_REVIEW')
            with self._mutex:
                self._heartbeat[role]=self._clock();self._last_errors[role]=error
                self._turn_seconds[role]=self._heartbeat[role]-started
                self._running_since.pop(role,None)
                if self._turn_seconds[role]>=1:
                    previous=self._slow_turns.get(role,{})
                    self._slow_turns[role]=dict(seconds=round(self._turn_seconds[role],3),
                        count=previous.get('count',0)+1,frames=previous.get('frames',[]))
            if event is not None:
                event.wait(max(0.,interval-(self._clock()-started)))
            else:self._stop.wait(max(0.,interval-(self._clock()-started)))
        if role=='exit_calendar':
            close=getattr(self.exit_calendar,'close',None)
            if callable(close):close()

    def status(self):
        with self._mutex:
            now=self._clock()
            active={role:round(max(0.,now-stamp),3) for role,stamp in self._running_since.items()}
            delayed={role for role,seconds in active.items() if seconds>=1}
            if delayed:
                # Only a delayed turn: function/file/line, never locals or text
                # of broker responses. Retain evidence after it recovers.
                import sys,os
                frames=sys._current_frames()
                for thread in self._threads:
                    role=thread.name.removeprefix('JJTrade-real-')
                    if role not in delayed:continue
                    frame=frames.get(thread.ident);stack=[]
                    while frame is not None and len(stack)<8:
                        stack.append(dict(function=frame.f_code.co_name,
                            file=os.path.basename(frame.f_code.co_filename),line=frame.f_lineno))
                        frame=frame.f_back
                    old=self._slow_turns.get(role,{})
                    self._slow_turns[role]=dict(seconds=active[role],count=old.get('count',0),frames=stack)
            return dict(started=bool(self._threads),
                entry_dispatch_latency_revision=__import__('real_entry_latency').REVISION,
                entry_guard_snapshot_revision=__import__('real_execution_service').ENTRY_GUARD_SNAPSHOT_REVISION,
                journal_request_projection_revision=__import__('real_order_ledger').JOURNAL_REQUEST_PROJECTION_REVISION,
                entry_active_grant_revision=1,entry_confirmation_wakeup_revision=1,
                entry_atomic_claim_revision=1 if getattr(self.execution,'entry_atomic_claim_enabled',False) is True else 0,
                exit_atomic_claim_revision=1 if getattr(self.execution,'exit_atomic_claim_enabled',False) is True else 0,
                exit_dispatch_recovery_revision=__import__('real_execution_service').EXIT_DISPATCH_RECOVERY_REVISION,
                order_confirmation_fast_revision=__import__('real_execution_service').ORDER_CONFIRMATION_FAST_REVISION,
                current_publication_revision=__import__('real_live_storage').CURRENT_PUBLICATION_REVISION,
                bounded_storage_mutex_revision=__import__('real_live_storage').BOUNDED_MUTEX_REVISION,
                entry_deferred_diagnostics_revision=1 if self.diagnostics is not None else 0,
                entry_queue_current_revision=__import__('real_automatic_queue').CURRENT_PLAN_READ_REVISION,
                entry_schedule_publication_revision=__import__('real_automatic_queue').SCHEDULING_PUBLICATION_REVISION,
                entry_unsent_cleanup_revision=__import__('real_automatic_queue').UNSENT_CLEANUP_REVISION,
                exit_scheduling_publication_revision=__import__('real_execution_service').EXIT_SCHEDULING_PUBLICATION_REVISION,
                exit_inputs_revision=1 if self.position_prices is not None and self.exit_calendar is not None else 0,
                exit_calendar_reader_revision=getattr(getattr(self.exit_calendar,'reader',None),'revision',0),
                position_quotes_current=bool(self.position_prices is None or (not self._stop.is_set() and
                    'position_quotes' in self._heartbeat and now-self._heartbeat['position_quotes']<3 and not self._last_errors.get('position_quotes'))),
                exit_calendar_current=bool(self.exit_calendar is None or (not self._stop.is_set() and
                    'exit_calendar' in self._heartbeat and now-self._heartbeat['exit_calendar']<3 and not self._last_errors.get('exit_calendar'))),
                entry_dispatch_timing=(self.execution.entry_metrics.snapshot()
                    if getattr(self.execution,'entry_metrics',None) is not None else {}),
                monitor_latency_revision=1,exit_observation_wakeup_revision=1,
                wakeup_handoff_revision=2,
                manual_command_isolation_revision=1 if self.commands is not None else 0,
                commands_current=bool(self.commands is None or (not self._stop.is_set() and
                    'commands' in self._heartbeat and now-self._heartbeat['commands']<3 and
                    self._last_errors.get('commands') is None)),
                external_close_attribution_revision=__import__('real_external_closes').EXTERNAL_CLOSE_ATTRIBUTION_REVISION,
                step_profit_revision=__import__('real_step_profit').REVISION,
                entry_requote_revision=__import__('real_entry_requote').REVISION,
                entry_requote_enabled=getattr(self.execution,'entry_requote_enabled',False) is True,
                entry_source_refresh_revision=1 if callable(getattr(self.execution,'entry_signal_source',None)) else 0,
                pending_entry_quote_reader_revision=1 if callable(getattr(self.execution,'pending_entry_quote_provider',None)) else 0,
                step_exit_watch_revision=__import__('real_execution_service').STEP_EXIT_WATCH_REVISION,
                stop_exit_recovery_revision=__import__('real_execution_service').STOP_EXIT_RECOVERY_REVISION,active_turn_seconds=active,
                slow_turns={role:dict(value,frames=[dict(f) for f in value['frames']]) for role,value in self._slow_turns.items()},
                market_wakeup_revision=1,market_wakeup_native=bool(getattr(self._wake,'native',False)),
                entry_signal_hints_revision=getattr(self.signal_symbols,'revision',1) if self.signal_symbols is not None else 0,
                external_closes_current=bool(self.external_closes is None or (not self._stop.is_set() and
                    'external_closes' in self._heartbeat and now-self._heartbeat['external_closes']<5 and
                    self._last_errors.get('external_closes') is None)),
                orders_current=bool(not self.separate_observation or (not self._stop.is_set() and
                    'orders' in self._heartbeat and now-self._heartbeat['orders']<3 and self._last_errors.get('orders') is None)),
                targets_current=bool(self.targets is None or (not self._stop.is_set() and
                    'targets' in self._heartbeat and now-self._heartbeat['targets']<3 and self._last_errors.get('targets') is None)),
                notices_current=bool(self.notices is None or (not self._stop.is_set() and
                    'notices' in self._heartbeat and now-self._heartbeat['notices']<3 and self._last_errors.get('notices') is None)),
                exits_current=bool(not self._stop.is_set() and 'exits' in self._heartbeat and now-self._heartbeat['exits']<3 and
                    self._last_errors.get('exits') is None),
                entries_current=bool(not self._stop.is_set() and 'entries' in self._heartbeat and now-self._heartbeat['entries']<3 and
                    self._last_errors.get('entries') is None),
                errors=dict(self._last_errors),
                heartbeat_age_seconds={role:round(now-stamp,3) for role,stamp in self._heartbeat.items()},
                turn_seconds={role:round(value,3) for role,value in self._turn_seconds.items()})

    def shutdown(self):
        """Host shutdown only; pausing entries uses queue.pause instead."""
        self._stop.set();self._wake.set()
        self._order_wake.set();self._target_wake.set();self._notice_wake.set()
        self._exit_wake.set()
        self._price_wake.set()
        for thread in self._threads:thread.join(timeout=.25)
        close=getattr(self._wake,'close',None)
        if callable(close) and not any(t.is_alive() and t.name.endswith('-entries') for t in self._threads):close()


class RealLiveRuntime:
    """Host-owned runtime handle; the dashboard only arms/pauses its queue.

    configuration_ready must verify the connected account/protocol/cost/price
    configuration on the server. session_provider must use the official stored
    calendar, not a weekday or fixed-hour approximation.
    """
    def __init__(self, *, queue, execution, prepare_entry, configuration_ready, session_provider):
        self.queue=queue;self.execution=execution;self.binding=execution.binding
        self.configuration_ready=configuration_ready;self.session_provider=session_provider
        self.worker=RealExecutionWorker(queue,execution,prepare_entry)

    def start(self):
        if self.configuration_ready() is not True:raise RuntimeError('LIVE_EXECUTOR_NOT_VERIFIED')
        self.worker.start()

    def can_arm(self):
        return self.configuration_ready() is True and self.worker.status()['exits_current']

    def arm(self,rows,*,repeat_new_signals=False,first_entry_only=True):
        start,end=self.session_provider()
        return self.queue.arm(self.binding,rows,session_open=start,session_close=end,execution_ready=self.can_arm,
            repeat_new_signals=repeat_new_signals,first_entry_only=first_entry_only)

    def pause(self):return self.queue.pause(self.binding)
