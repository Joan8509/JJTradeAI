"""Frozen-file research only: opening range and VWAP pullbacks, never live orders.

All thresholds below are fixed study hypotheses, not approved trading rules.
Signals use completed minutes and the next minute's open as an ideal reference.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from datetime import datetime
from hashlib import sha256
import json,math,random,sys
from pathlib import Path
from statistics import fmean,median

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_reentry import load_symbol,NY
from scripts.study_opening_reversal_deep import barrier_race,barrier_summary,path_stats

HORIZONS=(5,15,30)
RACES=((.10,.20),(.25,.25))
SEED=20261207


def session_candidates(minutes,start,end,prior_opening_volumes):
    """Stop scanning at a missing minute; do not compress or fill the clock."""
    rows=[]
    for at in range(start,min(end,start+300*60),60):
        if at not in minutes:break
        rows.append(minutes[at])
    quality=dict(observed_prefix=len(rows),opening_evaluable=len(rows)>=5,
                 vwap_evaluable=len(rows)>=21,orb_scan_complete=len(rows)>=60,
                 vwap_scan_complete=len(rows)>=min(300,(end-start)//60))
    if len(rows)<5:return [],quality,None
    opening=rows[:5];high=max(r[2] for r in opening);low=min(r[3] for r in opening)
    volume=sum(r[5] for r in opening)
    rvol=None
    if len(prior_opening_volumes)==20 and all(v is not None and v>0 for v in prior_opening_volumes):
        rvol=volume/median(prior_opening_volumes)
    result=[];sign=1 if opening[-1][4]>opening[0][1] else -1 if opening[-1][4]<opening[0][1] else 0
    if sign:
        level=high if sign>0 else low
        breakout=None
        for i in range(5,min(60,len(rows))):
            if sign*(rows[i][4]-level)>0:
                breakout=i
                result.append(dict(strategy='ORB5',sign=sign,confirmed_at=start+(i+1)*60,level=level,rvol=rvol))
                if rvol is not None and rvol>=1.5:
                    result.append(dict(strategy='ORB5_RVOL',sign=sign,confirmed_at=start+(i+1)*60,level=level,rvol=rvol))
                break
        if breakout is not None:
            for i in range(breakout+1,min(breakout+6,60,len(rows))):
                r=rows[i]
                if r[3]<=level<=r[2] and sign*(r[4]-level)>0 and sign*(r[4]-r[1])>0:
                    result.append(dict(strategy='ORB5_RETEST',sign=sign,confirmed_at=start+(i+1)*60,level=level,rvol=rvol))
                    break
                if sign*(r[4]-level)<0:break
    vwap=[];weighted=0.;total=0.
    for row in rows:
        weighted+=(row[2]+row[3]+row[4])/3*row[5];total+=row[5]
        vwap.append(weighted/total if total>0 else math.nan)
    for i in range(20,len(rows)):
        r=rows[i];level=vwap[i-1]
        if r[5]<=0 or not all(math.isfinite(v) for v in (level,vwap[i],vwap[i-6])):continue
        for sign in (1,-1):
            aligned=all(sign*(rows[j][4]-vwap[j])>0 for j in range(i-3,i))
            if (aligned and sign*(level-vwap[i-6])>0 and r[3]<=level<=r[2]
                    and sign*(r[4]-level)>0 and sign*(r[4]-vwap[i])>0 and sign*(r[4]-r[1])>0):
                result.append(dict(strategy='VWAP_PULLBACK',sign=sign,confirmed_at=start+(i+1)*60,level=level,rvol=rvol))
                return result,quality,volume
    return result,quality,volume


def collect(minutes,at,length,end):
    if at+length*60>end:return None,'SESSION_END'
    rows=[minutes.get(at+i*60) for i in range(length)]
    if any(r is None for r in rows):return None,'MISSING_MINUTE'
    return rows,None


def race_return(rows,sign,target,stop,race):
    """Ambiguous minute is charged as a stop, no invented high/low ordering."""
    entry=rows[0][1];state=race['state']
    if state=='NEITHER':return sign*(rows[-1][4]/entry-1)*100
    if race.get('resolved_by_open'):
        return sign*(rows[race['minute_bin']-1][1]/entry-1)*100
    return target if state=='TARGET_FIRST' else -stop


def evaluate(minutes,at,sign,end,horizon):
    rows,reason=collect(minutes,at,horizon,end)
    if rows is None:return dict(available=False,reason=reason)
    p=path_stats(rows,rows[0][1],'LOWER' if sign>0 else 'UPPER')
    p.update(available=True,races={})
    for target,stop in RACES:
        race=barrier_race(rows,rows[0][1],'LOWER' if sign>0 else 'UPPER',target,stop)
        race['conservative_return_pct']=race_return(rows,sign,target,stop,race)
        p['races'][f'{target:g}/{stop:g}']=race
    return p


def first_per_day(events):
    """Earliest signal then alphabetic symbol, never select by future return."""
    chosen={}
    for e in sorted(events,key=lambda e:(e['at'],e['symbol'])):chosen.setdefault(e['day'],e)
    return list(chosen.values())


def grouped_interval(events,iterations=1200):
    groups=defaultdict(list)
    for e in events:
        p=e['future']['30']
        if p['available']:groups[e['day']].append(p['races']['0.1/0.2']['conservative_return_pct'])
    totals=[(sum(v),len(v)) for v in groups.values()]
    if len(totals)<2:return None
    rng=random.Random(SEED);means=[]
    for _ in range(iterations):
        selected=[totals[rng.randrange(len(totals))] for _ in totals]
        means.append(sum(t[0] for t in selected)/sum(t[1] for t in selected))
    means.sort()
    return [means[int(.025*iterations)],means[int(.975*iterations)]]


def summarize(events,horizons=HORIZONS):
    result=dict(signals=len(events),dates=len({e['day'] for e in events}),horizons={})
    for horizon in horizons:
        paths=[e['future'][str(horizon)] for e in events if e['future'][str(horizon)]['available']]
        values=dict(n=len(paths),missing=len(events)-len(paths),
            positive_close_pct=100*fmean(p['favorable_close'] for p in paths) if paths else None,
            median_mfe_pct=median(p['mfe_pct'] for p in paths) if paths else None,
            median_mae_pct=median(p['mae_pct'] for p in paths) if paths else None,races={})
        for target,stop in RACES:
            key=f'{target:g}/{stop:g}';races=[p['races'][key] for p in paths]
            stats=barrier_summary(races)
            returns=[r['conservative_return_pct'] for r in races]
            stats['mean_gross_underlying_pct']=fmean(returns) if returns else None
            stats['mean_after_cost_pct']={str(bp):fmean(returns)-2*bp/100 if returns else None for bp in (2,5)}
            values['races'][key]=stats
        result['horizons'][str(horizon)]=values
    result['mean_gross_underlying_30_date_bootstrap95']=grouped_interval(events)
    return result


def run(source,hourly,out):
    out.mkdir(parents=True,exist_ok=True)
    calendar=json.loads((source/'calendar.json').read_text())
    manifest=json.loads((source/'source_manifest.json').read_text())
    old=json.loads(hourly.read_text())
    # Exact frozen history identity, not an unrelated existing report.
    assert Path(old['source']).resolve()==source.resolve()
    by_symbol=defaultdict(list)
    for e in old['events']:by_symbol[e['symbol']].append(e)
    events=[];coverage={};split=calendar[int(.7*len(calendar))][0]
    for item in manifest:
        minutes,counts=load_symbol(source,item);quality=Counter(counts);prior=[]
        for day,opened,closed in calendar:
            start=int(datetime.fromisoformat(opened).timestamp());end=int(datetime.fromisoformat(closed).timestamp())
            candidates,day_quality,volume=session_candidates(minutes,start,end,prior[-20:])
            quality.update({k:int(v) for k,v in day_quality.items() if isinstance(v,bool)})
            quality['symbol_days']+=1
            for candidate in candidates:
                at=candidate['confirmed_at']
                events.append(dict(**candidate,symbol=item['symbol'],day=day,at=at,
                    at_et=datetime.fromtimestamp(at,NY).isoformat(),partition='EARLY70' if day<split else 'RECENT30',
                    future={str(h):evaluate(minutes,at,candidate['sign'],end,h) for h in HORIZONS},
                    delayed_1m_fixed_endpoint=evaluate(minutes,at+60,candidate['sign'],end,29)))
            # Every calendar day occupies a slot, including missing opening data.
            prior.append(volume)
        for e in by_symbol[item['symbol']]:
            end=next(int(datetime.fromisoformat(r[2]).timestamp()) for r in calendar if r[0]==e['day'])
            events.append(dict(strategy='CAMBIO_HORA',symbol=e['symbol'],day=e['day'],at=e['at'],
                at_et=e['at_et'],sign=e['sign'],partition=e['partition'],
                future={str(h):evaluate(minutes,e['at'],e['sign'],end,h) for h in HORIZONS},
                delayed_1m_fixed_endpoint=evaluate(minutes,e['at']+60,e['sign'],end,29)))
        coverage[item['symbol']]=dict(quality)
        print(json.dumps(dict(symbol=item['symbol'],signals=sum(e['symbol']==item['symbol'] for e in events))),flush=True)
    strategies=sorted({e['strategy'] for e in events})
    groups={};breakdowns={}
    for strategy in strategies:
        selected=[e for e in events if e['strategy']==strategy]
        # Preserve original CambioHora census; new variants have one event per symbol/day.
        groups[strategy]=dict(all=summarize(selected),first_signal_each_day=summarize(first_per_day(selected)),
            by_partition={p:summarize([e for e in selected if e['partition']==p]) for p in ('EARLY70','RECENT30')},
            delay_1m_30_endpoint=summarize([dict(e,future={'30':e['delayed_1m_fixed_endpoint']}) for e in selected],horizons=(30,)))
        breakdowns[strategy]={s:summarize([e for e in selected if e['symbol']==s]) for s in coverage}
    common={}
    for left in strategies:
        a={e['day'] for e in events if e['strategy']==left}
        common[left]={right:dict(shared_days=len(a & {e['day'] for e in events if e['strategy']==right}),
            left_only_days=len(a-{e['day'] for e in events if e['strategy']==right})) for right in strategies}
    result=dict(created_at=datetime.now(NY).isoformat(),calendar_days=len(calendar),split_day=split,
        source=str(source),groups=groups,coverage=coverage,by_symbol=breakdowns,day_overlap=common,
        events=events,live_bbv_complementarity='NOT_MEASURED_EXTENDED_AND_INTRAMINUTE_HISTORY_REQUIRED',
        notes=[
            'Frozen IEX regular-session OHLCV only. VWAP is a typical-price minute approximation, not consolidated trade VWAP or TC2000 Nasdaq Basic.',
            'ORB5 uses first five completed minutes, direction of that candle, first later closing breakout before 10:30. Retest must occur in next five minutes and close directionally outside; invalidate if an intervening close is inside.',
            'RVOL sensitivity >=1.5 times median of exactly 20 prior calendar openings, each five minutes complete; not an exact replication of a published paper.',
            'VWAP first confirmation >=09:51, prior three closes aligned, preceding VWAP slope in direction, wick touches prior known VWAP and directional close returns beyond previous and current VWAP. First valid setup only, scanning until14:30.',
            'Missing formation minute stops that day scan; no interpolation. Missing future minute makes the entire horizon unknown, including when an earlier barrier was touched.',
            'Entry next-minute open is an ideal reference, not an executable ask. Both barriers in same minute are ambiguous; conservative mean charges stop. Gap exits use observed minute open; neither exits at horizon close.',
            'Underlying targets0.10%/stop0.20% and0.25%/0.25% are diagnostic, not option10%/20%. Costs2/5bp per side are hypothetical underlying friction, not option spreads/commissions.',
            'No historical contract Bid/Ask: cannot compute option profitability or probability of +10%. First signal per day ignores contract availability and ties use alphabetic symbols, not best future result.',
            'EARLY70/RECENT30 reuses already examined history, not a virgin holdout. Bootstrap clusters dates but cannot remove selection bias. New rules fixed before this replay, no threshold optimization.',
            'BABA,DIA,GLD,NIO,SLV previously lack sufficient coverage; denominators must be inspected. No empirical no-BBV-day claim from regular-only data.',
            'Research only. No live scanner, account, orders, notifications, queue, real trading or simulation settings changed.'
        ])
    (out/'analysis.json').write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
    files=[Path(__file__),source/'calendar.json',source/'source_manifest.json',hourly]
    (out/'provenance.json').write_text(json.dumps(dict(files={str(p):sha256(p.read_bytes()).hexdigest() for p in files},manifest=manifest),indent=2),encoding='utf-8')
    print(json.dumps(dict(created_at=result['created_at'],groups=groups),ensure_ascii=False),flush=True)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('exports/trade_review/2026-12-02_opening_reversal_deep'))
    parser.add_argument('--hourly',type=Path,default=Path('exports/trade_review/2026-12-04_hourly_continuation/analysis.json'))
    parser.add_argument('--out',type=Path,default=Path('exports/trade_review/2026-12-07_complementary_entries'))
    args=parser.parse_args()
    if sys.platform=='win32':
        import ctypes
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.GetCurrentProcess.restype=w.HANDLE
        kernel.SetPriorityClass.argtypes=[w.HANDLE,w.DWORD]
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000):raise OSError('RESEARCH_LOW_PRIORITY_REQUIRED')
    run(args.source,args.hourly,args.out)
