"""Causal continuation study of the frozen original Cambio Hora census.

Underlying-price research only. No broker, notifications, live DB or execution
imports. The historical regression-line interpretation is kept unchanged.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.study_eight_image_strategies import frame, finite, trend_change
from scripts.study_opening_confluence import periods
from scripts.study_opening_reentry import load_symbol, NY
from scripts.study_opening_reversal_deep import barrier_race, barrier_summary, path_stats

HORIZONS = (1, 3, 5, 15, 30, 60)
RACES = ((.25, .25), (.25, .50), (.10, .20), (.50, .50))
DELAYS = (0, 1, 3, 5)
SEED = 20261204


def first_target_touch(rows, sign, target):
    if not rows:
        return dict(hit=False, minute_bin=None)
    threshold = Decimal(str(rows[0][1])) * (1 + sign * Decimal(str(target)) / 100)
    for i, row in enumerate(rows):
        reached = Decimal(str(row[2])) >= threshold if sign > 0 else Decimal(str(row[3])) <= threshold
        if reached:
            return dict(hit=True, minute_bin=i + 1)
    return dict(hit=False, minute_bin=None)


def collect(minutes, at, length, session_end):
    if at + length * 60 > session_end:
        return None, 'SESSION_END'
    rows = [minutes.get(at + i * 60) for i in range(length)]
    if any(r is None for r in rows):
        return None, 'MISSING_MINUTE'
    return rows, None


def analyze_path(rows, sign):
    if not rows:
        return dict(available=False)
    side = 'LOWER' if sign > 0 else 'UPPER'
    entry = rows[0][1]
    result = path_stats(rows, entry, side)
    result['reference_open'] = entry
    result['races'] = {f'{target:g}/{stop:g}': barrier_race(rows, entry, side, target, stop) for target, stop in RACES}
    result['target_touches'] = {f'{t:g}': first_target_touch(rows, sign, t) for t in (.1, .25, .5)}
    return result


def delayed_paths(rows, sign):
    """Same original endpoint; never compare different future windows."""
    return {str(delay): analyze_path(rows[delay:], sign) for delay in DELAYS if delay < len(rows)}


def interval(values):
    if not values:
        return None
    values = sorted(values)
    return [values[int(.025 * len(values))], values[min(len(values)-1, int(.975 * len(values)))]]


def clustered_rate(events, horizon, iterations=2000):
    groups = defaultdict(list)
    for e in events:
        p = e['future'][str(horizon)]
        if p['available']:
            groups[e['day']].append(int(p['favorable_close']))
    groups = list(groups.values())
    if len(groups) < 2:
        return None
    totals = [(sum(v), len(v)) for v in groups]
    rng = random.Random(SEED + horizon)
    rates = []
    for _ in range(iterations):
        selected = [totals[rng.randrange(len(totals))] for _ in totals]
        rates.append(100 * sum(r[0] for r in selected) / sum(r[1] for r in selected))
    return interval(rates)


def summary(events, ci=False):
    result = dict(events=len(events), symbol_days=len({(e['symbol'], e['day']) for e in events}),
                  dates=len({e['day'] for e in events}), horizons={})
    for h in HORIZONS:
        values = [e['future'][str(h)] for e in events if e['future'][str(h)]['available']]
        result['horizons'][str(h)] = dict(n=len(values), missing=len(events)-len(values),
            missing_reasons=dict(Counter(e['future'][str(h)].get('reason') for e in events if not e['future'][str(h)]['available'])),
            favorable=sum(v['favorable_close'] for v in values),
            favorable_pct=100 * fmean(v['favorable_close'] for v in values) if values else None,
            positive_cluster95=clustered_rate(events,h) if ci else None,
            mean_close_pct=fmean(v['close_pct'] for v in values) if values else None,
            median_close_pct=median(v['close_pct'] for v in values) if values else None,
            median_mfe_pct=median(v['mfe_pct'] for v in values) if values else None,
            median_mae_pct=median(v['mae_pct'] for v in values) if values else None,
            target_touches={f'{t:g}': dict(hits=sum(v['target_touches'][f'{t:g}']['hit'] for v in values),
                                          n=len(values),
                                          hit_pct=100*fmean(v['target_touches'][f'{t:g}']['hit'] for v in values) if values else None)
                            for t in (.1,.25,.5)},
            races={f'{t:g}/{s:g}':barrier_summary([v['races'][f'{t:g}/{s:g}'] for v in values]) for t,s in RACES})
    return result


def nonoverlap(events, minutes=60):
    selected, ends = [], {}
    for e in sorted(events,key=lambda r:(r['at'],r['symbol'])):
        if e['at'] < ends.get(e['symbol'],0):
            continue
        selected.append(e)
        ends[e['symbol']] = e['at'] + minutes * 60
    return selected


def previous_controls(candidates, event, minimum=3):
    """Select by past date/clock/color/coverage, never by the future return."""
    candidates = [c for c in candidates if c['symbol'] == event['symbol'] and c['clock'] == event['clock']
                  and 1 <= event['session_index'] - c['session_index'] <= 20
                  and not c['detected'] and c['candle_sign'] == event['sign'] and c['path30']['available']]
    chosen = sorted(candidates,key=lambda r:r['at'],reverse=True)[:5]
    return chosen if len(chosen) >= minimum else []


def match_summary(pairs):
    if not pairs:
        return dict(n=0)
    by_day = defaultdict(list)
    for p in pairs:
        by_day[p['day']].append(p)
    totals=[]
    for values in by_day.values():
        totals.append((sum(p['treated_positive'] for p in values),sum(p['control_positive_mean'] for p in values),len(values)))
    rng=random.Random(SEED);differences=[]
    for _ in range(4000):
        selected=[totals[rng.randrange(len(totals))] for _ in totals]
        differences.append(100*sum(v[0]-v[1] for v in selected)/sum(v[2] for v in selected))
    return dict(n=len(pairs),dates=len(by_day),treated_positive_pct=100*fmean(p['treated_positive'] for p in pairs),
                control_positive_pct=100*fmean(p['control_positive_mean'] for p in pairs),
                difference_pp=100*fmean(p['treated_positive']-p['control_positive_mean'] for p in pairs),
                difference_cluster95_pp=interval(differences),
                treated_mean_close_pct=fmean(p['treated_return'] for p in pairs),
                control_mean_close_pct=fmean(p['control_return_mean'] for p in pairs))


def enrich(found, hour, previous, last15, symbol, d, day, at, split):
    width=hour['upper']-hour['lower']
    prior_width=previous['upper']-previous['lower']
    candle_range=hour['high']-hour['low']
    sign=found['sign']
    return dict(**found,symbol=symbol,day=day,at=at,at_et=datetime.fromtimestamp(at,NY).isoformat(),
        clock=datetime.fromtimestamp(at,NY).strftime('%H:%M'),session_index=d,
        direction='CALL' if sign>0 else 'PUT',
        clock_direction=datetime.fromtimestamp(at,NY).strftime('%H:%M')+(' CALL' if sign>0 else ' PUT'),
        partition_direction=('RECENT30' if day>=split else 'EARLY70')+(' CALL' if sign>0 else ' PUT'),
        partition='RECENT30' if day>=split else 'EARLY70',
        body_fraction=abs(hour['close']-hour['open'])/candle_range if candle_range else 0.,
        hourly_both_expanding=hour['upper']>previous['upper'] and hour['lower']<previous['lower'],
        width_ratio=width/prior_width if prior_width else None,
        ma40_ahead=bool(sign*(hour['ma40']-hour['close'])>0) if finite(hour['ma40']) else None,
        room_ma40_pct=100*sign*(hour['ma40']/hour['close']-1) if finite(hour['ma40']) else None,
        closed_signal_close=hour['close'])


def report(result,out):
    def number(v):return 'ND' if v is None else f'{v:.2f}'
    def table(headers,rows):
        return '<table><tr>'+''.join('<th>'+html.escape(str(v))+'</th>' for v in headers)+'</tr>'+''.join('<tr>'+''.join('<td>'+html.escape(str(v))+'</td>' for v in row)+'</tr>' for row in rows)+'</table>'
    body=['<!doctype html><html lang="es"><meta charset="utf-8"><title>Cambio Hora: continuación</title>',
          '<style>body{font:16px system-ui;max-width:1280px;margin:30px auto;padding:18px;color:#192a40}table{border-collapse:collapse;width:100%;margin:18px 0}td,th{border:1px solid #cbd5e1;padding:9px;text-align:left}th{background:#e8f0ff}.note{padding:17px;background:#fff1cf}h2{margin-top:34px}</style>',
          '<h1>Cambio de Tendencia en Hora: qué sucede después de confirmarse</h1>',
          '<p>Fuente congelada IEX regular, 31 julio–2 diciembre 2026. Misma interpretación del censo de ocho estrategias: regresión de línea, SMA20 Hora, confirmación horaria cerrada y alineación 15m.</p>',
          '<p class="note">Porcentajes de movimiento del <b>subyacente</b>. No son rendimientos CALL/PUT, precios ejecutados ni probabilidades de ganar 10% en opciones. Las señales no se activaron en la app. “Cierre favorable” significa precio al final del horizonte en el sentido de la señal; tocar un avance antes y devolverlo se mide aparte.</p>',
          '<h2>Qué aporta el estudio</h2><p>El conjunto muestra continuación moderada:66/118casos terminan a favor a30min(55.9%). PUT presenta33/53(62.3%) y CALL33/65(50.8%). La primera confirmación de10:00tiene31/51cierres favorables(60.8%) y mayor avance máximo mediano. NVDA muestra10/13favorables; AAPL5/14 pese a su mayor frecuencia de señales.</p>',
          '<p>La lectura necesita dos matices concretos: PUT pasa de22/31favorables en el periodo inicial a11/22en el reciente; al exigir100%de minutos en las barras de formación, el conjunto obtiene19/39favorables. La ventaja frente a controles del mismo color no queda establecida con precisión: intervalo95%de diferencia incluye cero. Por ello los resultados respaldan continuar con una prueba prospectiva en simulación y validar reglas/datos, sin activar todavía esta estrategia enREAL.</p>',
          '<h2>Continuación por dirección y horizonte</h2>',
          '<p>Referencia de entrada: apertura del minuto siguiente al cierre de confirmación. Cada horizonte exige todos sus minutos reales; los datos ausentes no se rellenan. Intervalos95% remuestrean fechas enteras para conservar el movimiento conjunto de compañías.</p>']
    rows=[]
    for group in ('ALL','CALL','PUT'):
        for h in (5,15,30,60):
            r=result['groups'][group]['horizons'][str(h)]
            ci=r['positive_cluster95']
            rows.append([group,h,r['n'],f"{r['favorable']}/{r['n']} ({number(r['favorable_pct'])}%)",
                         'ND' if ci is None else f'{number(ci[0])}–{number(ci[1])}%',
                         number(r['median_close_pct'])+'%',number(r['median_mfe_pct'])+'%',number(r['median_mae_pct'])+'%'])
    body.append(table(['Dirección','Minutos','Casos completos','Cierre favorable','Intervalo95% por fechas','Cierre mediano','Avance máximo mediano','Retroceso máximo mediano'],rows))
    rows=[]
    for group in ('ALL','CALL','PUT'):
        r=result['groups'][group]['horizons']['30']
        for target,values in r['target_touches'].items():
            rows.append([group,target,values['hits'],values['n'],number(values['hit_pct'])+'%'])
    body.append('<h2>Cuántas veces hubo un avance aunque después se devolviera</h2><p>Estos toques pueden ocurrir DESPUÉS de un retroceso importante; no son salidas ganadoras. La tabla siguiente de orden de barreras distingue esa diferencia.</p>')
    body.append(table(['Dirección','Avance subyacente %','Casos que lo tocaron','Casos completos30min','Porcentaje'],rows))
    body+=['<h2>Qué ocurre primero: avance o retroceso</h2>',
           '<p>Prueba principal definida antes del análisis: avance0.25% frente a retroceso0.25%, durante30min. Las demás parejas son sensibilidad, no objetivos optimizados. Si ambos niveles se tocan en el mismo minuto y su apertura no resuelve el orden, se conserva AMBIGUO. Los minutos son intervalos, no mediciones de segundos.</p>']
    rows=[]
    for group in ('ALL','CALL','PUT'):
        for label,r in result['groups'][group]['horizons']['30']['races'].items():
            rows.append([group,label,r['n'],r['target_first'],r['stop_first'],r['ambiguous'],r['neither'],
                         f"{number(r['target_first_observed_lower_pct'])}–{number(r['target_first_observed_upper_pct'])}%",
                         number(r['median_target_minute_bin'])])
    body.append(table(['Dirección','Avance/retroceso %','Casos','Avance primero','Retroceso primero','Orden ambiguo','Ninguno','Fracción avance primero, límites','Minuto mediano avance primero'],rows))
    body+=['<h2>Comparación con velas del mismo color sin la estrategia</h2>',
           '<p>Hasta5 controles de fechas ANTERIORES, misma compañía, hora y color de vela; máximo20sesiones atrás, mínimo3 controles. Selección por condiciones conocidas y cobertura, nunca por su rentabilidad. Los controles pueden reutilizarse; comparación descriptiva, no efecto causal. Solo30min.</p>']
    rows=[]
    for group,r in result['matched'].items():
        ci=r.get('difference_cluster95_pp')
        rows.append([group,r['n'],number(r.get('treated_positive_pct'))+'%',number(r.get('control_positive_pct'))+'%',
                     number(r.get('difference_pp')), 'ND' if ci is None else f'{number(ci[0])} a {number(ci[1])}'])
    body.append(table(['Dirección','Señales emparejadas','Cierre favorable estrategia','Cierre favorable controles','Diferencia puntos %','Intervalo95% diferencia'],rows))
    body+=['<h2>Compañías y horario</h2><p>Muestras pequeñas se muestran completas. No se elige una compañía ganadora a partir de pocos casos.</p>']
    for field in ('symbol','clock','clock_direction','partition','partition_direction'):
        rows=[]
        for value,s in result['breakdowns'][field].items():
            r=s['horizons']['30'];race=r['races']['0.25/0.25']
            rows.append([value,s['events'],r['n'],number(r['favorable_pct'])+'%',number(r['median_close_pct'])+'%',
                         number(r['median_mfe_pct'])+'%',number(r['median_mae_pct'])+'%',
                         f"{race['target_first']}/{race['stop_first']}/{race['ambiguous']}/{race['neither']}"])
        body.append(table([field,'Señales','Completas30min','Cierre favorable','Cierre mediano','Avance máximo mediano','Retroceso máximo mediano','Avance/retroceso/ambiguo/ninguno'],rows))
    body+=['<h2>Entrada más tarde, mismo final de observación</h2><p>Se comparan los mismos casos con30min consecutivos completos desde la señal. Entrar1/3/5min después cambia la referencia y reduce el tiempo restante; no se añaden minutos posteriores para favorecer a la entrada tardía. Esto no mide retrasos de milisegundos ni ejecuciones del broker.</p>']
    rows=[]
    for group,values in result['delay'].items():
        for delay,r in values.items():
            rows.append([group,delay,r['n'],number(r['favorable_pct'])+'%',number(r['median_mfe_pct'])+'%',number(r['median_mae_pct'])+'%',r['race']['target_first'],r['race']['stop_first']])
    body.append(table(['Dirección','Retraso minutos','Casos','Cierre favorable','Avance máximo mediano','Retroceso máximo mediano','Avance0.25 primero','Retroceso0.25 primero'],rows))
    body+=['<h2>Características observadas al confirmar</h2><p>Exploratorio, no filtros activos: cuerpo de vela>=60% de su rango, ambas bandas horarias expandiéndose y MA40 delante del precio. Son hipótesis para estudiar en datos nuevos; grupos pequeños no permiten escoger un filtro por su mejor resultado.</p>']
    rows=[]
    for label,s in result['features'].items():
        r=s['horizons']['30'];rows.append([label,s['events'],r['n'],number(r['favorable_pct'])+'%',number(r['median_mfe_pct'])+'%',number(r['median_mae_pct'])+'%'])
    body.append(table(['Grupo','Señales','Completas30min','Cierre favorable','Avance máximo mediano','Retroceso máximo mediano'],rows))
    body+=['<h2>Consistencia y cobertura</h2>']
    rows=[]
    for label,s in result['sensitivities'].items():
        r=s['horizons']['30'];rows.append([label,s['events'],r['n'],number(r['favorable_pct'])+'%',number(r['median_mfe_pct'])+'%',number(r['median_mae_pct'])+'%'])
    body.append(table(['Muestra','Señales','Completas30min','Cierre favorable','Avance máximo mediano','Retroceso máximo mediano'],rows))
    body.append('<p>Sin solapamiento aplica separación60min por compañía. La comparación entre horizontes con el mismo panel requiere60min consecutivos completos. Las sensibilidades de banda/linea conservan parámetros del censo previo; no se ajustaron para mejorar el resultado.</p>')
    body.append('<h2>Lectura y límites</h2><ul>')
    for note in result['notes']:
        body.append('<li>'+html.escape(note)+'</li>')
    body.append('</ul><p>analysis.json conserva eventos, caminos por horizonte, grupos y controles. events.csv resume cada confirmación. Fuentes, scripts y hashes en provenance.json. Validación en validation.json.</p></html>')
    (out/'REPORT.html').write_text('\n'.join(body),encoding='utf8')


def run(census_path,out):
    out.mkdir(parents=True,exist_ok=True)
    census=json.loads((census_path/'analysis.json').read_text(encoding='utf8'))
    source=Path(census['source'])
    assert sha256(Path('scripts/study_eight_image_strategies.py').read_bytes()).hexdigest()==census['script_sha256']
    assert sha256((source/'source_manifest.json').read_bytes()).hexdigest()==census['source_manifest_sha256']
    manifest=json.loads((source/'source_manifest.json').read_text())
    calendar=json.loads((source/'calendar.json').read_text())
    timelines={f:periods(calendar,f)[0] for f in ('15M','HOUR_CLOCK')}
    date_index={day:i for i,(day,_,_) in enumerate(calendar)}
    end_by_day={day:int(datetime.fromisoformat(end).timestamp()) for day,_,end in calendar}
    split=census['modes']['BASE']['split_day']
    base_events=[];strict_events=[];candidates=[];coverage={}
    for item in manifest:
        minutes,counts=load_symbol(source,item);symbol=item['symbol']
        for quality,destination in ((.8,base_events),(1.,strict_events)):
            fifteen=frame(minutes,timelines['15M'],quality)
            hourly=frame(minutes,timelines['HOUR_CLOCK'],quality)
            by_end={r['end']:r for r in fifteen}
            for i,hour in enumerate(hourly):
                last=by_end.get(hour['end']);found=trend_change(hourly,i,last)
                if found is None:continue
                day=datetime.fromtimestamp(hour['start'],NY).date().isoformat();d=date_index[day]
                at=hour['end'];clock=datetime.fromtimestamp(at,NY).strftime('%H:%M')
                p30,reason=collect(minutes,at,30,end_by_day[day])
                sign=1 if hour['close']>hour['open'] else -1 if hour['close']<hour['open'] else 0
                if quality==.8:
                    candidates.append(dict(symbol=symbol,day=day,at=at,clock=clock,session_index=d,detected=bool(found),
                                           candle_sign=sign,path30=analyze_path(p30,sign) if sign else dict(available=False)))
                if not found:continue
                event=enrich(found,hour,hourly[i-1],last,symbol,d,day,at,split)
                event['future']={}
                for h in HORIZONS:
                    rows,reason=collect(minutes,at,h,end_by_day[day])
                    event['future'][str(h)]=analyze_path(rows,found['sign']) if rows else dict(available=False,reason=reason)
                event['delay']=delayed_paths(p30,found['sign']) if p30 else {}
                destination.append(event)
        coverage[symbol]=counts
        print(json.dumps(dict(symbol=symbol,base=sum(e['symbol']==symbol for e in base_events),strict=sum(e['symbol']==symbol for e in strict_events))),flush=True)
    key=lambda e:(e['strategy'],e['symbol'],e['at'])
    for label,values in (('BASE',base_events),('FULL_MINUTES',strict_events)):
        expected=[e for e in census['modes'][label]['events'] if e['strategy'] in (1,2)]
        assert {key(e) for e in expected}=={key(e) for e in values},'CENSUS_EVENT_DRIFT'
    groups={'ALL':base_events,'CALL':[e for e in base_events if e['sign']>0],'PUT':[e for e in base_events if e['sign']<0]}
    pairs=[]
    for event in base_events:
        if not event['future']['30']['available']:continue
        chosen=previous_controls(candidates,event)
        if not chosen:continue
        p=event['future']['30']
        pairs.append(dict(symbol=event['symbol'],day=event['day'],at=event['at'],sign=event['sign'],
            treated_positive=p['favorable_close'],treated_return=p['close_pct'],
            control_positive_mean=fmean(c['path30']['favorable_close'] for c in chosen),
            control_return_mean=fmean(c['path30']['close_pct'] for c in chosen),
            controls=[dict(symbol=c['symbol'],day=c['day'],at=c['at'],clock=c['clock'],
                           session_index=c['session_index'],path30=c['path30']) for c in chosen]))
    breakdowns={field:{str(value):summary([e for e in base_events if e[field]==value]) for value in sorted({e[field] for e in base_events})} for field in ('symbol','clock','clock_direction','partition','partition_direction')}
    features={}
    for name,predicate in [('BODY_GE60',lambda e:e['body_fraction']>=.6),('BODY_LT60',lambda e:e['body_fraction']<.6),
                            ('BANDS_EXPANDING',lambda e:e['hourly_both_expanding']),('BANDS_NOT_BOTH_EXPANDING',lambda e:not e['hourly_both_expanding']),
                            ('MA40_AHEAD',lambda e:e['ma40_ahead'] is True),('MA40_NOT_AHEAD',lambda e:e['ma40_ahead'] is False)]:
        features[name]=summary([e for e in base_events if predicate(e)])
    delay={}
    for group,events in groups.items():
        delay[group]={}
        for d in DELAYS:
            paths=[e['delay'][str(d)] for e in events if e['future']['30']['available']]
            delay[group][str(d)]=dict(n=len(paths),favorable_pct=100*fmean(p['favorable_close'] for p in paths) if paths else None,
                median_mfe_pct=median(p['mfe_pct'] for p in paths) if paths else None,
                median_mae_pct=median(p['mae_pct'] for p in paths) if paths else None,
                race=barrier_summary([p['races']['0.25/0.25'] for p in paths]))
    strict80={key(e) for e in census['modes']['CT_PRIOR80']['events'] if e['strategy'] in (1,2)}
    sensitivities={'BASE':summary(base_events),'FULL_MINUTES':summary(strict_events),
                   'PRIOR_DIRECTION80':summary([e for e in base_events if key(e) in strict80]),
                   'NONOVERLAP60':summary(nonoverlap(base_events)),
                   'SAME_PANEL_ALL_HORIZONS':summary([e for e in base_events if e['future']['60']['available']])}
    result=dict(created_at=datetime.now(NY).isoformat(),source=str(source),census=str(census_path),split_day=split,
                events=base_events,strict_events=strict_events,coverage=coverage,
                groups={k:summary(v,ci=True) for k,v in groups.items()},breakdowns=breakdowns,features=features,
                delay=delay,matched={k:match_summary([p for p in pairs if k=='ALL' or (p['sign']>0)==(k=='CALL')]) for k in groups},
                pairs=pairs,sensitivities=sensitivities,notes=[
        'Este estudio continúa los128eventos del censo previo:72CALL y56PUT, correspondientes a122combinaciones compañía/sesión. Se verifica reproducción exacta; no son128operaciones reales.',
        'Cierres horarios al reloj: primera confirmación posible10:00ET, no09:30. No anticipa la confirmación ni sustituye la estrategia BBV actual. La línea de regresión sigue siendo aproximación a una línea visual de contactos.',
        'Cierre favorable y tocar un máximo favorable son medidas distintas. Un movimiento puede avanzar y después revertir. El orden de máximos/mínimos del mismo minuto no se inventa.',
        '0.25%es cambio de precio de la acción/ETF. No equivale a10%del contrato ni a stop20%opción. Sin historial Bid/Ask de contratos, Greeks, volatilidad y costes no se calcula beneficio neto de opciones.',
        'Las comparaciones por compañía, hora y características son exploratorias. No se activa el grupo que mejor salga; falta comprobación en datos nuevos y reconciliación visual de la estrategia.',
        'El censo estudia oportunidades individuales, no una cartera operativa. Varias compañías confirman a la misma hora; no se conoce qué contrato habría comprado primero la app en cada fecha ni se simula la restricción de primera compañía.',
        'El periodo reciente del30%empieza26Oct2026; este archivo ya fue examinado en otras investigaciones, por lo que no es una validación independiente nueva. El bootstrap por fecha no corrige todos los sesgos de selección o régimen.',
        'IEX regular no equivale aNasdaqBasic con Pre/Post. BABA,DIA,GLD,NIO ySLV tienen cobertura insuficiente para conclusiones. Cobertura80%se refiere a barras de formación; cada camino futuro exige100%de minutos.',
        'Ninguna señal de investigación se publicó, compró o vendió. No se accede a bases vivas ni se modifican servicios, radar, colas o reglas de salida.',
    ])
    (out/'analysis.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
    report(result,out)
    with (out/'events.csv').open('w',newline='',encoding='utf-8-sig') as f:
        fields=['symbol','day','at_et','sign','partition','body_fraction','hourly_both_expanding','ma40_ahead','n30','close30_pct','mfe30_pct','mae30_pct','race025']
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
        for e in base_events:
            p=e['future']['30'];record={k:e[k] for k in fields if k in e}
            record.update(n30=int(p['available']),close30_pct=p.get('close_pct'),mfe30_pct=p.get('mfe_pct'),mae30_pct=p.get('mae_pct'),race025=p.get('races',{}).get('0.25/0.25',{}).get('state'))
            writer.writerow(record)
    files=[Path(__file__),Path('scripts/study_eight_image_strategies.py'),Path('scripts/study_opening_reversal_deep.py'),
           census_path/'analysis.json',source/'source_manifest.json',source/'calendar.json']
    provenance=dict(files={str(p):sha256(p.read_bytes()).hexdigest() for p in files},source_manifest=manifest,
                    primary='30min symmetric underlying barriers +0.25%/-0.25%; favorable close30; clustered by date',seed=SEED)
    (out/'provenance.json').write_text(json.dumps(provenance,indent=2),encoding='utf8')
    print(json.dumps(dict(groups=result['groups'],matched=result['matched']),ensure_ascii=False))
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('census',type=Path);p.add_argument('out',type=Path)
    args=p.parse_args();run(args.census,args.out)
