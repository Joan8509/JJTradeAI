"""Offline ORB application study. Fixed hypotheses, causal inputs, no live I/O.

Reuses already examined frozen outcomes; temporal partitions are sensitivity
checks, not a fresh holdout. Never converts underlying paths to option returns.
"""
from __future__ import annotations
from collections import Counter,defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import fmean,median
import argparse,html,json,math,random,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_reentry import load_symbol,NY
from scripts.study_complementary_entries import evaluate

VARIANTS=('BASE','EARLY_0945','BODY60','NEAR_LEVEL25','NORMAL_RANGE','BREAKOUT_VOLUME','VWAP_ALIGNED','EARLY_NEAR','RETEST')
RANKINGS=('ALPHABETIC','RVOL')
PROTOCOL=dict(revision=1,variants=VARIANTS,rankings=RANKINGS,opening_minutes=5,
    rvol_min=1.5,rvol_prior_sessions=20,early_minutes=15,opening_body_ratio=.6,
    maximum_extension_opening_width=.25,normal_range_ratio=[.5,2.],breakout_volume_ratio=1.,
    horizon_minutes=30,underlying_target_pct=.25,underlying_stop_pct=.25,
    same_endpoint_delays_minutes=[0,1,2],roundtrip_cost_bps=[0,4,10],
    temporal_selection=dict(train='original EARLY70 dates',minimum_complete=20,minimum_dates=10,
        objective='mean underlying return minus4bp, ambiguous charged stop',test='original RECENT30 dates already examined'),
    limitation='Exploratory multiple comparisons on previously examined history; no options or BBV complementarity claims.')


def opening_range(rows):
    if len(rows)!=5 or any(r is None for r in rows):return None
    high=max(r[2] for r in rows);low=min(r[3] for r in rows);width=high-low
    if width<=0:return None
    return dict(high=high,low=low,width=width,volume=sum(r[5] for r in rows),
        body_ratio=abs(rows[-1][4]-rows[0][1])/width,range_pct=100*width/rows[0][1])


def causal_features(minutes,event,start,previous_ranges):
    """Read only completed minutes strictly preceding the entry boundary."""
    at=event['at'];sign=event['sign']
    if sign not in (-1,1) or at<=start+300 or (at-start)%60:raise ValueError('FORMATION_CLOCK_INVALID')
    rows=[minutes.get(t) for t in range(start,at,60)]
    if any(r is None for r in rows):raise ValueError('FORMATION_MINUTE_MISSING')
    o=opening_range(rows[:5])
    if o is None:raise ValueError('OPENING_RANGE_INVALID')
    last=rows[-1];level=o['high'] if sign>0 else o['low']
    weighted=sum((r[2]+r[3]+r[4])/3*r[5] for r in rows);volume=sum(r[5] for r in rows)
    prior_volume=median(r[5] for r in rows[-6:-1])
    reference=(median(previous_ranges) if len(previous_ranges)==20 and all(v is not None and v>0 for v in previous_ranges) else None)
    return dict(rvol=event['rvol'],minutes_after_open=(at-start)//60,
        opening_body_ratio=o['body_ratio'],opening_range_pct=o['range_pct'],
        opening_close_location=((rows[4][4]-o['low']) if sign>0 else (o['high']-rows[4][4]))/o['width'],
        extension_width=sign*(last[4]-level)/o['width'],
        range_ratio=o['range_pct']/reference if reference else None,
        breakout_volume_ratio=last[5]/prior_volume if prior_volume>0 else None,
        vwap_aligned=sign*(last[4]-weighted/volume)>0 if volume>0 else None,
        breakout_body_ratio=abs(last[4]-last[1])/(last[2]-last[3]) if last[2]>last[3] else None)


def passes(variant,f):
    if variant=='BASE':return True
    if variant=='EARLY_0945':return f['minutes_after_open']<=15
    if variant=='BODY60':return f['opening_body_ratio']>=.6
    if variant=='NEAR_LEVEL25':return 0<f['extension_width']<=.25
    if variant=='NORMAL_RANGE':return f['range_ratio'] is not None and .5<=f['range_ratio']<=2
    if variant=='BREAKOUT_VOLUME':return f['breakout_volume_ratio'] is not None and f['breakout_volume_ratio']>=1
    if variant=='VWAP_ALIGNED':return f['vwap_aligned'] is True
    if variant=='EARLY_NEAR':return passes('EARLY_0945',f) and passes('NEAR_LEVEL25',f)
    raise ValueError('VARIANT_NOT_DEFINED')


def first_daily(events,ranking):
    if ranking not in RANKINGS:raise ValueError('RANKING_NOT_DEFINED')
    def key(e):return (e['at'],-e['features']['rvol'] if ranking=='RVOL' else 0,e['symbol'])
    groups=defaultdict(list)
    for e in events:groups[e['day']].append(e)
    return [min(group,key=key) for _,group in sorted(groups.items())]


def summary(events,field='future30',bootstrap=800):
    known=[e for e in events if e[field]['available']]
    races=[e[field]['races']['0.25/0.25'] for e in known]
    counts=Counter(r['state'] for r in races);returns=[r['conservative_return_pct'] for r in races]
    gross=fmean(returns) if returns else None;groups=defaultdict(list)
    for e,r in zip(known,returns):groups[e['day']].append(r)
    totals=[(sum(v),len(v)) for v in groups.values()];interval=None
    if len(totals)>1 and bootstrap:
        rng=random.Random(20261210);means=[]
        for _ in range(bootstrap):
            selected=[totals[rng.randrange(len(totals))] for _ in totals]
            means.append(sum(x[0] for x in selected)/sum(x[1] for x in selected)-.04)
        means.sort();interval=[means[int(.025*bootstrap)],means[min(bootstrap-1,int(.975*bootstrap))]]
    return dict(signals=len(events),dates=len({e['day'] for e in events}),complete=len(known),unknown=len(events)-len(known),
        outcomes=dict(counts),target_first_pct=100*counts['TARGET_FIRST']/len(known) if known else None,
        mean_gross_underlying_pct=gross,mean_after_roundtrip_cost={str(bp):gross-bp/100 if gross is not None else None for bp in (0,4,10)},
        net4bp_date_bootstrap95=interval,median_mfe_pct=median(e[field]['mfe_pct'] for e in known) if known else None,
        median_mae_pct=median(e[field]['mae_pct'] for e in known) if known else None,
        median_target_minute_bin=median(r['minute_bin'] for r in races if r['state']=='TARGET_FIRST') if counts['TARGET_FIRST'] else None)


def feature_profiles(events):
    fields=('rvol','minutes_after_open','opening_body_ratio','opening_close_location','extension_width','range_ratio','breakout_volume_ratio','breakout_body_ratio')
    out={}
    for state in ('TARGET_FIRST','STOP_FIRST','NEITHER','SAME_MINUTE_AMBIGUOUS'):
        rows=[e for e in events if e['future30']['available'] and e['future30']['races']['0.25/0.25']['state']==state]
        out[state]=dict(events=len(rows),medians={k:median(v) if (v:=[e['features'][k] for e in rows if e['features'][k] is not None]) else None for k in fields})
    return out


def temporal_choice(policies):
    """Choose using EARLY70 only; never rank variants on the recent results."""
    eligible=[]
    for name,row in policies.items():
        old=row['early'];net=old['mean_after_roundtrip_cost']['4']
        if old['complete']>=20 and old['dates']>=10 and net is not None:eligible.append((net,name))
    if not eligible:return dict(state='INSUFFICIENT_EARLY_SAMPLE')
    _,name=max(eligible,key=lambda value:(value[0],value[1]))
    return dict(state='EXPLORATORY_TEMPORAL_CHECK',chosen_on_early_only=name,early=policies[name]['early'],recent=policies[name]['recent'])


def run(previous,out,symbols):
    out.mkdir(parents=True,exist_ok=True)
    # Freeze numerical hypotheses before computing outcomes of new comparisons.
    protocol_path=out/'protocol.json';encoded=json.dumps(PROTOCOL,sort_keys=True,indent=2)
    if protocol_path.exists():assert protocol_path.read_text()==encoded,'PROTOCOL_CHANGED'
    else:protocol_path.write_text(encoded,encoding='utf-8')
    protocol_hash=sha256(protocol_path.read_bytes()).hexdigest()
    registration=out/'registration.json'
    if not registration.exists():registration.write_text(json.dumps(dict(at=datetime.now(NY).isoformat(),protocol_sha256=protocol_hash,
        result_existed=(out/'analysis.json').exists(),previously_examined_history=True),indent=2),encoding='utf-8')
    load=lambda p:json.loads(p.read_text(encoding='utf-8'))
    old=load(previous/'analysis.json');provenance=load(previous/'provenance.json')
    root=Path(__file__).resolve().parents[1];source=root/old['source']
    for path,digest in provenance['files'].items():assert sha256((root/path).read_bytes()).hexdigest()==digest
    calendar=load(source/'calendar.json');sessions={day:(int(datetime.fromisoformat(a).timestamp()),int(datetime.fromisoformat(b).timestamp())) for day,a,b in calendar}
    base=[e for e in old['events'] if e['strategy']=='ORB5_RVOL'];assert len(base)==187
    assert set(symbols)<=set(old['coverage'])
    bases=defaultdict(list)
    for e in base:bases[e['symbol']].append(e)
    retests={(e['symbol'],e['day'],e['sign']):e for e in old['events'] if e['strategy']=='ORB5_RETEST'}
    events=[];coverage={}
    for item in provenance['manifest']:
        minutes,quality=load_symbol(source,item);prior=[];history={}
        for day,a,b in calendar:
            start=sessions[day][0];history[day]=prior[-20:]
            op=opening_range([minutes.get(start+i*60) for i in range(5)])
            prior.append(op['range_pct'] if op else None)
        for e in bases[item['symbol']]:
            start,end=sessions[e['day']];features=causal_features(minutes,e,start,history[e['day']])
            assert features['rvol']>=1.5 and features['extension_width']>0
            record=dict(symbol=e['symbol'],day=e['day'],at=e['at'],at_et=e['at_et'],sign=e['sign'],partition=e['partition'],
                features=features,future30=e['future']['30'],delay1=e['delayed_1m_fixed_endpoint'],
                delay2=evaluate(minutes,e['at']+120,e['sign'],end,28),retest=None)
            # Audit stored baseline path against the exact original minutes.
            assert evaluate(minutes,e['at'],e['sign'],end,30)==record['future30']
            assert evaluate(minutes,e['at']+60,e['sign'],end,29)==record['delay1']
            retest=retests.get((e['symbol'],e['day'],e['sign']))
            if retest:
                assert 0<retest['at']-e['at']<=300
                offset=(retest['at']-e['at'])//60
                record['retest']=dict(symbol=e['symbol'],day=e['day'],at=retest['at'],at_et=retest['at_et'],sign=e['sign'],partition=e['partition'],
                    features=features,future30=retest['future']['30'],
                    fixed_endpoint=evaluate(minutes,retest['at'],e['sign'],end,30-offset),
                    delay1=evaluate(minutes,retest['at']+60,e['sign'],end,29),delay2=evaluate(minutes,retest['at']+120,e['sign'],end,28))
            events.append(record)
        coverage[item['symbol']]=dict(quality)
        print(json.dumps(dict(symbol=item['symbol'],base_events=len(bases[item['symbol']]))),flush=True)
    universes={}
    for universe,allowed in [('SELECTED',set(symbols)),('ALL19',set(old['coverage']))]:
        pool=[e for e in events if e['symbol'] in allowed];policies={}
        for variant in VARIANTS:
            selected=([e['retest'] for e in pool if e['retest']] if variant=='RETEST' else [e for e in pool if passes(variant,e['features'])])
            for ranking in RANKINGS:
                chosen=first_daily(selected,ranking);name=variant+'/'+ranking
                policies[name]=dict(all_signals=summary(selected),first_daily=summary(chosen),
                    early=summary([e for e in chosen if e['partition']=='EARLY70']),recent=summary([e for e in chosen if e['partition']=='RECENT30']),
                    delay1=summary(chosen,'delay1'),delay2=summary(chosen,'delay2'),
                    events=[dict(symbol=e['symbol'],day=e['day'],at=e['at'],at_et=e['at_et']) for e in chosen])
                if variant=='RETEST':policies[name]['fixed_base_endpoint']=summary(chosen,'fixed_endpoint')
        universes[universe]=dict(policies=policies,temporal_choice=temporal_choice(policies),profiles=feature_profiles(pool),
            by_symbol={s:summary([e for e in pool if e['symbol']==s]) for s in sorted(allowed)})
    baseline=universes['SELECTED']['policies']['BASE/ALPHABETIC']['first_daily']
    assert baseline['complete']==42 and baseline['outcomes']=={'TARGET_FIRST':24,'STOP_FIRST':12,'NEITHER':6}
    result=dict(at=datetime.now(NY).isoformat(),protocol=PROTOCOL,protocol_sha256=protocol_hash,
        source=str(source),source_study_sha256=sha256((previous/'analysis.json').read_bytes()).hexdigest(),
        calendar_days=len(calendar),split_day=old['split_day'],selected_symbols=sorted(symbols),
        universes=universes,events=events,coverage=coverage,
        limitations=['Exploratory multiple comparisons; all history already examined.',
            'Same-day first ranking uses only known confirmation time, volume and symbol, not future path.',
            'Minute-close confirmation and next-minute open are ideal references, not live fills.',
            'Target/stop are underlying+.25/-.25, not option+10/-20 or STEP.',
            'Retest uses30minutes after its own entry; separate result fixes original breakout endpoint.',
            'Delays have29/28minutes remaining to original endpoint, not measured live latency.',
            'Missing setup minutes stop original scan; missing full future path stays unknown.',
            'No measured option contract, costs, live BBV day overlap, affordability or execution priority.'])
    (out/'analysis.json').write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')
    rows=[]
    for key,row in universes['SELECTED']['policies'].items():
        s=row['first_daily'];c=s['outcomes'];rows.append('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in
            (key,s['dates'],s['complete'],s['unknown'],c.get('TARGET_FIRST',0),c.get('STOP_FIRST',0),c.get('SAME_MINUTE_AMBIGUOUS',0),c.get('NEITHER',0),round(s['mean_after_roundtrip_cost']['4'],5) if s['complete'] else None))+'</tr>')
    page='<!doctype html><meta charset="utf-8"><title>Estudio de apertura</title><style>body{font:16px Arial;max-width:1200px;margin:30px auto;padding:15px}table{border-collapse:collapse;width:100%}td,th{padding:9px;border:1px solid #aaa;text-align:right}td:first-child{text-align:left}</style><h1>Aplicacion de ruptura de apertura con actividad elevada</h1><p>'+result['at']+'</p><p>Referencia por primera senal diaria en diez companias;87sesiones ya examinadas. Objetivo/stop del subyacente +0.25/-0.25% en30min. No rentabilidad de opciones. Coste hipotetico4bp de ida y vuelta; media en %.</p><table><tr>'+''.join('<th>'+v+'</th>' for v in ('Variante/desempate','Fechas','Completos','Desconocidos','Objetivo','Stop','Ambiguo','Ninguno','Media neta hipotetica'))+'</tr>'+''.join(rows)+'</table><h2>Limites</h2><ul>'+''.join('<li>'+html.escape(v)+'</li>' for v in result['limitations'])+'</ul>'
    (out/'REPORT.html').write_text(page,encoding='utf-8')
    (out/'provenance.json').write_text(json.dumps(dict(protocol=protocol_hash,script=sha256(Path(__file__).read_bytes()).hexdigest(),source_manifest=provenance['manifest']),indent=2),encoding='utf-8')
    print(json.dumps(dict(at=result['at'],events=len(events),selected_policies={k:v['first_daily'] for k,v in universes['SELECTED']['policies'].items()},temporal=universes['SELECTED']['temporal_choice'])),flush=True)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous',type=Path,default=Path('exports/trade_review/2026-12-07_complementary_entries'))
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--symbols',required=True)
    args=parser.parse_args()
    if sys.platform=='win32':
        import ctypes
        from ctypes import wintypes as w
        kernel=ctypes.WinDLL('kernel32',use_last_error=True);kernel.GetCurrentProcess.restype=w.HANDLE
        kernel.SetPriorityClass.argtypes=[w.HANDLE,w.DWORD]
        if not kernel.SetPriorityClass(kernel.GetCurrentProcess(),0x4000):raise OSError('RESEARCH_LOW_PRIORITY_REQUIRED')
    run(args.previous,args.out,tuple(args.symbols.split(',')))
