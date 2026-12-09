"""Offline confluence of opening gaps across 15m, hour and daily Bollinger.

Only frozen study evidence is read. No providers, orders or live DB access.
"""
from __future__ import annotations
from pathlib import Path
from datetime import datetime
from collections import Counter,defaultdict
from statistics import median
from hashlib import sha256
import argparse,json,random,csv,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_reentry import NY,bands,dynamic_interval,load_symbol,summary

def periods(calendar,frame):
    result=[];indices={}
    for day,opening,closing in calendar:
        start=int(datetime.fromisoformat(opening).timestamp());end=int(datetime.fromisoformat(closing).timestamp())
        indices[day]=len(result)
        if frame=='DAY':result.append((start,end));continue
        span=900 if frame=='15M' else 3600
        anchor=start-1800 if frame=='HOUR_CLOCK' else start
        result.extend((max(t,start),min(t+span,end)) for t in range(anchor,end,span))
    return result,indices

def prior_closes(minutes,slots,index):
    if index<20:return None
    values=[minutes.get(end-60) for _,end in slots[index-20:index]]
    if any(row is None for row in values):return None
    return [row[4] for row in values]

def exposure(closes,opening,side):
    pu,pl=bands(closes);iu,il=bands(closes[1:]+[opening]);upper=side=='UPPER'
    previous=(opening>pu if upper else opening<pl)
    initial=(opening>iu if upper else opening<il)
    du,dl=dynamic_interval(closes[1:])
    return dict(previous=previous,initial=initial,strict=previous and initial,
        previous_upper=pu,previous_lower=pl,initial_upper=iu,initial_lower=il,
        dynamic_upper=du,dynamic_lower=dl)

def simultaneous_outcome(rows,exposures):
    if any(r is None for r in rows):return dict(available=False)
    lower=max(e['dynamic_lower'] for e in exposures);upper=min(e['dynamic_upper'] for e in exposures)
    if lower>upper:return dict(available=True,intersection_exists=False,hit=False,observed_hit=False,first_minute_bin=None)
    bins=[i+1 for i,r in enumerate(rows) if r[3]<=upper and r[2]>=lower]
    observed=any(lower<=p<=upper for r in rows for p in r[1:5])
    return dict(available=True,intersection_exists=True,hit=bool(bins),observed_hit=observed,first_minute_bin=bins[0] if bins else None)

def summarize(rows):
    result=summary(rows)
    for h in (1,3,5,15):
        valid=[e['all_three_future'][str(h)] for e in rows if e['all_three_future'][str(h)]['available']]
        n=len(valid);hits=sum(e['hit'] for e in valid)
        result['horizons'][str(h)].update(all_three_n=n,all_three_hits=hits,
            all_three_pct=100*hits/n if n else None,
            all_three_observed_hits=sum(e['observed_hit'] for e in valid),
            all_three_no_intersection=sum(not e['intersection_exists'] for e in valid))
    result['median_15m_exposure_width']=median(e['exposure_width'] for e in rows) if rows else None
    return result

def bootstrap_difference(rows,iterations=4000):
    by_day=defaultdict(list)
    for e in rows:
        if e['future']['15']['available']:by_day[e['day']].append(e)
    totals=[]
    for day,values in sorted(by_day.items()):
        t=[e for e in values if e['triple']];c=[e for e in values if not e['triple']]
        totals.append((sum(e['future']['15']['dynamic_return'] for e in t),len(t),sum(e['future']['15']['dynamic_return'] for e in c),len(c)))
    rng=random.Random(20261201);deltas=[]
    if not totals:return dict(iterations=iterations,usable=0,interval=None)
    for _ in range(iterations):
        sample=[totals[rng.randrange(len(totals))] for __ in totals]
        th,tn,ch,cn=(sum(r[i] for r in sample) for i in range(4))
        if tn and cn:deltas.append(100*(th/tn-ch/cn))
    deltas.sort()
    return dict(iterations=iterations,usable=len(deltas),dates=len(totals),
        triple_dates=len({e['day'] for e in rows if e['triple'] and e['future']['15']['available']}),
        interval=[deltas[int(.025*len(deltas))],deltas[min(len(deltas)-1,int(.975*len(deltas)))]] if deltas else None)

def run(source,out):
    out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((source/'source_manifest.json').read_text());calendar=json.loads((source/'calendar.json').read_text())
    old_events=json.loads((source/'events.json').read_text());mapping={(e['symbol'],e['day']):e for e in old_events if e['primary']}
    source_validation=json.loads((source/'validation.json').read_text());assert source_validation['successful']
    for name in ('analysis.json','events.json','source_manifest.json','calendar.json'):
        key=next(k for k in source_validation['sources'] if k.replace('\\','/').endswith('/'+name))
        assert sha256((source/name).read_bytes()).hexdigest()==source_validation['sources'][key]
    timelines={frame:periods(calendar,frame) for frame in ('15M','HOUR','HOUR_CLOCK','DAY')}
    rows_by_mode={'HOUR':[],'HOUR_CLOCK':[]};coverage={}
    for item in manifest:
        minutes,_=load_symbol(source,item);counts=Counter()
        for day,opening,closing in calendar:
            original=mapping.get((item['symbol'],day))
            if original is None:continue
            counts['original_primary_cases']+=1
            priors={frame:prior_closes(minutes,slots,indices[day]) for frame,(slots,indices) in timelines.items()}
            if priors['DAY'] is None:counts['missing_daily_20closes']+=1
            for mode in ('HOUR','HOUR_CLOCK'):
                if priors[mode] is None:counts[mode+'_missing_hour_20closes']+=1
                if any(priors[f] is None for f in ('15M',mode,'DAY')):continue
                counts[mode+'_common_history']+=1
                e=dict(original);side=e['side'];p=e['opening']
                geometry={label:exposure(priors[frame],p,side) for label,frame in [('15M','15M'),('HOUR',mode),('DAY','DAY')]}
                assert geometry['15M']['strict']
                hour=geometry['HOUR']['strict'];daily=geometry['DAY']['strict']
                start=int(datetime.fromisoformat(opening).timestamp())
                e.update(hour_alignment=mode,geometry=geometry,hour_match=hour,daily_match=daily,
                    triple=hour and daily,triple_initial=geometry['HOUR']['initial'] and geometry['DAY']['initial'],
                    only_15m=not hour and not daily,
                    all_three_future={str(h):simultaneous_outcome([minutes.get(start+j*60) for j in range(h)],list(geometry.values())) for h in (1,3,5,15)})
                rows_by_mode[mode].append(e)
        coverage[item['symbol']]=dict(counts)
    results={}
    for mode,rows in rows_by_mode.items():
        groups={'COMMON_15M':rows,'ONLY_15M':[e for e in rows if e['only_15m']],
            '15M_PLUS_HOUR':[e for e in rows if e['hour_match']],
            '15M_PLUS_DAILY':[e for e in rows if e['daily_match']],
            'TRIPLE':[e for e in rows if e['triple']],
            'NOT_TRIPLE':[e for e in rows if not e['triple']],
            'TRIPLE_INITIAL_ONLY_SENSITIVITY':[e for e in rows if e['triple_initial']]}
        groups.update({'TRIPLE_'+side:[e for e in groups['TRIPLE'] if e['side']==side] for side in ('UPPER','LOWER')})
        groups.update({'TRIPLE_'+part:[e for e in groups['TRIPLE'] if e['partition']==part] for part in ('EARLY70','RECENT30')})
        for label,low,high in [('NEAR_LT25',0,.25),('FAR_GE25',.25,float('inf'))]:
            subset=[e for e in rows if low<=e['exposure_width']<high]
            groups['TRIPLE_'+label]=[e for e in subset if e['triple']]
            groups['NOT_TRIPLE_'+label]=[e for e in subset if not e['triple']]
        results[mode]=dict(groups={k:summarize(v) for k,v in groups.items()},difference_bootstrap=bootstrap_difference(rows))
    result=dict(at=datetime.now(NY).isoformat(),source=str(source),original_primary_cases=len(mapping),
        coverage=coverage,modes=results,source_manifest_sha256=sha256((source/'source_manifest.json').read_bytes()).hexdigest())
    (out/'analysis.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (out/'events.json').write_text(json.dumps(rows_by_mode,indent=2),encoding='utf-8')
    with (out/'cases.csv').open('w',encoding='utf-8',newline='') as f:
        writer=csv.writer(f);writer.writerow(['alignment','symbol','day','side','hour_match','daily_match','triple','return15','return_all_three_15','exposure_width'])
        for mode,rows in rows_by_mode.items():
            for e in rows:writer.writerow([mode,e['symbol'],e['day'],e['side'],e['hour_match'],e['daily_match'],e['triple'],e['future']['15'].get('dynamic_return'),e['all_three_future']['15'].get('hit'),e['exposure_width']])
    print(json.dumps({mode:{k:dict(n=v['horizons']['15']['n'],hits=v['horizons']['15']['hits'],pct=v['horizons']['15']['dynamic_pct'],all_three_hits=v['horizons']['15']['all_three_hits'],dates=v['dates']) for k,v in value['groups'].items()} for mode,value in results.items()},indent=2))
    return result,rows_by_mode

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('out',type=Path);args=p.parse_args();run(args.source,args.out)
