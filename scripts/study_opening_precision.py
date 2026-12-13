"""Offline opening-range sensitivity. Never imports trading or live configuration.

Only completed formation/breakout minutes determine eligibility. Futures begin
at the confirming minute boundary, an ideal reference and never an option fill.
"""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import median, fmean
import argparse, html, json, random, sys, math

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_reentry import load_symbol, NY
from scripts.study_complementary_entries import evaluate

SYMBOLS=('AAPL','BABA','GLD','IWM','MSFT','NFLX','NIO','QQQ','SLV','SPY')
CORE=('AAPL','IWM','MSFT','NFLX','QQQ','SPY')
BASE='M5_V1.5_E0.25_T60'
PROTOCOL=dict(revision=1,formation_minutes=[1,3,5],rvol_minimum=[1,1.25,1.5],
    extension_maximum=[.1,.25,.5],confirmation_window_minutes=[30,60],
    window_boundary='INCLUSIVE_END_OF_SECOND_15M_CANDLE_OR_FIRST_HOUR',
    prior_sessions=20,volume_reference='SAME_FORMATION_LENGTH_MEDIAN_EXACT20',
    direction='INITIAL_FORMATION_CLOSE_VS_OPEN',breakout='FIRST_COMPLETED_MINUTE_CLOSE',
    extra_filters=['M5_V1.5_E0.25_T30_VWAP','M5_V1.5_E0.25_T30_BODY60'],
    race='UNDERLYING_PLUS025_BEFORE_MINUS025',horizons=[5,15,30],
    delays_same_endpoint_minutes=[1,2],hypothetical_roundtrip_cost_bps=[0,4,10],
    daily_selection='FIRST_OBSERVED_ELIGIBLE_THEN_ALPHABETIC_NOT_BROKER_EXECUTION',
    training_selection=dict(minimum_complete=20,minimum_dates=10,objective='MEAN_CONSERVATIVE_UNDERLYING_RETURN_MINUS4BP',
        tie='BASE_FIRST_THEN_LEXICAL',partition='ORIGINAL_SPLIT_2026_10_26_ALREADY_EXAMINED'),
    orders_enabled=False,prospective_validation=False)


def first_breakout(minutes,start,formation,prior_volumes):
    rows=[]
    for at in range(start,start+3600,60):
        if at not in minutes:break
        rows.append(minutes[at])
    quality=dict(prefix_minutes=len(rows),formation_complete=len(rows)>=formation,
        history_complete=len(prior_volumes)==20 and all(v is not None and v>0 for v in prior_volumes))
    if len(rows)<formation:return None,dict(quality,state='FORMATION_MISSING')
    initial=rows[:formation];high=max(r[2] for r in initial);low=min(r[3] for r in initial);width=high-low
    sign=1 if initial[-1][4]>initial[0][1] else -1 if initial[-1][4]<initial[0][1] else 0
    if width<=0 or sign==0:return None,dict(quality,state='NO_DIRECTION')
    rvol=sum(r[5] for r in initial)/median(prior_volumes) if quality['history_complete'] else None
    level=high if sign>0 else low
    for i,r in enumerate(rows[formation:],formation):
        extension=sign*(r[4]-level)/width
        if extension<=0:continue
        path=rows[:i+1];volume=sum(x[5] for x in path)
        vwap=sum((x[2]+x[3]+x[4])/3*x[5] for x in path)/volume if volume>0 else None
        return dict(at=start+(i+1)*60,minutes=i+1,sign=sign,rvol=rvol,extension=extension,
            level=level,reference_close=r[4],opening_body=abs(initial[-1][4]-initial[0][1])/width,
            vwap_aligned=vwap is not None and sign*(r[4]-vwap)>0),dict(quality,state='FIRST_BREAKOUT')
    return None,dict(quality,state='NO_BREAKOUT_OBSERVED')


def qualifies(event,volume,extension,window,extra=None):
    return bool(event and event['rvol'] is not None and event['rvol']>=volume and
        event['extension']<=extension and event['minutes']<=window and
        (extra!='VWAP' or event['vwap_aligned']) and
        (extra!='BODY60' or event['opening_body']>=.6))


def first_daily(events):
    selected={}
    for e in sorted(events,key=lambda e:(e['at'],e['symbol'])):selected.setdefault(e['day'],e)
    return list(selected.values())


def summarize(events,field='future30'):
    complete=[e for e in events if e[field]['available']]
    races=[e[field]['races']['0.25/0.25'] for e in complete]
    counts=Counter(r['state'] for r in races);returns=[r['conservative_return_pct'] for r in races]
    return dict(signals=len(events),complete=len(complete),unknown=len(events)-len(complete),
        dates=len({e['day'] for e in complete}),outcomes=dict(counts),
        target_first_pct=100*counts['TARGET_FIRST']/len(complete) if complete else None,
        mean_gross_underlying_pct=fmean(returns) if returns else None,
        net4bp_underlying_pct=fmean(returns)-.04 if returns else None,
        net10bp_underlying_pct=fmean(returns)-.1 if returns else None,
        median_signal_minutes=median(e['features']['minutes'] for e in events) if events else None,
        median_mfe_pct=median(e[field]['mfe_pct'] for e in complete) if complete else None,
        median_mae_pct=median(e[field]['mae_pct'] for e in complete) if complete else None)


def interval(events):
    values=[e['future30']['races']['0.25/0.25']['conservative_return_pct']-.04 for e in events if e['future30']['available']]
    if len(values)<2:return None
    rng=random.Random(20261211);samples=sorted(fmean(rng.choices(values,k=len(values))) for _ in range(1000))
    return [samples[25],samples[975]]


def variants():
    result=[]
    for m in PROTOCOL['formation_minutes']:
        for v in PROTOCOL['rvol_minimum']:
            for e in PROTOCOL['extension_maximum']:
                for t in PROTOCOL['confirmation_window_minutes']:
                    result.append((f'M{m}_V{v}_E{e}_T{t}',m,v,e,t,None))
    result += [('M5_V1.5_E0.25_T30_'+x,5,1.5,.25,30,x) for x in ('VWAP','BODY60')]
    return result


def append_frozen_minutes(minutes,rows,old_last_day,frozen_at):
    """Append new dates only; never revise the already-audited old history."""
    result=dict(minutes);frozen=datetime.fromisoformat(frozen_at.replace('Z','+00:00'))
    for row in rows:
        at=datetime.fromisoformat(row['timestamp'].replace('Z','+00:00'))
        if at.utcoffset() is None:raise ValueError('APPEND_TIME_INVALID')
        if at.astimezone(NY).date().isoformat()<=old_last_day:continue
        t=int(at.timestamp());values=[float(row[k]) for k in ('open','high','low','close','volume')]
        if t+60>frozen.timestamp():continue
        if t%60 or at.second or at.microsecond:raise ValueError('APPEND_TIME_INVALID')
        o,h,l,c,v=values
        if not all(math.isfinite(x) for x in values) or min(o,h,l,c)<=0 or v<0 or not l<=min(o,c)<=max(o,c)<=h:
            raise ValueError('APPEND_BAR_INVALID')
        item=[at.isoformat(),*values]
        if t in result and result[t][1:]!=item[1:]:raise ValueError('APPEND_CONFLICT')
        result[t]=item
    return result


def study(source,previous,supplement=None):
    root=Path(__file__).resolve().parents[1]
    provenance=json.loads((previous/'provenance.json').read_text())
    for path,digest in provenance['files'].items():assert sha256((root/path).read_bytes()).hexdigest()==digest
    calendar=json.loads((source/'calendar.json').read_text());manifest=json.loads((source/'source_manifest.json').read_text())
    old_last=calendar[-1][0]
    if supplement:
        last_day=datetime.fromisoformat(supplement['frozen_at']).astimezone(NY).date().isoformat()
        calendar+=sorted((r['session_date'],r['opens_at'],r['closes_at']) for r in supplement['sessions'] if old_last<r['session_date']<=last_day)
        assert len({r[0] for r in calendar})==len(calendar),'DUPLICATE_CALENDAR_DATE'
    split='2026-10-26';events=[];coverage={};eligibility={}
    for item in manifest:
        symbol=item['symbol']
        if symbol not in SYMBOLS:continue
        minutes,source_quality=load_symbol(source,item)
        if supplement:minutes=append_frozen_minutes(minutes,supplement['bars'].get(symbol,[]),old_last,supplement['frozen_at'])
        priors={m:[] for m in (1,3,5)};stats=Counter();eligibility[symbol]={}
        for day,a,b in calendar:
            start=int(datetime.fromisoformat(a).timestamp());end=int(datetime.fromisoformat(b).timestamp())
            for m in (1,3,5):
                f,q=first_breakout(minutes,start,m,priors[m][-20:])
                if m==5:
                    stats.update([q['state']]);stats['complete_history']+=q['history_complete']
                    eligibility[symbol][day]=q['history_complete'] and q['prefix_minutes']==60
                if f is not None:
                    event=dict(symbol=symbol,day=day,at=f['at'],at_et=datetime.fromtimestamp(f['at'],NY).isoformat(),
                        formation=m,features=f,partition='NEWER_DATES' if day>old_last else 'EARLY70' if day<split else 'RECENT30')
                    event.update({f'future{h}':evaluate(minutes,f['at'],f['sign'],end,h) for h in (5,15,30)})
                    event.update({f'delay{h}':evaluate(minutes,f['at']+h*60,f['sign'],end,30-h) for h in (1,2)})
                    events.append(event)
                initial=[minutes.get(start+i*60) for i in range(m)]
                priors[m].append(sum(r[5] for r in initial) if all(initial) else None)
        coverage[symbol]=dict(source_quality,**stats)
    common_days=[day for day,_,_ in calendar if all(eligibility[s].get(day) for s in CORE)]
    policies={}
    for name,m,v,e,t,extra in variants():
        pool=[r for r in events if r['formation']==m and qualifies(r['features'],v,e,t,extra)]
        chosen=first_daily(pool)
        matched=[r for r in chosen if all(r[k]['available'] for k in ('future30','delay1','delay2'))]
        common=first_daily([r for r in pool if r['symbol'] in CORE and r['day'] in common_days])
        policies[name]=dict(spec=dict(formation=m,rvol=v,extension=e,window=t,extra=extra),
            all_signals=summarize(pool),first_daily=summarize(chosen),
            earlier=summarize([r for r in chosen if r['partition']=='EARLY70']),
            recent=summarize([r for r in chosen if r['partition']=='RECENT30']),
            newer=summarize([r for r in chosen if r['partition']=='NEWER_DATES']),
            horizon5=summarize(chosen,'future5'),horizon15=summarize(chosen,'future15'),
            delay1=summarize(chosen,'delay1'),delay2=summarize(chosen,'delay2'),
            delay_matched=dict(reference=summarize(matched),delay1=summarize(matched,'delay1'),delay2=summarize(matched,'delay2')),
            common_core=dict(all=summarize(common),earlier=summarize([r for r in common if r['partition']=='EARLY70']),
                recent=summarize([r for r in common if r['partition']=='RECENT30']),
                newer=summarize([r for r in common if r['partition']=='NEWER_DATES'])),
            by_symbol={s:summarize([r for r in pool if r['symbol']==s]) for s in SYMBOLS},
            first_daily_events=[dict(symbol=r['symbol'],day=r['day'],at=r['at'],formation=m) for r in chosen])
    choices=[name for name,row in policies.items() if row['earlier']['complete']>=20 and row['earlier']['dates']>=10]
    choice=sorted(choices,key=lambda n:(-policies[n]['earlier']['net4bp_underlying_pct'],n!=BASE,n))[0] if choices else None
    for name in {BASE,choice,'M5_V1.5_E0.25_T30','M3_V1.5_E0.25_T30','M1_V1.5_E0.25_T30','M5_V1.25_E0.25_T30'}-{None}:
        ids={(r['symbol'],r['day'],r['at'],r['formation']) for r in policies[name]['first_daily_events']}
        chosen=[r for r in events if (r['symbol'],r['day'],r['at'],r['formation']) in ids]
        policies[name]['net4bp_date_interval95']=interval(chosen)
    base_ids={(r['symbol'],r['day'],r['at'],r['formation']) for r in policies[BASE]['first_daily_events']}
    base_events=[r for r in events if (r['symbol'],r['day'],r['at'],r['formation']) in base_ids]
    time_segments={name:summarize([r for r in base_events if low<r['features']['minutes']<=high])
        for name,low,high in (('UP_TO_0945',0,15),('AFTER_0945_UP_TO_1000',15,30),('AFTER_1000_UP_TO_1030',30,60))}
    # Existing frozen-study result must reconcile before drawing comparisons.
    old=json.loads((root/'exports/trade_review/2026-12-10_opening_application/analysis.json').read_text())
    old_base=old['universes']['SELECTED']['policies']['NEAR_LEVEL25/ALPHABETIC']
    old_pool=[r for r in events if r['day']<=old_last and r['formation']==5 and qualifies(r['features'],1.5,.25,60)]
    assert len(old_pool)==old_base['all_signals']['signals']==62
    assert summarize(first_daily(old_pool))['outcomes']==old_base['first_daily']['outcomes']
    assert summarize(first_daily(old_pool))['complete']==38
    return dict(protocol=PROTOCOL,calendar_days=len(calendar),first_day=calendar[0][0],last_day=calendar[-1][0],
        split_day=split,original_last_day=old_last,newer_dates=[r[0] for r in calendar if r[0]>old_last],
        source=str(source),symbols=SYMBOLS,coverage=coverage,common_core_days=common_days,
        policies=policies,chosen_on_earlier_only=choice,events=events,baseline_reconciled=True,
        baseline_first_daily_time_segments=time_segments,
        limits=['Already examined history; recent partition is not independent validation.',
            '56 exploratory variants: multiplicity and small recent samples; no optimal rule established.',
            'First OBSERVED daily signal: missing symbols/minutes can hide an earlier opportunity.',
            'Core-six complete-coverage sensitivity is not the ten-company live queue.',
            'Opening range 1/3/5 minutes; 15m first-two window ends at10:00 inclusive.',
            'Confirmation by minute close and next-minute open are ideal references, not measured execution.',
            'Canonical frozen bars do not prove they were available at confirmation in live time.',
            'Delay comparisons use matched complete paths; raw delay rows can have different missingness.',
            'Outcomes underlying +0.25/-0.25, not option +10/-20 or STEP; ambiguous charged stop for return.',
            'Roundtrip4/10bp costs are assumptions on underlying, not actual option spreads/fees.',
            'No actual funding, option admission, BBV incremental-day overlap or execution measured.',
            'No new live filter, observer revision, notifications or orders.'])


def report(a):
    def fmt(x):return '-' if x is None else f'{x:.1f}%'
    names=[BASE,'M5_V1.5_E0.25_T30','M3_V1.5_E0.25_T30','M1_V1.5_E0.25_T30','M5_V1.25_E0.25_T30',a['chosen_on_earlier_only']]
    names=list(dict.fromkeys(n for n in names if n))
    out=['<!doctype html><html lang="es"><meta charset="utf-8"><title>Estudio profundo de apertura</title>',
        '<style>body{font:16px system-ui;max-width:1200px;margin:35px auto;padding:15px;color:#192b40}table{border-collapse:collapse;width:100%}td,th{padding:9px;border:1px solid #ccd5df;text-align:right}td:first-child,th:first-child{text-align:left}p{line-height:1.6}</style>',
        '<h1>Ruptura de apertura: rapidez, volumen y cercania</h1>',
        f'<p>{a["calendar_days"]} sesiones, {a["first_day"]} a {a["last_day"]}. Diez companias. Solo estudio; no modifica compras ni avisos.</p>',
        '<p>Se estudian rangos iniciales de1/3/5min, volumen1/1.25/1.5veces la mediana de20aperturas de igual duracion, extension10/25/50%del rango y ventanas hasta10:00/10:30ET. Se conserva la PRIMERA ruptura por cierre, nunca una posterior mejor elegida. Mas dos filtros secundarios: VWAP y cuerpo inicial.</p>',
        '<p>Resultado: +0.25% del subyacente antes de -0.25%, en30min desde la apertura del minuto siguiente. No es +10% de opcion. Primera senal observable diaria, sin elegir por su resultado.</p>',
        '<h2>Comparaciones principales</h2><table><tr><th>Variante M/min V/vol E/extension T/ventana</th><th>Completos</th><th>Objetivo primero</th><th>Parte anterior</th><th>Reciente hasta2dic</th><th>3-11dic</th><th>Media hipotetica tras4bp</th></tr>']
    for n in names:
        r=a['policies'][n];s=r['first_daily']
        out.append(f'<tr><td>{html.escape(n)}</td><td>{s["complete"]}</td><td>{fmt(s["target_first_pct"])}</td><td>{fmt(r["earlier"]["target_first_pct"])} (n={r["earlier"]["complete"]})</td><td>{fmt(r["recent"]["target_first_pct"])} (n={r["recent"]["complete"]})</td><td>{fmt(r["newer"]["target_first_pct"])} (n={r["newer"]["complete"]})</td><td>{fmt(s["net4bp_underlying_pct"])}</td></tr>')
    out+=['</table>',f'<p>Seleccion exploratoria usando SOLO parte anterior: {html.escape(str(a["chosen_on_earlier_only"]))}. No aprobacion automatica. Sensibilidad con cobertura comun de seis simbolos: {len(a["common_core_days"])} fechas.</p>',
        '<h2>Rapidez y retraso: mismo final y mismos casos completos</h2><table><tr><th>Variante</th><th>Casos comunes</th><th>Minuto mediano desde9:30</th><th>Referencia inicial</th><th>Un minuto despues</th><th>Dos minutos despues</th></tr>']
    for n in names:
        r=a['policies'][n]
        d=r['delay_matched']
        out.append(f'<tr><td>{html.escape(n)}</td><td>{d["reference"]["complete"]}</td><td>{r["first_daily"]["median_signal_minutes"]}</td><td>{fmt(d["reference"]["target_first_pct"])}</td><td>{fmt(d["delay1"]["target_first_pct"])}</td><td>{fmt(d["delay2"]["target_first_pct"])}</td></tr>')
    out+=['</table><p>Retrasos hipoteticos de minutos, no medicion de segundos ni fills.</p>',
        '<h2>Horario de la primera senal diaria BASE: descriptivo</h2><pre>',
        html.escape(json.dumps(a['baseline_first_daily_time_segments'],indent=2)),
        '</pre><h2>Limites</h2><ul>']
    out+=['<li>'+html.escape(s)+'</li>' for s in a['limits']]
    out+=['</ul><h2>Rejilla completa (56 variantes)</h2><pre>',html.escape(json.dumps({k:{f:v[f] for f in ('first_daily','earlier','recent','newer','common_core')} for k,v in a['policies'].items()},indent=2)),'</pre></html>']
    return '\n'.join(out)


def main():
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True)
    p.add_argument('--supplement',type=Path);args=p.parse_args()
    if sys.platform=='win32':
        import ctypes
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.GetCurrentProcess.restype=w.HANDLE
        kernel.SetPriorityClass.argtypes=[w.HANDLE,w.DWORD]
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000):raise OSError('RESEARCH_LOW_PRIORITY_REQUIRED')
    root=Path(__file__).resolve().parents[1];args.out.mkdir(parents=True,exist_ok=True)
    supplemental_bytes=args.supplement.read_bytes() if args.supplement else None
    protocol_data=dict(PROTOCOL,supplement_sha256=sha256(supplemental_bytes).hexdigest() if supplemental_bytes else None)
    protocol=json.dumps(protocol_data,sort_keys=True,indent=2)
    registered=args.out/'protocol.json'
    if registered.exists():assert registered.read_text()==protocol
    else:registered.write_text(protocol,encoding='utf-8')
    a=study(root/'exports/trade_review/2026-12-02_opening_reversal_deep',root/'exports/trade_review/2026-12-07_complementary_entries',
        json.loads(supplemental_bytes) if supplemental_bytes else None)
    a['protocol']=protocol_data
    a['supplement_path']=str(args.supplement) if args.supplement else None
    a['protocol_sha256']=sha256(registered.read_bytes()).hexdigest()
    a['script_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    (args.out/'analysis.json').write_text(json.dumps(a,indent=2,allow_nan=False),encoding='utf-8')
    (args.out/'REPORT.html').write_text(report(a),encoding='utf-8')
    names=[BASE,'M5_V1.5_E0.25_T30','M3_V1.5_E0.25_T30','M1_V1.5_E0.25_T30','M5_V1.25_E0.25_T30',a['chosen_on_earlier_only']]
    print(json.dumps(dict(baseline_reconciled=a['baseline_reconciled'],common_core_days=len(a['common_core_days']),
        chosen=a['chosen_on_earlier_only'],rows={n:{k:a['policies'][n][k] for k in ('first_daily','earlier','recent','newer','delay1','delay2','common_core')} for n in names if n}),indent=2))


if __name__=='__main__':main()
