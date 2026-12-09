"""Offline comparison of minimum price exposure outside Bollinger bands.

Input is a frozen set of already-valid strategy observations. This script has
no execution, account, HTTP, database, alert or production configuration access.
It measures admission and price-confirmation delay, never option profitability.
"""
from __future__ import annotations
import argparse,json,math
from datetime import datetime,timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

NY=ZoneInfo('America/New_York')
THRESHOLDS=(0,.25,.5,.75,1,1.5,2)


def timestamp(value):
    result=datetime.fromisoformat(value.replace('Z','+00:00'))
    if result.tzinfo is None or result.utcoffset() is None:raise ValueError('AWARE_TIMESTAMP_REQUIRED')
    return result


def opening_candle(candle):
    """Exemption follows the official 15m candle, never the time of inspection."""
    local=timestamp(candle).astimezone(NY)
    return local.weekday()<5 and (local.hour,local.minute,local.second,local.microsecond) in ((9,30,0,0),(9,45,0,0))


def exposure(observation,side):
    price,upper,lower=(float(observation[k]) for k in ('price','upper','lower'))
    if not all(math.isfinite(v) for v in (price,upper,lower)) or upper<=lower:
        raise ValueError('INVALID_GEOMETRY')
    if side=='SUPERIOR':distance=price-upper
    elif side=='INFERIOR':distance=lower-price
    else:raise ValueError('INVALID_SIDE')
    return 100*distance/(upper-lower)


def evaluate(event,minimum,*,exempt_opening=True):
    minimum=float(minimum)
    if not math.isfinite(minimum) or minimum<0:raise ValueError('INVALID_THRESHOLD')
    first=timestamp(event['first_at']);candle=timestamp(event['candle'])
    if not candle<=first<candle+timedelta(minutes=15):raise ValueError('INVALID_EVENT_CLOCK')
    end=min(first+timedelta(seconds=30),candle+timedelta(minutes=15))
    values=[]
    for item in event['observations']:
        when=timestamp(item['at'])
        if item.get('valid_base') is not True or not first<=when<end:continue
        pct=exposure(item,event['side'])
        if pct<=0:continue
        values.append((when,pct))
    values.sort(key=lambda pair:pair[0])
    exact=bool(values and abs((values[0][0]-first).total_seconds())<.001)
    exempt=exempt_opening and opening_candle(event['candle'])
    applied=0. if exempt else minimum
    passing=next(((at,pct) for at,pct in values if pct>=applied),None)
    return dict(complete_first_observation=exact,opening=opening_candle(event['candle']),exempt=exempt,
        minimum=applied,observations=len(values),initial_exposure=values[0][1] if values else None,
        state='MISSING_FIRST_OBSERVATION' if not exact else 'RECORDED_PASS' if passing else 'NO_RECORDED_PASS',
        first_pass_at=passing[0].isoformat() if passing and exact else None,
        extra_seconds=(passing[0]-first).total_seconds() if passing and exact else None)


def summarize(results):
    usable=[r for r in results if r['complete_first_observation']]
    passing=[r for r in usable if r['state']=='RECORDED_PASS']
    waits=[r['extra_seconds'] for r in passing]
    return dict(events=len(results),usable=len(usable),missing=len(results)-len(usable),
        immediate=sum(w<.001 for w in waits),later=sum(w>=.001 for w in waits),
        no_recorded_pass=sum(r['state']=='NO_RECORDED_PASS' for r in usable),
        median_extra_seconds=median(waits) if waits else None,max_extra_seconds=max(waits) if waits else None)


def study(events):
    rows=[];cases=[]
    for policy in ('UNIFORM','EXEMPT_FIRST_TWO'):
        for threshold in THRESHOLDS:
            evaluated=[evaluate(event,threshold,exempt_opening=policy=='EXEMPT_FIRST_TWO') for event in events]
            rows.append(dict(policy=policy,threshold=threshold,all=summarize(evaluated),
                opening=summarize([r for r in evaluated if r['opening']]),
                rest=summarize([r for r in evaluated if not r['opening']])))
            if threshold==1 and policy=='EXEMPT_FIRST_TWO':
                cases=[dict(symbol=e['symbol'],candle=e['candle'],side=e['side'],first_at=e['first_at'],result=r)
                    for e,r in zip(events,evaluated)]
    return dict(summary=rows,cases_at_one_pct=cases,
        limitations=['Observed valid ticks only. No recorded pass is not proof that none occurred in a data gap.',
            'No completed-candle high/low or future final bands are used to authorize a past entry.',
            'No clock renewal, holding-time rule or fixed confirmation wait.',
            'Price admission/delay does not estimate probability of an options gain or execution.'],
        production_enabled=False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();data=json.loads(args.input.read_text(encoding='utf-8'))
    result=study(data['events']);args.output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result['summary']))


if __name__=='__main__':main()
