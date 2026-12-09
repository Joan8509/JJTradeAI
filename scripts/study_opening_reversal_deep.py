"""Causal, frozen-minute study of triple-frame opening counter-gap entries.

No execution, provider, account, live database, notification or timer imports.
Underlying-price paths are not converted into option returns or fills.
"""
from __future__ import annotations
from collections import Counter,defaultdict
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from statistics import median
import argparse,json,math,random,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_reentry import NY,bands,dynamic_interval,load_symbol,wilson
from scripts.study_opening_confluence import periods,prior_closes,simultaneous_outcome

HORIZONS=(1,3,5,15,30,60)
TARGETS=(.1,.25,.5,1.)
STOPS=(.1,.25,.5,1.)


def opening_levels(histories):
    """Pre-open thresholds, using only the nineteen completed prior closes.

    For the same opening price, outside all upper initial bands is equivalent
    to exceeding the maximum dynamic upper threshold. No hourly/daily future
    close or three live HTTP requests are necessary for this calculation.
    """
    if set(histories)!={'15M','HOUR','DAY'}:raise ValueError('THREE_FRAMES_REQUIRED')
    if any(len(values)!=20 for values in histories.values()):raise ValueError('EXACT_HISTORY_REQUIRED')
    ranges={frame:dynamic_interval(values[1:]) for frame,values in histories.items()}
    return dict(upper=max(r[0] for r in ranges.values()),lower=min(r[1] for r in ranges.values()),frames=ranges)


def opening_side(levels,price):
    return 'UPPER' if price>levels['upper'] else 'LOWER' if price<levels['lower'] else None


def initial_geometry(closes,opening):
    if len(closes)!=20 or not all(math.isfinite(float(v)) and float(v)>0 for v in [*closes,opening]):
        raise ValueError('EXACT_POSITIVE_HISTORY_REQUIRED')
    upper,lower=bands(closes[1:]+[opening]);pu,pl=bands(closes)
    side='UPPER' if opening>upper else 'LOWER' if opening<lower else None
    du,dl=dynamic_interval(closes[1:])
    width=upper-lower
    return dict(side=side,previous_side='UPPER' if opening>pu else 'LOWER' if opening<pl else None,
        upper=upper,lower=lower,previous_upper=pu,previous_lower=pl,dynamic_upper=du,dynamic_lower=dl,
        exposure_width=(opening-upper if side=='UPPER' else lower-opening)/width if side and width>0 else None)


def path_stats(rows,entry,side):
    if not rows or any(r is None for r in rows):return dict(available=False)
    sign=-1 if side=='UPPER' else 1
    extremes=[sign*(p-entry)/entry*100 for r in rows for p in (r[2],r[3])]
    return dict(available=True,close_pct=sign*(rows[-1][4]-entry)/entry*100,
        favorable_close=sign*(rows[-1][4]-entry)>0,mfe_pct=max(0,*extremes),mae_pct=max(0,-min(extremes)),
        best_minute_bin=max(range(len(rows)),key=lambda i:sign*((rows[i][3] if sign<0 else rows[i][2])-entry))+1)


def barrier_race(rows,entry,side,target,stop):
    """First minute containing the target/stop; never invent high-low order."""
    if not rows or any(r is None for r in rows):return dict(state='UNKNOWN')
    if not all(math.isfinite(v) and v>0 for v in (entry,target,stop)) or side not in ('UPPER','LOWER'):raise ValueError('INVALID_BARRIER')
    sign=-1 if side=='UPPER' else 1;cost=Decimal(str(entry))
    goal=cost*(1+sign*Decimal(str(target))/100);loss=cost*(1-sign*Decimal(str(stop))/100)
    for i,row in enumerate(rows):
        opened,high,low=(Decimal(str(row[j])) for j in (1,2,3))
        # The first trade of the minute precedes its high/low.
        if (opened>=goal if sign>0 else opened<=goal):return dict(state='TARGET_FIRST',minute_bin=i+1,resolved_by_open=True)
        if (opened<=loss if sign>0 else opened>=loss):return dict(state='STOP_FIRST',minute_bin=i+1,resolved_by_open=True)
        hit=high>=goal if sign>0 else low<=goal
        lost=low<=loss if sign>0 else high>=loss
        if hit and lost:return dict(state='SAME_MINUTE_AMBIGUOUS',minute_bin=i+1,resolved_by_open=False)
        if hit:return dict(state='TARGET_FIRST',minute_bin=i+1,resolved_by_open=False)
        if lost:return dict(state='STOP_FIRST',minute_bin=i+1,resolved_by_open=False)
    return dict(state='NEITHER')


def barrier_summary(rows):
    counts=Counter(r['state'] for r in rows);n=sum(v for k,v in counts.items() if k!='UNKNOWN')
    good=counts['TARGET_FIRST'];ambiguous=counts['SAME_MINUTE_AMBIGUOUS']
    bins=[r['minute_bin'] for r in rows if r['state']=='TARGET_FIRST']
    return dict(n=n,unknown=counts['UNKNOWN'],target_first=good,stop_first=counts['STOP_FIRST'],
        ambiguous=ambiguous,neither=counts['NEITHER'],
        target_first_observed_lower_pct=100*good/n if n else None,
        target_first_observed_upper_pct=100*(good+ambiguous)/n if n else None,
        median_target_minute_bin=median(bins) if bins else None)


def bucket(value):return 'NEAR_LT25' if value<.25 else 'MID_25_TO100' if value<1 else 'FAR_GE100'


def summarize(events):
    horizons={}
    for h in HORIZONS:
        valid=[e['future'][str(h)] for e in events if e['future'][str(h)]['available']]
        hits=sum(p['favorable_close'] for p in valid);n=len(valid)
        horizons[str(h)]=dict(n=n,favorable=hits,favorable_pct=100*hits/n if n else None,wilson95=wilson(hits,n),
            median_close_pct=median(p['close_pct'] for p in valid) if valid else None,
            median_mfe_pct=median(p['mfe_pct'] for p in valid) if valid else None,
            median_mae_pct=median(p['mae_pct'] for p in valid) if valid else None)
    returns=[e['return15'] for e in events if e['return15']['available']]
    timing={}
    for delay in (0,1,3):
        paths=[e['entry_timing'][str(delay)]['path'] for e in events if e['entry_timing'][str(delay)]['path']['available']]
        races=[e['entry_timing'][str(delay)]['race_025_050'] for e in events]
        timing[str(delay)]=dict(n=len(paths),median_mfe_pct=median(p['mfe_pct'] for p in paths) if paths else None,
            median_mae_pct=median(p['mae_pct'] for p in paths) if paths else None,
            favorable_close=sum(p['favorable_close'] for p in paths),race_025_050=barrier_summary(races))
    return dict(n=len(events),dates=len({e['day'] for e in events}),symbols=len({e['symbol'] for e in events}),
        horizons=horizons,return15=dict(n=len(returns),hits=sum(p['hit'] for p in returns),
            simultaneous_hits=sum(e['all_three_return15'].get('hit',False) for e in events if e['return15']['available'])),
        barriers={f'{t:g}/{s:g}':barrier_summary([e['barriers'][f'{t:g}/{s:g}'] for e in events]) for t in TARGETS for s in STOPS},
        entry_timing=timing)


def bootstrap(events,iterations=4000):
    by_day=defaultdict(lambda:[0,0,0,0])
    for e in events:
        p=e['future']['15']
        if not p['available']:continue
        i=0 if e['triple'] else 2;by_day[e['day']][i]+=int(p['favorable_close']);by_day[e['day']][i+1]+=1
    totals=list(by_day.values());rng=random.Random(20261202);values=[]
    if not totals:return dict(dates=0,interval_pp=None)
    for _ in range(iterations):
        selected=[totals[rng.randrange(len(totals))] for _ in totals]
        a,b,c,d=(sum(row[i] for row in selected) for i in range(4))
        if b and d:values.append(100*(a/b-c/d))
    values.sort()
    return dict(dates=len(totals),iterations=iterations,usable=len(values),interval_pp=[values[int(.025*len(values))],values[min(len(values)-1,int(.975*len(values)))]] if values else None)


def matched_controls(events):
    complete=[e for e in events if e['future']['15']['available']]
    treated=[e for e in complete if e['triple']];controls=[e for e in complete if not e['triple']]
    pairs=[];missing=[]
    for e in treated:
        def score(c):return abs(math.log1p(c['exposure_width'])-math.log1p(e['exposure_width']))+abs(math.log1p(abs(c['gap_pct']))-math.log1p(abs(e['gap_pct'])))
        pool=[c for c in controls if c['side']==e['side'] and bucket(c['exposure_width'])==bucket(e['exposure_width'])
            and abs((datetime.fromisoformat(c['day'])-datetime.fromisoformat(e['day'])).days)<=30]
        chosen=sorted(pool,key=lambda c:(score(c),c['day'],c['symbol']))[:3]
        if len(chosen)<3:missing.append(dict(symbol=e['symbol'],day=e['day'],available=len(chosen)));continue
        pairs.append(dict(symbol=e['symbol'],day=e['day'],triple_corrects=e['future']['15']['favorable_close'],
            control_correction_rate=sum(c['future']['15']['favorable_close'] for c in chosen)/3,
            controls=[dict(symbol=c['symbol'],day=c['day'],score=score(c),exposure_width=c['exposure_width'],gap_pct=c['gap_pct']) for c in chosen]))
    return dict(matched=len(pairs),unmatched=missing,pairs=pairs,
        triple_pct=100*sum(p['triple_corrects'] for p in pairs)/len(pairs) if pairs else None,
        controls_pct=100*sum(p['control_correction_rate'] for p in pairs)/len(pairs) if pairs else None,
        interpretation='Descriptive same-side/similarly-distant controls, reused observations; not a causal effect estimate')


def leave_out(events,field):
    rows=[e for e in events if e['triple'] and e['future']['15']['available']];results=[]
    for value in sorted({e[field] for e in rows}):
        keep=[e for e in rows if e[field]!=value]
        if keep:results.append(dict(excluded=value,n=len(keep),pct=100*sum(e['future']['15']['favorable_close'] for e in keep)/len(keep)))
    return dict(cases=results,minimum_pct=min((r['pct'] for r in results),default=None),maximum_pct=max((r['pct'] for r in results),default=None))


def run(source,out):
    out.mkdir(parents=True,exist_ok=True);calendar=json.loads((source/'calendar.json').read_text())
    manifest=json.loads((source/'source_manifest.json').read_text())
    timelines={f:periods(calendar,f) for f in ('15M','HOUR_CLOCK','HOUR','DAY')}
    events_by_mode={'HOUR_CLOCK':[],'HOUR':[]};coverage={}
    for item in manifest:
        minutes,counts=load_symbol(source,item);counts=Counter(counts)
        for day,opening,closing in calendar:
            counts['sessions']+=1;start=int(datetime.fromisoformat(opening).timestamp());first=minutes.get(start)
            if first is None:counts['missing_open']+=1;continue
            priors={f:prior_closes(minutes,slots,indices[day]) for f,(slots,indices) in timelines.items()}
            for mode in events_by_mode:
                if any(priors[f] is None for f in ('15M',mode,'DAY')):counts[mode+'_missing_common_history']+=1;continue
                counts[mode+'_common_history']+=1;price=first[1]
                g={name:initial_geometry(priors[f],price) for name,f in (('15M','15M'),('HOUR',mode),('DAY','DAY'))}
                side=g['15M']['side']
                if side is None:continue
                counts[mode+'_initial_15m_outside']+=1;triple=g['HOUR']['side']==side and g['DAY']['side']==side
                strict=all(v['previous_side']==side for v in g.values())
                gap_pct=100*(price/priors['15M'][-1]-1);outward=gap_pct>0 if side=='UPPER' else gap_pct<0
                paths={h:[minutes.get(start+60*j) for j in range(h)] for h in HORIZONS}
                geom15=g['15M'];ret=simultaneous_outcome(paths[15],[geom15])
                allret=simultaneous_outcome(paths[15],list(g.values()))
                e=dict(symbol=item['symbol'],day=day,opening_at=opening,opening=price,side=side,triple=triple,
                    hour_match=g['HOUR']['side']==side,daily_match=g['DAY']['side']==side,strict_previous=strict,outward_gap=outward,
                    gap_pct=gap_pct,exposure_width=geom15['exposure_width'],geometry=g,
                    partition='EXTENSION_DEC1_2' if day>='2026-12-01' else 'PREVIOUSLY_EXAMINED',
                    future={str(h):path_stats(paths[h],price,side) for h in HORIZONS},return15=ret,all_three_return15=allret,
                    barriers={f'{t:g}/{s:g}':barrier_race(paths[15],price,side,t,s) for t in TARGETS for s in STOPS},entry_timing={})
                for delay in (0,1,3):
                    forward=paths[15][delay:];reference=forward[0][1] if forward and forward[0] is not None else price
                    e['entry_timing'][str(delay)]=dict(reference_price=reference,
                        path=path_stats(forward,reference,side),race_025_050=barrier_race(forward,reference,side,.25,.5))
                events_by_mode[mode].append(e)
        coverage[item['symbol']]=dict(counts)
    result={}
    for mode,events in events_by_mode.items():
        triples=[e for e in events if e['triple']]
        groups={'COMMON_15M_INITIAL':events,'TRIPLE_LITERAL':triples,'NOT_TRIPLE':[e for e in events if not e['triple']],
            'ONLY_15M':[e for e in events if not e['hour_match'] and not e['daily_match']],
            'TRIPLE_PREVIOUS_AND_OUTWARD':[e for e in triples if e['strict_previous'] and e['outward_gap']],
            'TRIPLE_OUTWARD':[e for e in triples if e['outward_gap']],
            'TRIPLE_UPPER':[e for e in triples if e['side']=='UPPER'],'TRIPLE_LOWER':[e for e in triples if e['side']=='LOWER'],
            'TRIPLE_DEVELOPMENT':[e for e in triples if e['partition']=='PREVIOUSLY_EXAMINED'],
            'TRIPLE_EXTENSION':[e for e in triples if e['partition']=='EXTENSION_DEC1_2']}
        for name in ('NEAR_LT25','MID_25_TO100','FAR_GE100'):
            groups['TRIPLE_'+name]=[e for e in triples if bucket(e['exposure_width'])==name]
            groups['NOT_TRIPLE_'+name]=[e for e in events if not e['triple'] and bucket(e['exposure_width'])==name]
        result[mode]=dict(groups={name:summarize(rows) for name,rows in groups.items()},
            correction_difference_bootstrap=bootstrap(events),matched_controls=matched_controls(events),
            leave_one_symbol_out=leave_out(events,'symbol'),leave_one_date_out=leave_out(events,'day'))
    analysis=dict(at=datetime.now(NY).isoformat(),source=str(source),primary_hour='HOUR_CLOCK',
        row_count=sum(item['rows'] for item in manifest),symbols=len(manifest),calendar_days=len(calendar),coverage=coverage,modes=result,
        study_scope='Underlying opening-price references, not actual options entries, 10% profits or execution probabilities',
        source_manifest_sha256=sha256((source/'source_manifest.json').read_bytes()).hexdigest())
    (out/'analysis.json').write_text(json.dumps(analysis,indent=2))
    (out/'events.json').write_text(json.dumps(events_by_mode,indent=2))
    print(json.dumps({mode:{k:dict(n=v['n'],dates=v['dates'],correction15=v['horizons']['15'],return15=v['return15']) for k,v in info['groups'].items() if k in ('TRIPLE_LITERAL','NOT_TRIPLE','TRIPLE_EXTENSION','TRIPLE_PREVIOUS_AND_OUTWARD')} for mode,info in result.items()}))
    return analysis,events_by_mode


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('source',type=Path);parser.add_argument('out',type=Path)
    args=parser.parse_args();run(args.source,args.out)
