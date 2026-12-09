"""Offline opening-gap return study. Reads frozen research files only.

Never imports execution, account clients or market writers. Dynamic bands use
19 completed closes + current price, never the completed opening candle close.
"""
from __future__ import annotations
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter,defaultdict
from statistics import fmean,median
from hashlib import sha256
import argparse,csv,gzip,json,math,random

NY=ZoneInfo('America/New_York')

def bands(values):
    mid=fmean(values);distance=2*math.sqrt(fmean((p-mid)**2 for p in values))
    return mid+distance,mid-distance

def dynamic_interval(prior19):
    """Prices inside BB20/2 at that same price, solved without future data."""
    assert len(prior19)==19
    avg=fmean(prior19);ss=sum((p-avg)**2 for p in prior19)
    half=math.sqrt(4*20*ss/(19*(19-4)))
    return avg+half,avg-half

def classify(prior20,opening):
    pu,pl=bands(prior20);iu,il=bands(prior20[1:]+[opening])
    side='UPPER' if opening>pu else 'LOWER' if opening<pl else None
    if side is None:return None
    sign=-1 if side=='UPPER' else 1
    initial_outside=opening>iu if side=='UPPER' else opening<il
    outward_gap=sign*(opening-prior20[-1])<0
    du,dl=dynamic_interval(prior20[1:])
    return dict(side=side,direction=sign,primary=initial_outside and outward_gap,
        initial_outside=initial_outside,outward_gap=outward_gap,
        previous_close_inside=pl<=prior20[-1]<=pu,
        previous_upper=pu,previous_lower=pl,initial_upper=iu,initial_lower=il,
        dynamic_upper_threshold=du,dynamic_lower_threshold=dl,
        exposure_width=abs(opening-(pu if side=='UPPER' else pl))/(pu-pl) if pu>pl else None)

def overlap(row,lower,upper):return row[3]<=upper and row[2]>=lower

def outcome(rows,opening,g,h):
    if len(rows)!=h or any(r is None for r in rows):return dict(available=False)
    sign=g['direction'];du,dl=g['dynamic_upper_threshold'],g['dynamic_lower_threshold']
    dynamic=[i+1 for i,r in enumerate(rows) if overlap(r,dl,du)]
    frozen=[i+1 for i,r in enumerate(rows) if overlap(r,g['previous_lower'],g['previous_upper'])]
    observed=[i+1 for i,r in enumerate(rows) if any(dl<=p<=du for p in r[1:5])]
    close=rows[-1][4];u,l=bands([*g['_prior19'],close])
    favorable=[sign*(p-opening)/opening*100 for r in rows for p in (r[2],r[3])]
    return dict(available=True,dynamic_return=bool(dynamic),frozen_return=bool(frozen),
        observed_ohlc_inside=bool(observed),
        first_dynamic_minute_bin=dynamic[0] if dynamic else None,
        first_frozen_minute_bin=frozen[0] if frozen else None,
        close_inside_dynamic=l<=close<=u,
        counter_gap_close_pct=sign*(close-opening)/opening*100,
        mfe_pct=max([0]+favorable),mae_pct=-min([0]+favorable))

def wilson(hits,n):
    if not n:return None
    z=1.959963984540054;p=hits/n;denom=1+z*z/n
    center=(p+z*z/(2*n))/denom
    delta=z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denom
    return [100*(center-delta),100*(center+delta)]

def summary(events):
    result=dict(events=len(events),dates=len({e['day'] for e in events}),symbols=len({e['symbol'] for e in events}),horizons={})
    for h in (1,3,5,15):
        valid=[e['future'][str(h)] for e in events if e['future'][str(h)]['available']]
        n=len(valid);hits=sum(v['dynamic_return'] for v in valid)
        result['horizons'][str(h)]=dict(n=n,missing=len(events)-n,hits=hits,
            dynamic_pct=100*hits/n if n else None,wilson95=wilson(hits,n),
            frozen_hits=sum(v['frozen_return'] for v in valid),
            observed_ohlc_inside_hits=sum(v['observed_ohlc_inside'] for v in valid),
            frozen_pct=100*fmean(v['frozen_return'] for v in valid) if n else None,
            close_inside_pct=100*fmean(v['close_inside_dynamic'] for v in valid) if n else None,
            positive_close_pct=100*fmean(v['counter_gap_close_pct']>0 for v in valid) if n else None,
            median_counter_gap_close_pct=median(v['counter_gap_close_pct'] for v in valid) if n else None,
            mean_mfe_pct=fmean(v['mfe_pct'] for v in valid) if n else None,
            mean_mae_pct=fmean(v['mae_pct'] for v in valid) if n else None,
            median_mae_pct=median(v['mae_pct'] for v in valid) if n else None)
    return result

def date_bootstrap(events,iterations=4000):
    groups=defaultdict(list)
    for e in events:
        if e['future']['15']['available']:groups[e['day']].append(int(e['future']['15']['dynamic_return']))
    days=sorted(groups);rng=random.Random(20261130);rates=[]
    if len(days)<2:return dict(days=len(days),interval=None)
    totals=[(sum(groups[d]),len(groups[d])) for d in days]
    for _ in range(iterations):
        sample=[totals[rng.randrange(len(totals))] for __ in days]
        rates.append(100*sum(r[0] for r in sample)/sum(r[1] for r in sample))
    rates.sort()
    return dict(days=len(days),iterations=iterations,interval=[rates[int(.025*iterations)],rates[int(.975*iterations)]])

def load_symbol(folder,item):
    path=folder/'source'/(item['symbol']+'.json.gz')
    assert sha256(path.read_bytes()).hexdigest()==item['sha256']
    with gzip.open(path,'rt',encoding='utf-8') as f:raw=json.load(f)
    minutes={};invalid=0;duplicates=0
    for r in raw:
        try:
            stamp=datetime.fromisoformat(r[0]);t=int(stamp.timestamp())
            assert stamp.utcoffset() is not None and stamp.second==stamp.microsecond==0
            assert len(r)==6 and all(math.isfinite(float(v)) for v in r[1:])
            assert min(r[1:5])>0 and r[2]>=max(r[1],r[3],r[4]) and r[3]<=min(r[1],r[4]) and r[5]>=0
        except (ValueError,TypeError,AssertionError):invalid+=1;continue
        if t in minutes:
            assert minutes[t][1:]==r[1:],'CONFLICTING_TIMESTAMPS'
            duplicates+=1
        minutes[t]=r
    return minutes,dict(raw=len(raw),valid=len(minutes),invalid=invalid,duplicate_instants=duplicates)

def replay(folder):
    calendar=json.loads((folder/'calendar.json').read_text());manifest=json.loads((folder/'source_manifest.json').read_text())
    periods=[];session_indices={};coverage={};events=[];eligible=[]
    for day,a,b in calendar:
        start=int(datetime.fromisoformat(a).timestamp());end=int(datetime.fromisoformat(b).timestamp())
        assert datetime.fromtimestamp(start,NY).strftime('%H:%M')=='09:30'
        session_indices[day]=len(periods)
        periods.extend((t,min(t+900,end)) for t in range(start,end,900))
    split=calendar[int(.7*len(calendar))][0]
    for item in manifest:
        minutes,counts=load_symbol(folder,item);counts=Counter(counts)
        for day,a,b in calendar:
            counts['candidate_days']+=1;i=session_indices[day]
            if i<20:counts['missing_previous_periods']+=1;continue
            prior=[minutes.get(end-60) for _,end in periods[i-20:i]]
            if any(r is None for r in prior):counts['incomplete_previous_closes']+=1;continue
            start=int(datetime.fromisoformat(a).timestamp());row=minutes.get(start)
            if row is None:counts['missing_0930_open']+=1;continue
            counts['eligible_days']+=1;eligible.append(dict(symbol=item['symbol'],day=day))
            closes=[r[4] for r in prior];g=classify(closes,row[1])
            if g is None:counts['opening_inside_previous']+=1;continue
            counts['opening_outside_previous']+=1
            g['_prior19']=closes[1:]
            e=dict(symbol=item['symbol'],day=day,opening=row[1],gap_pct=100*(row[1]/closes[-1]-1),
                partition='EARLY70' if day<split else 'RECENT30',**{k:v for k,v in g.items() if not k.startswith('_')},
                future={str(h):outcome([minutes.get(start+60*j) for j in range(h)],row[1],g,h) for h in (1,3,5,15)})
            events.append(e)
        coverage[item['symbol']]=dict(counts)
    primary=[e for e in events if e['primary']]
    groups={'PRIMARY':primary,'PREVIOUS_ONLY':events,
        'PREVIOUS_OUTSIDE_INITIAL_INSIDE':[e for e in events if not e['initial_outside']]}
    groups.update({side:[e for e in primary if e['side']==side] for side in ('UPPER','LOWER')})
    groups.update({part:[e for e in primary if e['partition']==part] for part in ('EARLY70','RECENT30')})
    groups['NOVEMBER']=[e for e in primary if e['day']>='2026-11-01']
    groups['PREVIOUS_CLOSE_INSIDE']=[e for e in primary if e['previous_close_inside']]
    groups['PREVIOUS_CLOSE_OUTSIDE']=[e for e in primary if not e['previous_close_inside']]
    for name,low,high in [('EXPOSURE_LT_10PCT_WIDTH',0,.1),('EXPOSURE_10_TO_25PCT_WIDTH',.1,.25),('EXPOSURE_GE_25PCT_WIDTH',.25,math.inf)]:
        groups[name]=[e for e in primary if e['exposure_width'] is not None and low<=e['exposure_width']<high]
    summaries={k:summary(v) for k,v in groups.items()}
    symbols={item['symbol']:summary([e for e in primary if e['symbol']==item['symbol']]) for item in manifest}
    analysis=dict(created_at=datetime.now(NY).isoformat(),source='ALPACA/iex REGULAR',calendar_days=len(calendar),
        start=calendar[0][0],end=calendar[-1][0],chronological_split=split,coverage=coverage,
        eligible_symbol_days=len(eligible),eligible_dates=len({e['day'] for e in eligible}),
        summaries=summaries,symbols=symbols,date_bootstrap_15m=date_bootstrap(primary))
    (folder/'analysis.json').write_text(json.dumps(analysis,indent=2),encoding='utf-8')
    (folder/'events.json').write_text(json.dumps(events,indent=2),encoding='utf-8')
    with (folder/'cases.csv').open('w',encoding='utf-8',newline='') as f:
        fields=['symbol','day','side','opening','gap_pct','primary','initial_outside','previous_close_inside','exposure_width','return_1m','return_3m','return_5m','return_15m','first_return_minute_bin','close_inside_15m','mae_15m_pct']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for e in events:
            row={k:e[k] for k in fields if k in e}
            row.update({'return_'+str(h)+'m':e['future'][str(h)].get('dynamic_return') for h in (1,3,5,15)})
            row.update(first_return_minute_bin=e['future']['15'].get('first_dynamic_minute_bin'),close_inside_15m=e['future']['15'].get('close_inside_dynamic'),mae_15m_pct=e['future']['15'].get('mae_pct'))
            writer.writerow(row)
    print(json.dumps({k:analysis[k] for k in ('calendar_days','start','end','eligible_symbol_days','chronological_split','summaries','date_bootstrap_15m')},indent=2))
    return analysis,events

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('folder',type=Path);args=p.parse_args();replay(args.folder)
