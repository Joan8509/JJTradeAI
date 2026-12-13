"""Offline captured-BBV bandwidth study. No live interfaces or trading authority.

Features are frozen signal-time values. Outcomes start at the NEXT full minute's
open, which is a delayed underlying reference, never an option fill or return.
"""
from collections import Counter,defaultdict
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from statistics import median
from hashlib import sha256
import argparse,json,math,html,random

ET=ZoneInfo('America/New_York')
VERSION='v9_primera_estrategia_completa_30s'
WIDTHS=(0,.5,.75,1,1.25,1.5,2)
EXPANSIONS=(3,4,5,7.5,10)
HORIZONS=(1,3,5,15)
RACES=((.1,.1),(.25,.25))
PROTOCOL=dict(version=1,signal_version=VERSION,widths_pct_middle=WIDTHS,minimum_each_band_expansion_pct=EXPANSIONS,
    horizons_minutes=HORIZONS,underlying_races_pct=RACES,entry_reference='NEXT_FULL_MINUTE_OPEN',
    split='EARLIER70_LATER30_DATES',selection=dict(minimum_train_complete=30,minimum_train_dates=5,minimum_retained_fraction=.35,
    objective='TARGET_FIRST_RATE_PLUS025_MINUS025_15M',tie='LESS_RESTRICTIVE_THRESHOLD'),
    note='Exploratory temporal sensitivity on previously examined history; no independent validation or option return.')

def stamp(value):
    t=datetime.fromisoformat(value.replace('Z','+00:00'))
    if t.tzinfo is None:raise ValueError('NAIVE_TIME')
    return t

def feature(event):
    if event.get('version')!=VERSION:raise ValueError('OLD_SIGNAL_VERSION')
    if event.get('source_kind')!='TRADE':raise ValueError('NOT_TRADE')
    first=stamp(event['first_strategy_at']);candle=stamp(event['candle']);local=candle.astimezone(ET)
    if not candle<=first<candle+timedelta(minutes=15):raise ValueError('SIGNAL_OUTSIDE_CANDLE')
    if not (local.weekday()<5 and (local.hour,local.minute)>=(9,30) and local.hour<16):raise ValueError('NOT_REGULAR')
    b=event['band_expansion'];u,l,pu,pl=(float(b[k]) for k in ('upper','lower','previous_upper','previous_lower'))
    price=float(event['price']);opening=float(event['opening']);width=u-l;prior=pu-pl;middle=(u+l)/2
    if not all(math.isfinite(v) for v in (u,l,pu,pl,price,opening)) or width<=0 or prior<=0 or middle<=0 or price<=0:raise ValueError('INVALID_GEOMETRY')
    if not pl<=opening<=pu:raise ValueError('OPENING_NOT_INSIDE_PRIOR_BANDS')
    side=event['side'];sign=1 if side=='SUPERIOR' else -1 if side=='INFERIOR' else 0
    distance=price-u if sign>0 else l-price
    if not sign or distance<=0:raise ValueError('NO_OUTWARD_EXPOSURE')
    up=100*(u-pu)/prior;down=100*(pl-l)/prior;expansion=min(up,down)
    if expansion+1e-9<3:raise ValueError('EXPANSION_BELOW_BASELINE')
    exempt=local.hour==9 and local.minute in (30,45);exposure=100*distance/width
    if not exempt and exposure<.75:raise ValueError('REAL_EXPOSURE_FILTER')
    return dict(symbol=event['symbol'],side=side,sign=sign,candle=candle.isoformat(),first_at=first.isoformat(),
        day=local.date().isoformat(),opening_exempt=exempt,width_usd=width,width_pct=100*width/middle,
        expansion_pct=expansion,width_growth_pct=100*(width/prior-1),exposure_pct=exposure,
        signal_price=price,next_minute=int(first.timestamp())//60*60+60)

def race(rows,sign,reference,target,stop):
    for i,r in enumerate(rows):
        opening=100*sign*(r[0]/reference-1)
        if opening>=target:return dict(state='TARGET_FIRST',minute=i+1)
        if opening<=-stop:return dict(state='STOP_FIRST',minute=i+1)
        favorable=100*sign*((r[1] if sign>0 else r[2])/reference-1)
        adverse=100*sign*((r[2] if sign>0 else r[1])/reference-1)
        hit=favorable>=target;lost=adverse<=-stop
        if hit and lost:return dict(state='AMBIGUOUS',minute=i+1)
        if hit:return dict(state='TARGET_FIRST',minute=i+1)
        if lost:return dict(state='STOP_FIRST',minute=i+1)
    return dict(state='NO_TOUCH',minute=None)

def path(minutes,event,length,close,frozen):
    start=event['next_minute'];end=start+length*60
    if end>close:return dict(available=False,reason='SESSION_END')
    if end>frozen:return dict(available=False,reason='NOT_YET_COMPLETE')
    rows=[minutes.get(start+60*i) for i in range(length)]
    if any(r is None for r in rows):return dict(available=False,reason='MISSING_MINUTE')
    reference=rows[0][0];sign=event['sign']
    excursions=[100*sign*(p/reference-1) for r in rows for p in (r[1],r[2])]
    return dict(available=True,reference=reference,reference_is_fill=False,
        delay_seconds=start-stamp(event['first_at']).timestamp(),mfe_pct=max(0,max(excursions)),mae_pct=max(0,-min(excursions)),
        close_pct=100*sign*(rows[-1][3]/reference-1),
        races={f'{t}/{s}':race(rows,sign,reference,t,s) for t,s in RACES})

def summarize(events,horizon=15,race_key='0.25/0.25'):
    complete=[e for e in events if e['future'][str(horizon)]['available']]
    counts=Counter(e['future'][str(horizon)]['races'][race_key]['state'] for e in complete);n=len(complete)
    return dict(signals=len(events),complete=n,unknown=len(events)-n,dates=len({e['day'] for e in complete}),outcomes=dict(counts),
        target_first_pct=100*counts['TARGET_FIRST']/n if n else None,
        median_mfe_pct=median(e['future'][str(horizon)]['mfe_pct'] for e in complete) if n else None,
        median_mae_pct=median(e['future'][str(horizon)]['mae_pct'] for e in complete) if n else None)

def qualifying(events,kind,minimum):
    return [e for e in events if e['width_pct' if kind=='WIDTH' else 'expansion_pct']>=minimum]

def day_interval(events,minimum,iterations=600):
    """Resample dates, keeping same-day correlated signals together."""
    days=sorted({e['day'] for e in events});rng=random.Random(20261211);rates=[];differences=[]
    groups={d:[e for e in events if e['day']==d] for d in days}
    if len(days)<2:return dict(days=len(days),interval95=None,difference_vs_baseline95=None)
    for _ in range(iterations):
        sample=[e for __ in days for e in groups[rng.choice(days)]]
        base=summarize(sample);selected=summarize(qualifying(sample,'WIDTH',minimum))
        if selected['complete'] and base['complete']:
            rates.append(selected['target_first_pct']);differences.append(selected['target_first_pct']-base['target_first_pct'])
    def interval(values):
        values.sort();return [values[int(.025*len(values))],values[min(len(values)-1,int(.975*len(values)))]] if values else None
    return dict(days=len(days),draws=len(rates),interval95=interval(rates),difference_vs_baseline95=interval(differences))

def study(raw):
    frozen=stamp(raw['frozen_at']).timestamp();sessions={r['session_date']:stamp(r['closes_at']).timestamp() for r in raw['sessions']}
    bars={};bad_bars=Counter()
    for symbol,rows in raw['bars'].items():
        values={}
        for r in rows:
            try:
                t=int(stamp(r['timestamp']).timestamp());o,h,l,c=(float(r[k]) for k in ('open','high','low','close'))
                if t%60 or not all(math.isfinite(v) and v>0 for v in (o,h,l,c)) or not l<=min(o,c)<=max(o,c)<=h or t+60>frozen:raise ValueError
                if t in values:raise ValueError
                values[t]=(o,h,l,c)
            except (ValueError,KeyError,TypeError):bad_bars[symbol]+=1
        bars[symbol]=values
    rejected=Counter();unique={}
    for original in raw['events']:
        try:
            e=feature(original)
            if stamp(e['first_at']).timestamp()>frozen:raise ValueError('FUTURE_SIGNAL')
        except (ValueError,KeyError,TypeError) as error:rejected[str(error)]+=1;continue
        identity=(e['symbol'],e['candle'],e['side'])
        if identity not in unique or e['first_at']<unique[identity]['first_at']:unique[identity]=e
    events=sorted(unique.values(),key=lambda e:(e['first_at'],e['symbol']))
    for e in events:
        close=sessions.get(e['day'])
        e['future']={str(h):path(bars.get(e['symbol'],{}),e,h,close,frozen) if close else dict(available=False,reason='NO_SESSION') for h in HORIZONS}
    days=sorted({e['day'] for e in events});cut=max(1,int(len(days)*.7));train_days=set(days[:cut])
    for e in events:e['partition']='EARLIER' if e['day'] in train_days else 'LATER'
    train=[e for e in events if e['partition']=='EARLIER'];test=[e for e in events if e['partition']=='LATER']
    comparisons={}
    for kind,thresholds in (('WIDTH',WIDTHS),('EXPANSION',EXPANSIONS)):
        table=[];baseline=summarize(train)
        for minimum in thresholds:
            selected=qualifying(events,kind,minimum);kept_ids={id(e) for e in selected}
            kept=summarize(selected);discarded=summarize([e for e in events if id(e) not in kept_ids])
            tr=summarize(qualifying(train,kind,minimum));te=summarize(qualifying(test,kind,minimum))
            eligible=tr['complete']>=30 and tr['dates']>=5 and tr['complete']>=.35*baseline['complete']
            table.append(dict(minimum=minimum,all=kept,earlier=tr,later=te,discarded=discarded,eligible_for_train_selection=eligible,
                fast5m=summarize(selected,5,'0.1/0.1')))
        choices=[r for r in table if r['eligible_for_train_selection']]
        winner=max(choices,key=lambda r:(r['earlier']['target_first_pct'],-r['minimum'])) if choices else None
        comparisons[kind]=dict(rows=table,training_selected_minimum=winner['minimum'] if winner else None)
    bins=[]
    edges=(0,.5,.75,1,1.25,1.5,2,float('inf'))
    for low,high in zip(edges,edges[1:]):
        selected=[e for e in events if low<=e['width_pct']<high]
        bins.append(dict(low=low,high=high if math.isfinite(high) else None,stats=summarize(selected)))
    sensitivities={}
    for minimum in (.75,1):
        within={s:dict(below=summarize([e for e in events if e['symbol']==s and e['width_pct']<minimum]),
            above=summarize([e for e in events if e['symbol']==s and e['width_pct']>=minimum])) for s in raw['symbols']}
        parts={name:dict(base=summarize([e for e in events if e['opening_exempt']==flag]),
            selected=summarize([e for e in events if e['opening_exempt']==flag and e['width_pct']>=minimum]))
            for name,flag in (('FIRST_TWO_CANDLES',True),('LATER',False))}
        sensitivities[str(minimum)]=dict(by_symbol=within,by_session_part=parts,date_cluster=day_interval(events,minimum))
    return dict(protocol=PROTOCOL,events=events,days=days,split_day=days[cut] if cut<len(days) else None,
        rejected=dict(rejected),invalid_bars=dict(bad_bars),baseline=summarize(events),earlier=summarize(train),later=summarize(test),
        baseline_fast5m=summarize(events,5,'0.1/0.1'),width_bins=bins,comparisons=comparisons,sensitivities=sensitivities,
        by_symbol={s:summarize([e for e in events if e['symbol']==s]) for s in raw['symbols']},
        by_session_part={name:summarize([e for e in events if e['opening_exempt']==flag]) for name,flag in (('FIRST_TWO_CANDLES',True),('LATER',False))},
        limits=['CAPTURED_SIGNALS_NOT_ALL_POSSIBLE_HISTORICAL_SETUPS','HISTORICAL_DEPLOYMENTS_AND_DATA_COVERAGE_VARY',
            'NEXT_MINUTE_REFERENCE_EXCLUDES_SIGNAL_MINUTE_AND_DELAYS_UP_TO_60S','NO_OPTION_PLUS10_PROBABILITY_OR_HYPOTHETICAL_FILL',
            'SAME_BAR_DOUBLE_HITS_ARE_AMBIGUOUS','CORRELATED_SIGNALS_AND_SYMBOL_MIX','EXPLORATORY_PREVIOUSLY_EXAMINED_HISTORY',
            'EXPANSION_FILTERS_DESCRIBE_FIRST3PCT_SIGNAL_NOT_DELAYED_FIRST4OR5PCT_ENTRY',
            'WIDTH_FILTER_IS_ON_FIRST_SIGNAL_NOT_WAITING_FOR_LATER_WIDTH',
            'NO_THRESHOLD_AUTOMATICALLY_ENABLED'])

def report_html(result):
    def pct(v):return '—' if v is None else f'{v:.1f}%'
    body=['<!doctype html><html lang="es"><meta charset="utf-8"><title>Playback de apertura Bollinger</title>',
        '<style>body{font:16px system-ui;max-width:1050px;margin:40px auto;padding:0 20px;color:#17263c}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{padding:10px;border:1px solid #ccd5e0;text-align:right}th:first-child,td:first-child{text-align:left}p{line-height:1.6}.note{background:#fff2ce;padding:18px}</style>',
        '<h1>Playback: separación y apertura de Bollinger</h1>',
        '<p class="note">Investigación. No cambia compras ni filtros. Los resultados son movimiento de la acción desde la apertura del minuto siguiente; no son ganancias de contratos.</p>',
        f'<p>Fechas: {html.escape(str(result["days"]))}. División temporal: {result["split_day"]}. Señales válidas: {len(result["events"])}.</p>',
        '<p>Comparación principal: +0.25% de la acción antes de −0.25%, en 15 minutos. Doble toque dentro de una vela queda ambiguo. Los huecos quedan desconocidos.</p>']
    for kind,title in (('WIDTH','Separación entre bandas (% de la media)'),('EXPANSION','Apertura mínima de cada banda (% del ancho anterior)')):
        body+=['<h2>'+title+'</h2>','<table><tr><th>Mínimo</th><th>Casos completos</th><th>Objetivo antes: todas</th><th>Antes</th><th>Después</th><th>Buenos descartados</th></tr>']
        for r in result['comparisons'][kind]['rows']:
            body.append(f'<tr><td>{r["minimum"]}%</td><td>{r["all"]["complete"]}</td><td>{pct(r["all"]["target_first_pct"])}</td><td>{pct(r["earlier"]["target_first_pct"])} (n={r["earlier"]["complete"]})</td><td>{pct(r["later"]["target_first_pct"])} (n={r["later"]["complete"]})</td><td>{r["discarded"]["outcomes"].get("TARGET_FIRST",0)}</td></tr>')
        body.append('</table>')
    body.append('<h2>Comprobación dentro de cada compañía: separación mínima 1%</h2><table><tr><th>Compañía</th><th>Debajo de 1%</th><th>Desde 1%</th></tr>')
    for symbol,groups in result['sensitivities']['1']['by_symbol'].items():
        body.append(f'<tr><td>{html.escape(symbol)}</td><td>{pct(groups["below"]["target_first_pct"])} (n={groups["below"]["complete"]})</td><td>{pct(groups["above"]["target_first_pct"])} (n={groups["above"]["complete"]})</td></tr>')
    body.append('</table><p>Las comparaciones de 4% y 5% describen el primer aviso al 3%; no reproducen esperar hasta el primer cruce de 4% o 5%. Faltan ticks para esa trayectoria. El mínimo de separación también se aplica a la primera señal: este estudio no simula esperar a que alcance el mínimo después.</p>')
    body.append('<h2>Variación por fecha</h2><p>Intervalos descriptivos por remuestreo de días completos; no prueba de rentabilidad ni validación independiente.</p><pre>'+html.escape(json.dumps({k:v['date_cluster'] for k,v in result['sensitivities'].items()},indent=2))+'</pre>')
    body.append('<h2>Límites</h2><ul>'+''.join('<li>'+html.escape(s)+'</li>' for s in result['limits'])+'</ul></html>')
    return '\n'.join(body)

def main():
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    frozen=args.input.read_bytes();result=study(json.loads(frozen));result['source_sha256']=sha256(frozen).hexdigest()
    result['script_sha256']=sha256(Path(__file__).read_bytes()).hexdigest();args.out.mkdir(parents=True,exist_ok=True)
    (args.out/'analysis.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (args.out/'playback.html').write_text(report_html(result),encoding='utf-8')
    print(json.dumps(dict(events=len(result['events']),baseline=result['baseline'],split_day=result['split_day'],
        widths=[dict(minimum=r['minimum'],complete=r['all']['complete'],all_pct=r['all']['target_first_pct'],
            earlier_pct=r['earlier']['target_first_pct'],later_pct=r['later']['target_first_pct'],later_n=r['later']['complete'],
            discarded_good=r['discarded']['outcomes'].get('TARGET_FIRST',0)) for r in result['comparisons']['WIDTH']['rows']],
        sensitivity=result['sensitivities'])))

if __name__=='__main__':main()
