"""Use the existing detector/selection for REAL, without changing simulation."""
from datetime import datetime,timedelta,timezone
from hashlib import sha256
import json,re
import time
from threading import Lock,local
from collections import deque

from real_trade_preparation import RealPreparationSession
from schwab_connection import aware
from schwab_contracts import decimal
from schwab_option_order_request import prepare_observed_limit

ENTRY_ERROR_CODES=frozenset({
    'NO_CURRENT_SIGNAL','COLLECTOR_NOT_CURRENT','TRADE_NOT_CURRENT','DETECTOR_STATE_INVALID',
    'SIGNAL_GEOMETRY_NOT_VALID','SIGNAL_CLOCK_UNAVAILABLE','SIGNAL_STATE_UNAVAILABLE',
    'SIGNAL_ENTRY_WINDOW_EXPIRED','SIGNAL_ENTRY_CLOCK_INVALID','OUTSIDE_OFFICIAL_SESSION',
    'SIGNAL_DIRECTION_CHANGED','NO_ELIGIBLE_EXPIRATION_OR_RANGE','OPTION_CHAIN_NOT_CURRENT',
    'OPTION_CHAIN_IDENTITY_CHANGED','OPTION_CHAIN_INVALID','MARKET_DATA_UNAVAILABLE','MARKET_DATA_COOLDOWN',
    'AUTHORIZATION_REQUIRED','REAUTHORIZATION_REQUIRED','RATE_LIMITED','TRANSPORT_FAILURE','HTTP_FAILURE',
    'LIVE_PREVIEW_NOT_ACCEPTED','LIVE_PREVIEW_COSTS_INCOMPLETE','LIVE_PREVIEW_FUNDS_INCOMPLETE',
    'LIVE_PREVIEW_IDENTITY_MISMATCH','LIVE_PREVIEW_FUNDS_INSUFFICIENT','PREVIEW_RESPONSE_NOT_VERIFIED',
    'LIVE_SETTLED_CASH_INSUFFICIENT','LIVE_COMPANY_ALREADY_HELD','LIVE_ACCOUNT_NOT_CURRENT',
    'LIVE_ENTRY_COST_NOT_CURRENT','OPTION_QUOTE_NOT_CURRENT','OPTION_IDENTITY_INVALID',
    'ENTRY_SPREAD_EXCEEDS_MAX','ENTRY_OUTSIDE_OPTIMAL_PREMIUM','OPTION_INCREMENT_NOT_VERIFIED',
    'ENTRY_BREAKOUT_TOO_SMALL','ENTRY_BREAKOUT_TOO_EXTENDED','ENTRY_QUALITY_GEOMETRY_INVALID'})


def signal_identity(tick,first):
    from bollinger_phone_worker import canonical_candle
    # Tightening opening membership must not create a second order identity
    # for a v7 signal already attempted in this candle. Keep its original clock.
    version = ('v7_ruptura_temprana_30s'
               if tick['version'] in ('v8_apertura_dentro_bandas_previas', 'v9_primera_estrategia_completa_30s')
               else tick['version'])
    value=[tick['provider'],tick['feed'],version,tick['symbol'],
           canonical_candle(tick['signal']['candle']),tick['signal']['side'],aware(first).isoformat()]
    return 'REAL:'+sha256(json.dumps(value,separators=(',',':')).encode()).hexdigest()


class _NextExpirationAvailable(ValueError):
    """Local selection result only, before any order submission."""
    def __init__(self,code,expiration,signal_key,*,market=None,received=None):
        super().__init__(code);self.expiration=expiration;self.signal_key=signal_key
        self.market=market;self.received=received


class RealOpportunities:
    entry_source_refresh_revision=1
    selected_revalidation_revision=1
    itm_preference_revision=1
    diagnostic_nonblocking_revision=1

    def __init__(self,market,capital,*,clock=lambda:datetime.now(timezone.utc),signal_reader=None,monotonic=time.monotonic,evidence_recorder=None,quick_funding_precheck=False,allow_next_expiration=False,reuse_expiration_response=False,post_opening_min_exposure_pct=None,maximum_exposure_pct=None,defer_contract_diagnostics=False):
        self.market=market;self.capital=capital;self.clock=clock
        self.quick_funding_precheck=quick_funding_precheck is True
        self.allow_next_expiration=allow_next_expiration is True
        self.reuse_expiration_response=reuse_expiration_response is True
        from real_entry_quality import minimum_pct
        self.post_opening_min_exposure_pct=(None if post_opening_min_exposure_pct is None
            else minimum_pct(post_opening_min_exposure_pct))
        self.maximum_exposure_pct=None if maximum_exposure_pct is None else minimum_pct(maximum_exposure_pct)
        if self.maximum_exposure_pct is not None and (self.post_opening_min_exposure_pct is None
                or self.maximum_exposure_pct<self.post_opening_min_exposure_pct):
            raise ValueError('ENTRY_QUALITY_CONFIGURATION_INVALID')
        if signal_reader is None:
            from real_entry_state import RealEntryStateReader
            from market_store import DEFAULT_MARKET_DATABASE
            signal_reader=RealPreparationSession(clock=clock,
                read_state=RealEntryStateReader(DEFAULT_MARKET_DATABASE,clock=clock))
        self.reader=signal_reader
        self.evidence_recorder=evidence_recorder
        self._signals={};self._quotes={}
        self._funding_rejected=set()
        self._monotonic=monotonic;self._timing_lock=Lock();self._timings={}
        self._attempts={};self._quality={}
        self.defer_contract_diagnostics=defer_contract_diagnostics is True
        self._diagnostic_lock=Lock();self._diagnostic_pending=deque();self._diagnostic_serial=0
        self._diagnostic_reports={}
        from position_quote_watch import PositionQuoteWatch
        self.position_watch=PositionQuoteWatch(clock=clock,monotonic=monotonic,recorder=evidence_recorder)
        self._position_watch_failures=0
        self._signal_diagnostic=local()
        self.search_pacing=None
        self.exact_recovery_quotes=False

    def _watch_position(self,*args,**kwargs):
        try:self.position_watch.event(*args,**kwargs)
        except Exception:self._position_watch_failures+=1

    def position_quote_status(self):
        try:return dict(self.position_watch.status(),instrumentation_errors=self._position_watch_failures)
        except Exception:return dict(revision=1,state='UNAVAILABLE',instrumentation_errors=self._position_watch_failures+1)

    def attempt_status(self):
        from copy import deepcopy
        if not self._timing_lock.acquire(blocking=False):return {}
        try:
            attempts=deepcopy(self._attempts)
            for attempt in attempts.values():
                for value in (attempt,attempt.get('first_failure') or {}):
                    report=self._diagnostic_reports.get(value.get('contract_check_id'))
                    if report is not None:value['contract_check']=deepcopy(report)
            return attempts
        finally:self._timing_lock.release()

    def quality_status(self):
        if not self._timing_lock.acquire(blocking=False):return {}
        try:return {symbol:dict(value) for symbol,value in self._quality.items()}
        finally:self._timing_lock.release()

    def _entry_signal(self,symbol):
        state,tick,deadline=self.reader._signal(symbol)
        if self.post_opening_min_exposure_pct is not None:
            from real_entry_quality import measure
            decision=measure(tick,self.post_opening_min_exposure_pct,maximum=self.maximum_exposure_pct)
            # Optional diagnostics never hold a trading check for the heartbeat.
            if self._timing_lock.acquire(blocking=False):
                try:
                    if symbol not in self._quality and len(self._quality)>=30:self._quality.pop(next(iter(self._quality)))
                    self._quality[symbol]=dict(decision,source_at=tick.get('source_timestamp'))
                finally:self._timing_lock.release()
            if not decision['passes']:raise ValueError(decision['rejection_code'])
        return state,tick,deadline

    def timing_status(self):
        if not self._timing_lock.acquire(blocking=False):return {}
        try:return {symbol:dict(value,seconds=dict(value['seconds'])) for symbol,value in self._timings.items()}
        finally:self._timing_lock.release()

    def __call__(self,row):
        started=self._monotonic();mark=started;phase='detector';seconds={};outcome='NOT_PREPARED';details={};error_code=None
        try:wall_started=aware(self.clock()).isoformat()
        except Exception:wall_started=None  # Optional measurement, never an entry gate.
        def advance(next_phase,**fields):
            nonlocal mark,phase
            details.update(fields)
            now=self._monotonic();seconds[phase]=seconds.get(phase,0.)+max(0.,now-mark);mark=now;phase=next_phase
        try:
            result=self._prepare(row,advance)
            if result is not None:outcome='PREPARED_NOT_SENT'
            return result
        except Exception as error:
            raw=getattr(error,'code',None) or str(error)
            error_code=raw if isinstance(raw,str) and raw in ENTRY_ERROR_CODES else 'LIVE_OPPORTUNITY_UNAVAILABLE'
            if (self.search_pacing is not None and not row.get('_entry_retry_contract') and details.get('signal_key')
                    and error_code in ('NO_ELIGIBLE_EXPIRATION_OR_RANGE','LIVE_SETTLED_CASH_INSUFFICIENT')):
                self.search_pacing.unavailable((row['symbol'],details['signal_key'],row['quantity']))
            outcome='UNAVAILABLE';raise
        finally:
            ended=self._monotonic();seconds[phase]=seconds.get(phase,0.)+max(0.,ended-mark)
            seconds['total']=max(0.,ended-started)
            value=dict(started_at=wall_started,checked_at=aware(self.clock()).isoformat(),outcome=outcome,
                seconds={key:round(value,6) for key,value in seconds.items()})
            if error_code:value['error_code']=error_code
            # A heartbeat copying diagnostics must not hold a valid proposal
            # or its original exception. Skip only this optional sample.
            if self._timing_lock.acquire(blocking=False):
                try:
                    if row['symbol'] not in self._timings and len(self._timings)>=30:
                        self._timings.pop(next(iter(self._timings)))
                    self._timings[row['symbol']]=value
                    if details.get('signal_key'):
                        key=details['signal_key']
                        attempt=dict(symbol=row['symbol'],phase=phase,**details,**value)
                        previous=self._attempts.get(key)
                        if previous:
                            attempt['first_attempt']=previous['first_attempt']
                            attempt['first_failure']=previous.get('first_failure')
                        else:
                            if len(self._attempts)>=128:self._attempts.pop(next(iter(self._attempts)))
                            attempt['first_attempt']=dict(value,phase=phase)
                            attempt['first_failure']=None
                        if error_code and attempt['first_failure'] is None:
                            attempt['first_failure']=dict(code=error_code,phase=phase,checked_at=value['checked_at'])
                            if details.get('contract_check_id'):
                                attempt['first_failure']['contract_check_id']=details['contract_check_id']
                                report=self._diagnostic_reports.get(details['contract_check_id'])
                                if report is not None:attempt['first_failure']['contract_check']=report
                            if details.get('contract_check'):
                                from copy import deepcopy
                                attempt['first_failure']['contract_check']=deepcopy(details['contract_check'])
                        self._attempts[key]=attempt
                finally:self._timing_lock.release()

    def _record_empty_selection(self,market,tick,row,side,now,key,advance,*,expiration=None):
        """Optional failure-only evidence from this response, never a new lookup."""
        if self.defer_contract_diagnostics:
            # No formatting, sort, quote publication or waiting for diagnostics
            # before the next expiry/company. These objects are frozen response
            # snapshots; capture only the detector's original scalar values.
            if not self._diagnostic_lock.acquire(blocking=False):return
            identity=None
            try:
                if len(self._diagnostic_pending)<16:
                    self._diagnostic_serial+=1;identity=key+'#'+str(self._diagnostic_serial)
                    self._diagnostic_pending.append((identity,dict(market=market,symbol=row['symbol'],side=side,
                        now=now,key=key,spot=tick['signal']['price'],source_at=tick['source_timestamp'],expiration=expiration)))
            finally:self._diagnostic_lock.release()
            if identity is not None:advance('selection_and_revalidation',contract_check_id=identity)
            return
        report=self._empty_selection_report(market=market,symbol=row['symbol'],side=side,now=now,key=key,
            spot=tick['signal']['price'],source_at=tick['source_timestamp'],expiration=expiration)
        if report is not None:advance('selection_and_revalidation',contract_check=report)

    def process_diagnostic(self):
        """One optional background job; no signal reads, HTTP or trading grants."""
        if not self._diagnostic_lock.acquire(blocking=False):return
        try:
            job=self._diagnostic_pending.popleft() if self._diagnostic_pending else None
        finally:self._diagnostic_lock.release()
        if job is None:return
        identity,fields=job
        report=self._empty_selection_report(**fields)
        if report is None or not self._timing_lock.acquire(blocking=False):return
        try:
            if len(self._diagnostic_reports)>=128:self._diagnostic_reports.pop(next(iter(self._diagnostic_reports)))
            self._diagnostic_reports[identity]=report
            # Pin the original failure's own response even if later reports
            # for this same event evict the bounded handoff cache.
            attempt=self._attempts.get(fields['key'])
            if attempt is not None:
                for value in (attempt,attempt.get('first_failure') or {}):
                    if value.get('contract_check_id')==identity:value['contract_check']=report
        finally:self._timing_lock.release()

    def _empty_selection_report(self,*,market,symbol,side,now,key,spot,source_at,expiration):
        try:
            from collections import Counter
            from entry_contract_diagnostics import contract_diagnostics
            from option_contract_selection import resolve_entry_expiration
            from price_ranges import optimal_option_premium
            expiry=resolve_entry_expiration(market.expirations,now,expiration=expiration,allow_next=self.allow_next_expiration)
            report=contract_diagnostics(market,symbol=symbol,side=side,expiration=expiry,as_of=now,
                underlying_price=spot,underlying_stamp=datetime.fromisoformat(source_at),
                optimal_range=optimal_option_premium(symbol),eligible=())
            report['reason_counts']=dict(Counter(reason for q in report['contracts'] for reason in q['reasons']))
            report['broker_underlying_price']=str(market.chain.underlying_price)
            report['broker_underlying_at']=market.chain.underlying_timestamp.isoformat()
            report['normalization_rejected']=market.chain.rejected_contracts
            report['listed_strikes']=sum(day==expiry for day,strike in market.strike_inventory)
            # Bounded encrypted status; retain the first failure independently.
            report['contracts']=report['contracts'][:12];report.pop('itm_contracts',None)
            if self.evidence_recorder is not None:
                try:
                    contracts=sorted((c for c in market.chain.contracts if c.snapshot.expiration==expiry),
                        key=lambda c:abs(c.snapshot.strike-float(spot)))[:200]
                    self.evidence_recorder.publish(contracts,phase='ENTRY_REJECTED',symbol=symbol,
                        signal_key=key,spot=spot)
                except Exception:pass
            return report
        except Exception:
            pass  # Missing optional evidence never changes selection or its error.

    def _prepare(self,row,advance):
        previews=[]
        if row.get('_entry_retry_contract'):
            from option_market_data import _parse_occ_symbol
            expiry=_parse_occ_symbol(row['_entry_retry_contract'].replace(' ',''))[2]
            return self._prepare_expiry(row,advance,expiration=expiry,
                expected_signal=row.get('_entry_retry_signal'),preview_attempts=previews)
        try:return self._prepare_expiry(row,advance,preview_attempts=previews)
        except _NextExpirationAvailable as missing:
            # One next listed date, one original signal, and the same total
            # preview budget. No retry of warnings, transport failures or POST.
            if not self.allow_next_expiration or len(previews)>=2:raise ValueError(str(missing)) from None
            recent=(missing.market is not None and missing.received is not None and
                0<=self._monotonic()-missing.received<1)
            return self._prepare_expiry(row,advance,expiration=missing.expiration,
                expected_signal=missing.signal_key,preview_attempts=previews,
                prefetched=missing.market if recent else None,prefetched_received=missing.received)

    def _prepare_expiry(self,row,advance,*,expiration=None,expected_signal=None,preview_attempts,prefetched=None,prefetched_received=None):
        from manual_trade_service import manual_candidates
        from option_contract_selection import entry_candidates,entry_expiration_choices
        state,tick,deadline=self._entry_signal(row['symbol'])
        side='CALL' if tick['signal']['side']=='SUPERIOR' else 'PUT'
        original=signal_identity(tick,datetime.fromisoformat(state['detector_first_at']))
        if expected_signal is not None and original!=expected_signal:return None
        after=row.get('_signal_after')
        if ((after is not None and aware(datetime.fromisoformat(state['detector_first_at']))<=
                aware(datetime.fromisoformat(after)))) or original in row.get('used_signals',()):
            return None
        advance('funding',signal_key=original,first_signal_at=state['detector_first_at'],
            observed_source_at=tick.get('source_timestamp'),observed_received_at=tick.get('received_at'),
            observed_checked_at=tick.get('checked_at'))
        if (self.search_pacing is not None and expiration is None and not row.get('_entry_retry_contract')
                and not self.search_pacing.due((row['symbol'],original,row['quantity']))):return None
        from price_ranges import optimal_option_premium
        # Impossible even before fees: avoid a slow chain request that can hold
        # up the other companies in this entry turn. Final admission is unchanged.
        minimum,_=optimal_option_premium(row['symbol'])
        ceiling=(self.capital.funding_ceiling() if self.quick_funding_precheck
            else self.capital.funding_capacity())
        if minimum*100*row['quantity']>ceiling:
            raise ValueError('LIVE_SETTLED_CASH_INSUFFICIENT')
        advance('contract_search')
        selection=(dict(expiration=expiration,allow_next_expiration=True) if self.allow_next_expiration else {})
        reused=(prefetched is not None and prefetched_received is not None and 0<=self._monotonic()-prefetched_received<1)
        if self.exact_recovery_quotes and row.get('_entry_retry_contract'):
            # One already-authorized recovery pins an exact contract. The
            # selected quote retains the complete calendar/strike inventory;
            # normal eligibility, preview and fresh signal checks still run.
            market=self.market.get_entry_chain(row['symbol'],side,row['_entry_retry_contract'],aware(self.clock()),force=False)
        else:
            market=(prefetched if reused else self.market.get_catalog_chain(row['symbol'],side,aware(self.clock()),
                **(selection if expiration is not None else {})))
        market_received=self._monotonic() if self.reuse_expiration_response else None
        advance('selection_and_revalidation',contract_response_reused=reused)
        state,tick,deadline=self._entry_signal(row['symbol']);now=aware(self.clock())
        first=aware(datetime.fromisoformat(state['detector_first_at']))
        key=signal_identity(tick,first)
        if key!=original:return None
        def unavailable(code):
            if self.allow_next_expiration and expiration is None and len(preview_attempts)<2:
                choices=entry_expiration_choices(market.expirations,aware(self.clock()),allow_next=True)
                if len(choices)==2:
                    advance('selection_and_revalidation',expiration_fallback=dict(code=code,
                        primary=choices[0].isoformat(),following=choices[1].isoformat()))
                    reusable=(self.reuse_expiration_response and choices[1] in market.quoted_expirations)
                    raise _NextExpirationAvailable(code,choices[1],key,
                        market=market if reusable else None,received=market_received if reusable else None)
            raise ValueError(code)
        _,_,candidates=manual_candidates(state,market,row['symbol'],side,now,**selection)
        quotes=entry_candidates([c.snapshot for c in candidates],symbol=row['symbol'],side=side,
            underlying_price=market.chain.underlying_price,underlying_stamp=market.chain.underlying_timestamp,
            as_of=now,listed_expirations=market.expirations,strike_inventory=market.strike_inventory,**selection)
        if row.get('_entry_retry_contract'):
            # Filter AFTER normal first-five/expiry/range selection; an isolated
            # strike must never become the artificial first OTM candidate.
            quotes=[q for q in quotes if q.symbol==row['_entry_retry_contract']]
        if not quotes:
            self._record_empty_selection(market,tick,row,side,now,key,advance,expiration=expiration)
            unavailable('NO_ELIGIBLE_EXPIRATION_OR_RANGE')
        if self.evidence_recorder is not None:
            try:
                quoted={q.symbol for q in quotes}
                self.evidence_recorder.publish(tuple(c for c in candidates if c.snapshot.symbol in quoted),
                    phase='ENTRY_CANDIDATE',symbol=row['symbol'],signal_key=key,spot=market.chain.underlying_price)
            except Exception:pass
        capacity=self.capital.funding_capacity()
        def funding_key(q):return (key,q.symbol,str(q.ask),row['quantity'],str(capacity))
        quotes=[q for q in quotes if decimal(q.ask)*100*row['quantity']<=capacity and funding_key(q) not in self._funding_rejected]
        if not quotes:unavailable('LIVE_SETTLED_CASH_INSUFFICIENT')
        spot=decimal(market.chain.underlying_price)
        def is_itm(q):
            return decimal(q.strike)<spot if side=='CALL' else decimal(q.strike)>spot
        # Stable priority over already eligible, affordable candidates only.
        # An absent/unaffordable ITM never delays an available allowed OTM.
        quotes.sort(key=lambda q:not is_itm(q))
        # One immediate cheaper fallback only after an explicit funds failure.
        # No order has been sent here. Unknown/review/transport failures never
        # trigger another preview, and the original signal deadline is retained.
        for attempt_index in range(2-len(preview_attempts)):
            q=quotes[0];contract=next(c for c in candidates if c.snapshot.symbol==q.symbol)
            now=aware(self.clock())
            end=aware(datetime.fromisoformat(state['session'][1]))
            draft=prepare_observed_limit(contract,instruction='BUY_TO_OPEN',quantity=row['quantity'],now=now,
                valid_until=min(deadline,end))
            advance('broker_preview',selected_contract=q.symbol,selected_ask=str(q.ask),
                selected_expiration=q.expiration.isoformat(),
                selected_moneyness='ITM' if is_itm(q) else 'OTM',
                funding_preview_attempts=preview_attempts)
            try:
                self.capital.authorize(draft,row['symbol'])  # preview only, never a buy
            except ValueError as error:
                if str(error)!='LIVE_SETTLED_CASH_INSUFFICIENT':raise
                if len(self._funding_rejected)>=1024:self._funding_rejected.clear()
                self._funding_rejected.add(funding_key(q))
                preview_attempts.append(dict(contract=q.symbol,ask=str(q.ask),result='INSUFFICIENT_FUNDS'))
                if len(preview_attempts)>=2:raise
                # Re-read before any fallback HTTP. Retraction, changed side or
                # expiry stop here; neither cached geometry nor a new clock wins.
                state,latest,deadline=self._entry_signal(row['symbol'])
                if signal_identity(latest,datetime.fromisoformat(state['detector_first_at']))!=key:return None
                now=aware(self.clock())
                _,_,eligible=manual_candidates(state,market,row['symbol'],side,now,**selection)
                valid={c.snapshot.symbol for c in eligible}
                capacity=self.capital.funding_capacity()
                cheaper=[candidate for candidate in quotes[1:] if candidate.symbol in valid
                    and decimal(candidate.ask)<decimal(q.ask)
                    and decimal(candidate.ask)*100*row['quantity']<=capacity
                    and funding_key(candidate) not in self._funding_rejected]
                if not cheaper:unavailable('LIVE_SETTLED_CASH_INSUFFICIENT')
                # The lowest allowed Ask gives the best remaining headroom for
                # fees. The exact broker preview still decides affordability.
                quotes=sorted(cheaper,key=lambda candidate:decimal(candidate.ask))
                continue
            preview_attempts.append(dict(contract=q.symbol,ask=str(q.ask),result='AUTHORIZED_PREVIEW'))
            break
        advance('final_revalidation')
        state,latest,_=self._entry_signal(row['symbol'])
        if signal_identity(latest,datetime.fromisoformat(state['detector_first_at']))!=key:return None
        # Revalidate the same contract against detector and broker spots after HTTP.
        _,_,eligible=manual_candidates(state,market,row['symbol'],side,aware(self.clock()),contract_symbol=q.symbol,**selection)
        if not any(c.snapshot.symbol==q.symbol for c in eligible):return None
        if not self.capital.entry_ready():return None
        self._signals[key]=row['symbol'];self._quotes[q.symbol]=contract
        return dict(signal_key=key,draft=draft,first_signal_at=first,
            source_at=aware(datetime.fromisoformat(latest['source_timestamp'])),session_close=end,target=row['target'])

    def current_entry_source(self,key):
        """Fresh qualified source for the SAME identity and original clock.

        Reuses the authoritative signal read already needed before dispatch;
        no market HTTP, preview, new signal identity or renewed deadline.
        """
        symbol=self._signals.get(key)
        if symbol is None:return None
        state,tick,_=self._entry_signal(symbol)
        first=aware(datetime.fromisoformat(state['detector_first_at']))
        if signal_identity(tick,first)!=key:return None
        return dict(first_signal_at=first,source_at=aware(datetime.fromisoformat(tick['source_timestamp'])),
            session_close=aware(datetime.fromisoformat(state['session'][1])))

    def signal_current(self,key):
        self._signal_diagnostic.value=(key,'LIVE_ENTRY_SIGNAL_NOT_CURRENT')
        try:
            return self.current_entry_source(key) is not None
        except Exception as error:
            code=getattr(error,'code',None) or str(error)
            if code in ENTRY_ERROR_CODES:self._signal_diagnostic.value=(key,code)
            return False

    def signal_failure_code(self,key):
        saved,code=getattr(self._signal_diagnostic,'value',(None,None))
        return code if saved==key else 'LIVE_ENTRY_SIGNAL_NOT_CURRENT'

    def quote_contract(self,symbol):
        started=self._monotonic();started_at=aware(self.clock()).isoformat()
        self._watch_position(symbol,'START',started_at=started_at,started=started)
        try:
            contract,cached=self._position_contract(symbol)
            self._watch_position(symbol,'CACHED' if cached else 'RESPONSE',started_at=started_at,started=started,quote=contract.snapshot)
            return contract
        except Exception as error:
            self._watch_position(symbol,'ERROR',started_at=started_at,started=started,error=error)
            raise

    def _position_contract(self,symbol):
        now=aware(self.clock());cached=self._quotes.get(symbol)
        if cached and timedelta(0)<=now-aware(cached.snapshot.quote_timestamp)<timedelta(seconds=1):return cached,True
        match=re.fullmatch(r'([A-Z0-9.]{1,8}) *\d{6}([CP])\d{8}',symbol)
        if not match:raise ValueError('LIVE_OPTION_IDENTITY_INVALID')
        market=self.market.get_position_chain(match[1],'CALL' if match[2]=='C' else 'PUT',symbol,now,force=True)
        contract=next((c for c in market.chain.contracts if c.snapshot.symbol==symbol),None)
        if contract is None:raise ValueError('LIVE_POSITION_CONTRACT_NOT_RETURNED')
        contract.validate_identity();self._quotes[symbol]=contract
        if self.evidence_recorder is not None:
            try:self.evidence_recorder.publish((contract,),phase='POSITION_QUOTE',symbol=match[1],spot=market.chain.underlying_price)
            except Exception:pass
        return contract,False

    def entry_contract(self,symbol):
        # Same exact BBO already previewed, within the original quote lifetime.
        # No second REST quote/preview loop while a valid signal is waiting.
        contract=self._quotes[symbol]
        if not timedelta(0)<=aware(self.clock())-aware(contract.snapshot.quote_timestamp)<timedelta(seconds=30):
            raise ValueError('LIVE_ENTRY_QUOTE_NOT_CURRENT')
        return contract
