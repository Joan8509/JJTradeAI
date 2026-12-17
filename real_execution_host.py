"""Owner-only supervised REAL host. No selected account or armed queue: no orders.

Started by the existing Password-logon interface task, separate from Streamlit,
collector and radar. A cross-process singleton prevents a second real executor.
Private configuration/status/diagnostics use DPAPI; errors never print bodies.
"""
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
import os,time
from threading import Thread

from schwab_connection import aware,SchwabReadOnlyClient
from real_live_storage import RealEncryptedStore as EncryptedSchwabStore
from real_account_readonly import owner_account_client,account_rows,AccountPreviewContext
from real_live_control import RealControlStore,RealHostStatusStore,control_document,ROOT
from real_automatic_queue import RealAutomaticQueue
from real_order_ledger import RealOrderLedger
from real_execution_runtime import connect_live_execution,RealExecutionWorker
from real_live_capital import RealCapitalGuard
from real_live_opportunities import RealOpportunities
from schwab_preview_client import SchwabPreviewClient
from bollinger_expansion import (MINIMUM_BAND_EXPANSION_PCT,
    MINIMUM_PRIOR_BANDWIDTH_PCT, PRIOR_BANDWIDTH_REVISION)
from bollinger_phone_worker import STRATEGY_VERSION


class RealDiagnosticStore(EncryptedSchwabStore):
    def __init__(self,*,error=False):
        self.path=ROOT/'exports/private_runtime'/('real_preview_error.dpapi' if error else 'real_preview_diagnostic.dpapi')


def owner_real_market_data():
    from manual_trade_service import owner_market_data
    market=owner_market_data()
    market.entry_quote_batches=True
    market.entry_catalog_recovery=True
    market.entry_two_expiry_batches=True
    market.background_yield=True
    market.position_quote_isolation=True
    market.entry_symbol_isolation=True
    market.position_quote_timeout=3.
    # Same encrypted market vault; native SID and bounded locks only in REAL.
    market.client.oauth.store=EncryptedSchwabStore()
    return market


class RealExecutionHost:
    def __init__(self,*,clock=lambda:datetime.now(timezone.utc),diagnostic_only=False):
        self.clock=clock;self.binding=None;self.capital=None;self.worker=None;self.context=None
        self.market=None;self.queue=RealAutomaticQueue();self.ledger=RealOrderLedger()
        self.last_refresh=0.;self.last_protocol=0.;self.protocol=None
        self._refresh_thread=None
        self._protocol_thread=None
        self._market_auth_thread=None;self._last_market_auth=0.;self._market_auth=None
        self.diagnostic_only=diagnostic_only;self.opportunities={}
        self.entry_failures={}
        self.entry_provider=None
        self.protocol_error=None
        self.deployment_hold=True
        self.diagnostic_shape=None
        self.collector_health=None
        self._host_stage='STARTING';self._host_last_error=None;self._host_error_count=0

    def _status(self,blockers):
        self._host_stage='STATUS_MONITORS'
        worker=self.worker.status() if self.worker else dict(started=False,exits_current=False,entries_current=False)
        account_ready=self.capital.account_ready() if self.capital else False
        collector=self.collector_health.status() if self.collector_health is not None else dict(current=False,state='UNAVAILABLE')
        if collector.get('current') is not True:blockers=list(blockers)+['LIVE_COLLECTOR_NOT_CURRENT']
        if not worker['exits_current']:blockers=list(blockers)+['LIVE_EXIT_MONITOR_NOT_CURRENT']
        if not worker.get('entries_current'):blockers=list(blockers)+['LIVE_ENTRY_MONITOR_NOT_CURRENT']
        if worker.get('orders_current') is False:blockers=list(blockers)+['LIVE_ORDER_MONITOR_NOT_CURRENT']
        if worker.get('external_closes_current') is False:blockers=list(blockers)+['LIVE_EXTERNAL_CLOSE_MONITOR_NOT_CURRENT']
        if worker.get('position_quotes_current') is False:blockers=list(blockers)+['LIVE_POSITION_QUOTES_UNAVAILABLE']
        if worker.get('exit_calendar_current') is False:blockers=list(blockers)+['LIVE_EXIT_CALENDAR_NOT_CURRENT']
        if self.deployment_hold:blockers=list(blockers)+['LIVE_DEPLOYMENT_VALIDATION_IN_PROGRESS']
        market_current=self._market_authorization_current()
        if not market_current:blockers=list(blockers)+[self._market_authorization_blocker()]
        external_hold=False
        if self.worker:
            self._host_stage='STATUS_JOURNAL'
            # Informational publication only. Do not queue behind an execution
            # journal writer; admission/reconciliation keep their locked reads.
            rows=self.worker.execution.ledger.display_requests(self.binding)
            external_hold=isinstance(rows,list) and any(r.get('external_close_hold') for r in rows)
        if external_hold:blockers=list(blockers)+['LIVE_EXTERNAL_CLOSE_REQUIRES_RECONCILIATION']
        ready=bool(not blockers and collector.get('current') is True and not self.diagnostic_only and not self.deployment_hold and self.protocol and account_ready and
            market_current and worker['exits_current'] and worker['entries_current'] and worker.get('orders_current',True)
            and worker.get('external_closes_current',True) and not external_hold)
        value=dict(purpose='REAL_HOST_STATUS_V1',checked_at=aware(self.clock()).isoformat(),pid=os.getpid(),
            binding=self.binding,ready_to_arm=ready,account_current=account_ready,protocol_verified=bool(self.protocol),
            blockers=sorted(set(blockers)),worker=worker,orders_enabled_for_armed_queue_only=True)
        value['opportunities']=dict(self.opportunities)
        value['collector_health']=collector
        value['collector_readiness_revision']=1
        value['closed_position_scan_revision']=1
        value['option_market_authorization_current']=market_current
        account_auth=self.capital.authorization_status() if self.capital else 'UNKNOWN'
        value['account_authorization_state']=account_auth if isinstance(account_auth,str) and account_auth in ('CURRENT','REAUTHORIZE','UNKNOWN') else 'UNKNOWN'
        value['readiness_information_revision']=1
        value['entry_failures']=dict(self.entry_failures)
        if self.entry_provider is not None:
            value['entry_preparation_timing']=self.entry_provider.timing_status()
            value['entry_attempts']=self.entry_provider.attempt_status()
            value['position_quote_watch']=self.entry_provider.position_quote_status()
            value['position_quote_isolation_revision']=1 if getattr(self.market,'position_quote_isolation',False) is True else 0
            value['position_quote_timeout_seconds']=getattr(self.market,'position_quote_timeout',None)
            quality_minimum=getattr(self.entry_provider,'post_opening_min_exposure_pct',None)
            if isinstance(quality_minimum,Decimal):
                value['entry_quality_revision']=__import__('real_entry_quality').REVISION
                value['entry_post_opening_min_exposure_pct']=str(quality_minimum)
                value['entry_quality_opening_exempt_candles']=['09:30','09:45']
                quality_maximum=getattr(self.entry_provider,'maximum_exposure_pct',None)
                value['entry_maximum_exposure_pct']=str(quality_maximum) if isinstance(quality_maximum,Decimal) else None
                value['entry_maximum_exposure_opening_exempt']=True
                value['entry_quality']=self.entry_provider.quality_status()
        if self.entry_provider is not None and self.entry_provider.evidence_recorder is not None:
            value['option_evidence']=self.entry_provider.evidence_recorder.status()
            # The status thread already owns these copies. Archive them through
            # the existing evidence writer, never on the trading threads.
            try:self.entry_provider.evidence_recorder.record_entry_trace(
                worker.get('entry_dispatch_timing',{}),value.get('entry_attempts',{}))
            except Exception:pass
            value['entry_timing_archive_revision']=__import__('real_entry_trace').REVISION
        value['entry_state_reader_revision']=getattr(getattr(getattr(self.entry_provider,'reader',None),'read_state',None),'revision',0)
        value['entry_selected_revalidation_revision']=getattr(self.entry_provider,'selected_revalidation_revision',0)
        value['entry_diagnostic_nonblocking_revision']=getattr(self.entry_provider,'diagnostic_nonblocking_revision',0)
        value['option_evidence_nonblocking_revision']=__import__('option_evidence_recorder').NONBLOCKING_REVISION
        value['position_watch_nonblocking_revision']=__import__('position_quote_watch').NONBLOCKING_REVISION
        value['entry_itm_preference_revision']=getattr(self.entry_provider,'itm_preference_revision',0)
        value['entry_next_expiration_revision']=1 if getattr(self.entry_provider,'allow_next_expiration',False) is True else 0
        value['entry_two_expiry_quote_revision']=1 if (self.market is not None and self.market.entry_two_expiry_batches is True and
            getattr(self.entry_provider,'reuse_expiration_response',False) is True) else 0
        value['exit_calendar_latency_revision']=1
        from schwab_execution_snapshot import CANCEL_ACTIVITY_REVISION
        value['cancel_activity_revision']=CANCEL_ACTIVITY_REVISION
        from real_order_ledger import JOURNAL_CHANGE_ONLY_REVISION
        value['journal_change_only_revision']=JOURNAL_CHANGE_ONLY_REVISION
        value['entry_funding_selection_revision']=1
        value['entry_funding_precheck_revision']=(1 if getattr(self.entry_provider,'quick_funding_precheck',False) is True else 0)
        value['entry_attempt_diagnostics_revision']=1
        value['market_request_budget_revision']=(getattr(self.market.client.transport,'shared_data_budget_revision',0)
            if self.market is not None else 0)
        value['market_retry_status']=self.market.retry_status() if self.market is not None else None
        pacing=getattr(self.entry_provider,'search_pacing',None)
        value['entry_request_pacing']=pacing.status() if pacing is not None else None
        value['entry_exact_recovery_quote_revision']=1 if getattr(self.entry_provider,'exact_recovery_quotes',False) is True else 0
        value['entry_dispatch_reservation_revision']=1
        value['display_budget_isolation_revision']=2
        value['host_error_diagnostics_revision']=1
        value['status_publication_isolation_revision']=1
        value['last_host_error']=dict(self._host_last_error) if self._host_last_error is not None else None
        value['host_error_count']=self._host_error_count
        value['entry_quote_batch_revision']=1 if self.market is not None and self.market.entry_quote_batches is True else 0
        value['entry_catalog_recovery_revision']=1 if getattr(self.market,'entry_catalog_recovery',False) is True else 0
        value['entry_background_yield_revision']=1 if self.market is not None and self.market.background_yield is True else 0
        value['entry_symbol_isolation_revision']=1 if getattr(self.market,'entry_symbol_isolation',False) is True else 0
        value['submission_receipt_recovery_revision']=1
        value['exit_recovery_revision']=1
        value['strategy_version']=STRATEGY_VERSION
        value['initial_opening_required_revision']=1
        value['breakout_clock_revision']=1
        value['market_wakeup_revision']=1
        if self.worker:
            observations=getattr(self.worker.execution,'exit_observations',None)
            if isinstance(observations,dict):value['exit_observations']=dict(observations)
            if self.worker.notices is not None:value['execution_notices']=self.worker.notices.status()
            if self.worker.targets is not None:
                value['broker_target_orders']=self.worker.targets.status()
                value['broker_profit_targets_enabled']=True
            external=getattr(self.worker,'external_closes',None)
            if external is not None:
                value['external_manual_closes']=external.status()
                value['external_manual_close_detection_enabled']=True
        value['minimum_band_expansion_pct']=MINIMUM_BAND_EXPANSION_PCT
        value['minimum_prior_bandwidth_pct']=MINIMUM_PRIOR_BANDWIDTH_PCT
        value['prior_bandwidth_revision']=PRIOR_BANDWIDTH_REVISION
        value['connection_continuity_revision']=1
        if self.capital:
            self._host_stage='STATUS_BUDGET'
            try:value['budget']=self.capital.display_budget_snapshot()
            except Exception:value['budget']=None
        if self.worker and self.worker.preparation is not None:
            value['entry_preparation']=self.worker.preparation.status()
        if self.worker and self.worker.position_prices is not None:
            value['owned_position_quotes']=self.worker.position_prices.status()
        value['protocol_error']=self.protocol_error
        value['diagnostic_shape']=self.diagnostic_shape
        if self.capital and self.capital.account:
            value['positions_reported']=isinstance(self.capital.account.get('positions'),list)
        store=RealHostStatusStore()
        self._host_stage='STATUS_PUBLICATION'
        with store.locked():store.save(value)

    def cycle(self):
        """Keep supervising without losing the origin of an intermittent error.

        Retain only a stage/type/OS error number, never messages or locals.
        No order/HTTP retries, new entry permission or monitor restart here.
        """
        try:self.tick()
        except Exception as error:
            self._host_error_count+=1
            self._host_last_error=dict(at=aware(self.clock()).isoformat(),stage=self._host_stage,
                kind=type(error).__name__,errno=getattr(error,'errno',None),winerror=getattr(error,'winerror',None))
            publication_busy=(isinstance(error,OSError) and (
                getattr(error,'winerror',None) in (5,32,33) or
                isinstance(error,PermissionError) and error.errno==13 and getattr(error,'winerror',None) is None))
            if self._host_stage=='STATUS_PUBLICATION' and publication_busy:
                # This is the display file, never the execution journal or an
                # order. Keep the original publication timestamp/deadline and
                # try a fresh normal cycle, without labelling healthy monitors
                # as failed or retrying the current action/publication here.
                return
            try:self._status(['LIVE_HOST_REQUIRES_REVIEW'])
            except Exception:pass

    def _market_authorization_current(self):
        value=self._market_auth
        return bool(value and value['state']=='CURRENT' and 0<=time.monotonic()-value['checked']<45)

    def _market_authorization_blocker(self):
        value=self._market_auth
        return 'LIVE_OPTION_DATA_REAUTHORIZE' if value and value['state']=='REAUTHORIZE' else 'LIVE_OPTION_DATA_AUTH_NOT_CURRENT'

    def _refresh_market_authorization(self):
        # OAuth access normally reads the persisted token; refresh happens ahead
        # of expiry on this background thread, never while holding the host loop.
        # No quotes, preview or order is requested, and no token is published.
        try:
            self.market.client.oauth.access(aware(self.clock()))
            state='CURRENT'
        except Exception as error:
            state='REAUTHORIZE' if getattr(error,'code',None) in (
                'AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED') else 'UNAVAILABLE'
        self._market_auth=dict(state=state,checked=time.monotonic())

    def _connect(self,config):
        selected=config['account'];client=owner_account_client()
        from hashlib import sha256
        fingerprint=sha256(('JJTRADE_ACCOUNT_PREPARATION_V1\0'+selected['account_number']+'\0'+selected['account_hash']).encode()).hexdigest()
        if fingerprint!=selected['binding']:raise ValueError('LIVE_ACCOUNT_BINDING_INVALID')
        pairs=account_rows(client.accounts(aware(self.clock())))
        if (selected['account_number'],selected['account_hash']) not in pairs:raise ValueError('LIVE_SELECTED_ACCOUNT_NOT_LINKED')
        context=AccountPreviewContext(selected['binding'],selected['account_number'],selected['account_hash'],client.oauth)
        market=owner_real_market_data()
        proof=config.get('protocol') or {}
        wire=proof.get('wire','PREVIEW_ORDER_STRATEGY_V1')
        from real_preview_warning_policy import accepted_warning_codes
        guard=RealCapitalGuard(context,client,SchwabPreviewClient(context,wire_format=wire,
            accepted_warning_codes=accepted_warning_codes(config,context.binding,now=aware(self.clock()))),self.ledger,clock=self.clock)
        guard.preview.prepare_transport()
        from option_evidence_recorder import OptionEvidenceRecorder
        evidence=OptionEvidenceRecorder(clock=self.clock);evidence.start()
        from real_entry_quality import POST_OPENING_MINIMUM_PCT,MAXIMUM_EXPOSURE_PCT
        provider=RealOpportunities(market,guard,clock=self.clock,evidence_recorder=evidence,quick_funding_precheck=True,
            allow_next_expiration=True,reuse_expiration_response=True,post_opening_min_exposure_pct=POST_OPENING_MINIMUM_PCT,
            maximum_exposure_pct=MAXIMUM_EXPOSURE_PCT,
            defer_contract_diagnostics=True)
        self.entry_provider=provider
        from real_entry_request_pacing import EntrySearchPacing
        provider.search_pacing=EntrySearchPacing(monotonic=provider._monotonic)
        provider.exact_recovery_quotes=True
        from real_submission_receipts import RealSubmissionReceipts
        execution=connect_live_execution(context,quote_contract=provider.quote_contract,
            entry_ready=lambda:not self.deployment_hold and self._market_authorization_current() and guard.entry_ready(),
            signal_current=provider.signal_current,entry_admission=guard.permits,ledger=self.ledger,clock=self.clock,
            exit_session_provider=__import__('real_live_control').exit_official_session,entry_quote_provider=provider.entry_contract,
            entry_cost=guard.estimated_cost,submission_receipts=RealSubmissionReceipts(),
            entry_signal_source=provider.current_entry_source,pending_entry_quote_provider=provider.quote_contract)
        execution.exit_admission=guard.exit_permitted
        execution.exit_admission_rows=guard.exit_permitted
        execution.entry_requote_enabled=True
        execution.entry_atomic_claim_enabled=True
        execution.exit_atomic_claim_enabled=True
        def requote_scope(request):
            plan=self.queue.read_current(context.binding)
            return bool(plan and plan.get('first_entry_only') and not plan['paused'] and not plan.get('entry_consumed')
                and any(r['id']==plan.get('entry_owner') and r.get('request_id')==request['id']
                    and r['state']=='ORDER_SENT' for r in plan['rows']))
        execution.entry_requote_scope=requote_scope
        guard.owns_active_submission=execution.owns_active_submission
        execution.exit_retry_proof=guard.rejected_exit_retry_proof
        execution.coordinator.gateway.prepare_transport()
        self.binding=context.binding;self.context=context;self.capital=guard;self.market=market
        self.protocol=(proof.get('binding')==self.binding and proof.get('source')=='SCHWAB_PREVIEW_ENDPOINT'
            and proof.get('wire') in ('PREVIEW_ORDER_STRATEGY_V1','ORDER_REQUEST_V1'))
        def entry(row):
            if (self.diagnostic_only or self.deployment_hold or not self.protocol or
                not self._market_authorization_current() or not guard.account_ready()):return None
            try:
                result=provider(row)
                self.opportunities[row['symbol']]='SIGNAL_AND_CONTRACT_PREPARED' if result else 'WAITING_FOR_VALID_SIGNAL'
                return result
            except Exception as error:
                safe={'NO_CURRENT_SIGNAL','SIGNAL_ENTRY_WINDOW_EXPIRED','NO_ELIGIBLE_EXPIRATION_OR_RANGE',
                    'LIVE_PREVIEW_NOT_ACCEPTED','LIVE_PREVIEW_COSTS_INCOMPLETE','LIVE_SETTLED_CASH_INSUFFICIENT',
                    'LIVE_COMPANY_ALREADY_HELD','COLLECTOR_NOT_CURRENT','TRADE_NOT_CURRENT','RATE_LIMITED'}
                safe.add('PREVIEW_RESPONSE_NOT_VERIFIED')
                safe.update({'ENTRY_BREAKOUT_TOO_SMALL','ENTRY_BREAKOUT_TOO_EXTENDED','ENTRY_QUALITY_GEOMETRY_INVALID'})
                self.opportunities[row['symbol']]=str(error) if str(error) in safe else 'LIVE_OPPORTUNITY_UNAVAILABLE'
                if self.opportunities[row['symbol']] not in ('NO_CURRENT_SIGNAL','TRADE_NOT_CURRENT','SIGNAL_ENTRY_WINDOW_EXPIRED','ENTRY_BREAKOUT_TOO_SMALL','ENTRY_BREAKOUT_TOO_EXTENDED'):
                    self.entry_failures[row['symbol']]=dict(code=self.opportunities[row['symbol']],
                        checked_at=aware(self.clock()).isoformat())
                raise
        from real_live_commands import CommandExecution
        from real_entry_preparation import RealEntryPreparation
        preparation=RealEntryPreparation(self.queue,self.binding,market,clock=self.clock,
            authorization_current=lambda:not self.deployment_hold and self._market_authorization_current())
        from real_trade_notices import RealTradeNotices
        notices=RealTradeNotices(self.binding,self.ledger,clock=self.clock)
        notices.initialize()
        notices.exit_status_provider=lambda:dict(execution.exit_observations)
        from market_signal_wakeup import SignalWakeup
        from market_store import DEFAULT_MARKET_DATABASE
        from real_entry_signal_hints import BoundedSignalHints
        from real_collector_health import CollectorHealth
        self.collector_health=CollectorHealth(DEFAULT_MARKET_DATABASE,clock=self.clock).start()
        commands=CommandExecution(execution,independent_commands=True)
        self.worker=RealExecutionWorker(self.queue,commands,entry,preparation=preparation,
            separate_observation=True,notices=notices,
            signal_wakeup=SignalWakeup(DEFAULT_MARKET_DATABASE,'real'),
            signal_symbols=BoundedSignalHints(DEFAULT_MARKET_DATABASE))
        self.worker.commands=commands.process_commands
        self.worker.diagnostics=provider.process_diagnostic
        from real_exit_inputs import ExitCalendar,OwnedPositionPrices,OfficialExitSessionReader
        calendar=ExitCalendar(OfficialExitSessionReader(),clock=self.clock)
        prices=OwnedPositionPrices(self.ledger,self.binding,provider.quote_contract,clock=self.clock)
        prices.metrics=execution.entry_metrics
        execution.exit_session_provider=calendar.session
        execution.quote_contract=prices.current
        self.worker.exit_calendar=calendar;self.worker.position_prices=prices
        prices.notify=self.worker._exit_wake.set
        from real_broker_target import BrokerProfitTargets
        target_preview=SchwabPreviewClient(context,wire_format=wire)
        target_preview.prepare_transport()
        self.worker.targets=BrokerProfitTargets(execution,target_preview,clock=self.clock)
        notices.target_status_provider=self.worker.targets.status
        from real_external_closes import ExternalManualCloses
        external_reader=SchwabReadOnlyClient(context.oauth)
        self.worker.external_closes=ExternalManualCloses(execution,self.queue,
            lambda start,end:external_reader.orders(context.account_hash,start,end,aware(self.clock())),clock=self.clock)
        notices.external_status_provider=self.worker.external_closes.status
        # Monitoring starts even when entry funding/protocol checks are blocked.
        self.worker.start();self.last_refresh=0.;self.last_protocol=0.

    def _verify_protocol(self):
        """Diagnostic preview of an observed historical price; never a live draft.

        Does not require/fabricate a current strategy signal or change original
        quote timestamps. May be rejected for funds/session; a normalized broker
        response still proves the input/output wire format, not a buy permission.
        """
        market=self.market.get_catalog_chain('AAPL','CALL',aware(self.clock()))
        now=aware(self.clock())
        from zoneinfo import ZoneInfo
        today=now.astimezone(ZoneInfo('America/New_York')).date()
        candidates=[c for c in market.chain.contracts if c.snapshot.expiration>=today]
        if not candidates:raise ValueError('LIVE_DIAGNOSTIC_CONTRACT_UNAVAILABLE')
        contract=min(candidates,key=lambda c:(c.snapshot.expiration,abs(c.snapshot.strike-market.chain.underlying_price)))
        contract.validate_identity();q=contract.snapshot
        # This is a diagnostic request lifetime, not a quote freshness claim.
        from schwab_option_order_request import OptionLimitRequest
        draft=OptionLimitRequest(q.symbol,'BUY_TO_OPEN',1,Decimal(str(q.ask)),now,now+timedelta(seconds=60),
            'DIAGNOSTIC_PREVIEW_ONLY')
        def observe(payload):
            strategy=payload.get('orderStrategy') or {};legs=strategy.get('orderLegs') or [{}]
            self.diagnostic_shape=dict(top_keys=sorted(payload),strategy_keys=sorted(strategy),
                leg_keys=sorted(legs[0]),account_matches=str(strategy.get('accountNumber',''))==self.context.account_number,
                validation_counts={k:len(v) if isinstance(v,list) else type(v).__name__ for k,v in (payload.get('orderValidationResult') or {}).items()},
                enums={k:strategy.get(k) for k in ('session','duration','orderType','orderStrategyType','strategy','advancedOrderType')},
                cost_categories=sorted(payload.get('commissionAndFee') or {}))
            store=RealDiagnosticStore()
            with store.locked():store.save(dict(purpose='REAL_DIAGNOSTIC_PREVIEW_V1',binding=self.binding,
                checked_at=aware(self.clock()).isoformat(),observed_quote_at=aware(q.quote_timestamp).isoformat(),
                diagnostic_only=True,response=payload))
        def observe_error(status,payload):
            store=RealDiagnosticStore(error=True)
            with store.locked():store.save(dict(purpose='REAL_DIAGNOSTIC_PREVIEW_V1',binding=self.binding,
                checked_at=aware(self.clock()).isoformat(),diagnostic_only=True,http_status=status,response=payload))
        chosen='PREVIEW_ORDER_STRATEGY_V1'
        try:report=SchwabPreviewClient(self.context,response_observer=observe,error_observer=observe_error).preview(draft)
        except Exception as error:
            if getattr(error,'http_status',None)!=400:raise
            # Diagnostic preview endpoint ONLY. Verify the documented order
            # request variant against the broker; never try an order endpoint.
            chosen='ORDER_REQUEST_V1'
            report=SchwabPreviewClient(self.context,response_observer=observe,error_observer=observe_error,
                wire_format=chosen).preview(draft)
        store=RealControlStore()
        with store.locked():
            value=control_document(store)
            if (value.get('account') or {}).get('binding')!=self.binding:raise ValueError('LIVE_ACCOUNT_CHANGED')
            value['protocol']=dict(binding=self.binding,verified_at=aware(self.clock()).isoformat(),
                source=report['source'],wire=chosen,diagnostic_state=report['state'])
            store.save(value)
        self.capital.preview.wire_format=chosen
        if self.worker and self.worker.targets is not None:
            self.worker.targets.preview.wire_format=chosen
        self.protocol=True

    def _refresh_protocol(self):
        try:
            self._verify_protocol();self.protocol_error=None
        except Exception as error:
            self.protocol_error=dict(code=getattr(error,'code','PREVIEW_VERIFICATION_UNAVAILABLE'),
                http_status=getattr(error,'http_status',None))

    def tick(self):
        self._host_stage='CONTROL_READ'
        blockers=[];store=RealControlStore()
        with store.locked():config=control_document(store)
        selected=config.get('account')
        self.deployment_hold=(config.get('deployment_hold',True) is not False or config.get('execution_authorized') is not True or
            bool(self.binding and (selected or {}).get('binding')!=self.binding))
        if not selected or config.get('execution_authorized') is not True:
            self._status(['LIVE_EXPLICIT_ACCOUNT_SELECTION_REQUIRED']);return
        if self.binding and self.binding!=selected['binding']:
            # Registration refuses account changes with exposure. The host also
            # refuses to abandon an existing execution instance in this process.
            self._status(['LIVE_HOST_ACCOUNT_RESTART_REQUIRED']);return
        if self.worker is None:
            self._host_stage='ACCOUNT_CONNECT'
            try:self._connect(config)
            except Exception as error:
                if getattr(error,'code',None) in ('AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED'):
                    self._status(['LIVE_ACCOUNT_REAUTHORIZE']);return
                raise
        from real_preview_warning_policy import accepted_warning_codes
        self._host_stage='WARNING_POLICY'
        self.capital.preview.accepted_warning_codes=accepted_warning_codes(config,self.binding,now=aware(self.clock()))
        if (time.monotonic()-self._last_market_auth>=15 and
            (self._market_auth_thread is None or not self._market_auth_thread.is_alive())):
            self._host_stage='MARKET_AUTH_MAINTENANCE';self._last_market_auth=time.monotonic()
            self._market_auth_thread=Thread(target=self._refresh_market_authorization,
                name='JJTrade-real-option-authorization',daemon=True)
            self._market_auth_thread.start()
        if ((time.monotonic()-self.last_refresh>=15 or
                (self.capital.exit_refresh_requested is True and time.monotonic()-self.last_refresh>=2)) and
            (self._refresh_thread is None or not self._refresh_thread.is_alive())):
            # Balance/order GETs may each wait for a broker timeout. They must
            # not prevent fresh worker/status publication. One refresh at most;
            # admission still requires the guard's actual current evidence.
            self._host_stage='ACCOUNT_MAINTENANCE';self.last_refresh=time.monotonic()
            self.capital.exit_refresh_requested=False
            self._refresh_thread=Thread(target=self.capital.refresh,name='JJTrade-real-account',daemon=True)
            self._refresh_thread.start()
        self._host_stage='ACCOUNT_STATUS'
        if not self.capital.account_ready():blockers.append(self.capital.blocker or 'LIVE_ACCOUNT_NOT_CURRENT')
        if (not self.protocol and time.monotonic()-self.last_protocol>=60 and
                (self._protocol_thread is None or not self._protocol_thread.is_alive())):
            self._host_stage='PROTOCOL_MAINTENANCE';self.last_protocol=time.monotonic()
            self._protocol_thread=Thread(target=self._refresh_protocol,name='JJTrade-real-protocol',daemon=True)
            self._protocol_thread.start()
        if not self.protocol:blockers.append('LIVE_PREVIEW_PROTOCOL_NOT_VERIFIED')
        self._status(blockers)


def main():
    import msvcrt
    private=ROOT/'exports/private_runtime'
    # Same DPAPI identity required by the credentials and journals.
    RealControlStore._owner()
    with (private/'real_host.singleton.lock').open('a+b') as handle:
        handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return 0
        # Scheduled tasks can inherit background CPU/memory priority. Match
        # the collector/radar policy before starting time-sensitive monitors.
        from process_scheduling import normalize_service_priority
        normalize_service_priority()
        host=RealExecutionHost()
        while True:
            host.cycle()
            time.sleep(1)


if __name__=='__main__':
    try:main()
    except Exception:raise SystemExit(2) from None
