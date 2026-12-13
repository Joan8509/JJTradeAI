"""Offline study of the ACTIVE inside-out Bollinger strategy, never ORB."""
from collections import Counter
from hashlib import sha256
import argparse
import html
import json
import math
from pathlib import Path

from scripts import study_bollinger_band_sequence as sequence

base = sequence.base


def minute_index(raw):
    frozen = base.stamp(raw['frozen_at']).timestamp()
    result = {}
    for symbol, rows in raw['bars'].items():
        values, conflicts = {}, set()
        for row in rows:
            timestamp = base.stamp(row['timestamp']).timestamp()
            t = int(timestamp)
            r = tuple(float(row[k]) for k in ('open', 'high', 'low', 'close'))
            if (timestamp != t or t % 60 or t + 60 > frozen or
                    not all(math.isfinite(x) and x > 0 for x in r) or
                    not r[2] <= min(r[0], r[3]) <= max(r[0], r[3]) <= r[1]):
                continue
            if t in values and values[t] != r:
                conflicts.add(t)
            values[t] = r
        result[symbol] = {t: r for t, r in values.items() if t not in conflicts}
    return result


def delayed_path(minutes, event, delay, close, frozen, horizon=15):
    """Same ORIGINAL endpoint for all delays; missing data never filled."""
    if not 0 <= delay < horizon:
        raise ValueError('INVALID_DELAY')
    shifted = dict(event, next_minute=event['next_minute'] + delay * 60)
    return base.path(minutes, shifted, horizon - delay, close, frozen)


def first_daily(events):
    picked = {}
    for event in sorted(events, key=lambda e: (base.stamp(e['first_at']), e['symbol'], e['side'])):
        picked.setdefault(event['day'], event)
    return list(picked.values())


def group(events):
    return {str(h): base.summarize(events, h, key)
            for h, key in ((1, '0.1/0.1'), (3, '0.1/0.1'),
                           (5, '0.1/0.1'), (15, '0.25/0.25'))}


def matched_delays(events, minutes, sessions, frozen):
    paths = []
    for event in events:
        close = sessions.get(event['day'])
        row = {str(d): delayed_path(minutes.get(event['symbol'], {}), event, d, close, frozen)
               if close else dict(available=False, reason='NO_SESSION') for d in (0, 1, 2)}
        paths.append((event, row))
    matched = [(e, p) for e, p in paths if all(v['available'] for v in p.values())]
    stats = {}
    for delay in ('0', '1', '2'):
        counts = Counter(p[delay]['races']['0.25/0.25']['state'] for _, p in matched)
        n = len(matched)
        stats[delay] = dict(complete=n, outcomes=dict(counts),
                           target_first_pct=100 * counts['TARGET_FIRST'] / n if n else None)
    return dict(candidates=len(events), matched=len(matched), unknown=len(events)-len(matched),
                delays_minutes=stats, paths=[dict(symbol=e['symbol'], candle=e['candle'],
                    first_at=e['first_at'], paths=p) for e, p in paths])


def study(raw):
    original = sequence.compare(raw)
    events = original['events']
    selected = [e for e in events if e['prior_width_pct'] >= .75]
    minutes = minute_index(raw)
    sessions = {r['session_date']: base.stamp(r['closes_at']).timestamp() for r in raw['sessions']}
    frozen = base.stamp(raw['frozen_at']).timestamp()
    for e in events:
        e['seconds_into_candle'] = (base.stamp(e['first_at'])-base.stamp(e['candle'])).total_seconds()
    parts = {name: [e for e in selected if e['opening_exempt'] == flag]
             for name, flag in (('FIRST_TWO', True), ('LATER', False))}
    parts['ALL'] = selected
    return dict(strategy='ACTIVE_BBV_INSIDE_OUT_NOT_ORB', frozen_at=raw['frozen_at'],
        protocol=dict(prior_width_minimum_pct=.75, each_band_minimum_pct=3,
            candles_minutes=15, first_two=['09:30', '09:45'],
            entry_reference='NEXT_FULL_MINUTE_OPEN_NOT_FILL',
            delay_reference='SAME_ORIGINAL_15_MINUTE_ENDPOINT_MATCHED_CASES',
            no_new_filter_selected=True, no_live_changes=True),
        baseline=group(events), active=group(selected),
        segments={name: dict(results=group(rows),
            earlier=group([e for e in rows if e['partition']=='EARLIER']),
            later=group([e for e in rows if e['partition']=='LATER']),
            delay=matched_delays(rows, minutes, sessions, frozen)) for name, rows in parts.items()},
        by_symbol={s: group([e for e in selected if e['symbol']==s]) for s in raw['symbols']},
        by_side={s: group([e for e in selected if e['side']==s]) for s in ('SUPERIOR','INFERIOR')},
        prior_width_bins=[dict(low=lo, high=hi, results=group([e for e in selected
            if e['prior_width_pct']>=lo and (hi is None or e['prior_width_pct']<hi)]))
            for lo, hi in ((.75,1), (1,1.5), (1.5,None))],
        first_observed_daily=dict(results=group(first_daily(selected)),
            delay=matched_delays(first_daily(selected), minutes, sessions, frozen)),
        detection_age=base.median(e['seconds_into_candle'] for e in selected) if selected else None,
        events=events, limits=original['limits']+[
            'ONLY_CAPTURED_VALID_SIGNALS_NOT_FULL_UNIVERSE_REPLAY',
            'FIRST_OBSERVED_DAILY_IS_NOT_ACTUAL_FIRST_BUY_OR_CONTRACT_ELIGIBILITY',
            'SECONDS_INTO_CANDLE_IS_NOT_SYSTEM_LATENCY_OR_FIRST_POSSIBLE_SETUP',
            'NO_SECOND_LEVEL_TICKS_NO_CONTRACT_BID_ASK_NO_OPTION_10_PERCENT_ESTIMATE',
            'NO_NEW_FILTER_OR_SERVICE_RESTART'])


def report(result):
    def pct(x): return '-' if x is None else f'{x:.1f}%'
    def row(label, stat):
        c=stat['outcomes']
        return (f'<tr><td>{html.escape(label)}</td><td>{stat["complete"]}</td>'
                f'<td>{c.get("TARGET_FIRST",0)}</td><td>{c.get("STOP_FIRST",0)}</td>'
                f'<td>{pct(stat["target_first_pct"])}</td><td>{stat.get("unknown",0)}</td></tr>')
    header='<table><tr><th>Grupo</th><th>Completos</th><th>Objetivo primero</th><th>Adverso primero</th><th>Favorables</th><th>Desconocidos</th></tr>'
    out=['<!doctype html><html lang="es"><meta charset="utf-8"><title>Estrategia ACTIVA Bollinger</title>',
         '<style>body{font:16px system-ui;max-width:1100px;margin:35px auto;padding:20px;color:#18304a}table{border-collapse:collapse;width:100%}td,th{border:1px solid #ccc;padding:9px}p{line-height:1.6}</style>',
         '<h1>Nuestra estrategia activa: salida desde dentro de Bollinger con volatilidad</h1>',
         '<p>Este informe NO estudia ruptura del rango de apertura (ORB). Conserva separacion previa de al menos 0,75%, apertura de CADA banda al menos 3% y la salida desde dentro. Analisis offline; no cambia compras, avisos ni salidas.</p>',
         '<p>Referencia: apertura del minuto siguiente al aviso; alcanzar +0,25% del subyacente antes de -0,25% en 15 minutos. No representa el +10% del contrato. Doble toque no ordenable queda ambiguo; minutos ausentes quedan desconocidos.</p>',
         '<h2>Separacion previa y primeras dos velas</h2>',header,
         row('Antes del filtro previo 0,75%',result['baseline']['15']),
         row('Regla activa',result['active']['15'])]
    for name,label in (('FIRST_TWO','Velas 09:30 y 09:45'),('LATER','Desde vela 10:00')):
        out.append(row(label,result['segments'][name]['results']['15']))
    out+=['</table><h2>Rapidez: mismos casos y misma hora final</h2>',
          '<p>Retrasos adicionales de uno y dos minutos desde la referencia. No permiten medir milisegundos ni atribuir al sistema el tiempo que tardo en formarse la estrategia.</p>',header]
    for name,label in (('ALL','Todas'),('FIRST_TWO','Primeras dos'),('LATER','Posteriores')):
        for d,stat in result['segments'][name]['delay']['delays_minutes'].items():
            out.append(row(f'{label}: +{d} min',stat))
    out+=['</table><h2>Por compania (regla activa)</h2>',header]
    out.extend(row(s,stats['15']) for s,stats in result['by_symbol'].items())
    out+=['</table><h2>Separacion previa: mas ancho no equivale automaticamente a mejor entrada</h2>',header]
    out.extend(row(f'{r["low"]}% a {r["high"] if r["high"] else "sin maximo"}%',r['results']['15']) for r in result['prior_width_bins'])
    out+=['</table><h2>Movimiento rapido (5 minutos, +0,10% antes de -0,10% del subyacente)</h2>',header]
    out.extend(row(name,result['segments'][name]['results']['5']) for name in ('ALL','FIRST_TWO','LATER'))
    out+=['</table><h2>Contraste temporal y primera senal observable</h2>',
          '<p>Las partes anteriores y posteriores ya se han examinado. La primera senal observable por dia se elige por hora, nunca por resultado; no reproduce disponibilidad de contratos, saldo o compra real.</p>',header]
    for name,label in (('FIRST_TWO','Primeras dos'),('LATER','Posteriores')):
        for part in ('earlier','later'):
            out.append(row(f'{label}, {part}',result['segments'][name][part]['15']))
    out.append(row('Primera senal observable por dia',result['first_observed_daily']['results']['15']))
    out+=['</table><h2>Limites y siguiente evidencia</h2><p>Se necesitan ticks y Bid/Ask del contrato desde la senal para medir el +10% y las demoras de segundos. No se activa un filtro adicional con estas comparaciones de una muestra ya examinada.</p><ul>']
    out.extend('<li>'+html.escape(x)+'</li>' for x in result['limits'])
    return '\n'.join(out+['</ul></html>'])


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    data=args.input.read_bytes()
    result=study(json.loads(data))
    result['source_sha256']=sha256(data).hexdigest()
    result['script_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/'analysis.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (args.out/'REPORT.html').write_text(report(result),encoding='utf-8')
    print(json.dumps(dict(baseline=result['baseline']['15'],active=result['active']['15'],
        segments={s:dict(results=r['results'],delay=r['delay']['delays_minutes']) for s,r in result['segments'].items()},
        first_daily=result['first_observed_daily']['results'],bins=result['prior_width_bins']),indent=2))


if __name__=='__main__':main()
