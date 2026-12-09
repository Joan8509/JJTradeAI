"""Offline, causal formation census of the eight original image strategies.

Research interpretations, never trading permissions. Reads only hashed frozen
minute files; no imports of scanners, database writers or execution services.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from statistics import fmean, median

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.study_opening_confluence import periods
from scripts.study_opening_reentry import NY, bands, load_symbol

NAMES = {
    1: 'Cambio de tendencia Hora al alza · CALL',
    2: 'Cambio de tendencia Hora a la baja · PUT',
    3: 'Rebote en Punto Medio al alza · CALL',
    4: 'Rebote en Punto Medio a la baja · PUT',
    5: 'Lateral, apertura fuera por arriba · PUT',
    6: 'Lateral, apertura fuera por abajo · CALL',
    7: 'Efecto Imán, tendencia bajista · CALL',
    8: 'Efecto Imán, tendencia alcista · PUT',
}
FAMILIES = {1: 'Cambio Hora', 2: 'Cambio Hora', 3: 'Punto Medio', 4: 'Punto Medio',
            5: 'Lateral apertura', 6: 'Lateral apertura', 7: 'Imán', 8: 'Imán'}


def finite(*values):
    return all(v is not None and math.isfinite(float(v)) for v in values)


def projection(values):
    n = len(values)
    x = (n - 1) / 2
    mean = fmean(values)
    slope = sum((i - x) * (v - mean) for i, v in enumerate(values)) / sum((i - x) ** 2 for i in range(n))
    return slope, mean + slope * (n - x)


def aggregate(minutes, start, end, quality):
    """Never fill absent minutes or shift the scheduled interval to a later bar."""
    rows = [minutes[t] for t in range(start, end, 60) if t in minutes]
    expected = (end - start) // 60
    count = len(rows)
    anchored = start in minutes and end - 60 in minutes
    valid = anchored and count / expected >= quality
    return dict(start=start, end=end, expected=expected, observed=count, coverage=count / expected,
                valid=valid, open=rows[0][1] if valid else math.nan,
                high=max(r[2] for r in rows) if valid else math.nan,
                low=min(r[3] for r in rows) if valid else math.nan,
                close=rows[-1][4] if valid else math.nan)


def frame(minutes, slots, quality):
    result = pd.DataFrame([aggregate(minutes, a, b, quality) for a, b in slots])
    close = result['close']
    result['mid'] = close.rolling(20).mean()
    std = close.rolling(20).std(ddof=0)
    result['upper'] = result['mid'] + 2 * std
    result['lower'] = result['mid'] - 2 * std
    result['ma40'] = close.rolling(40).mean()
    result['slope'] = result['mid'].diff()
    return result.to_dict('records')


def trend_change(hourly, i, last15, ratio=.70):
    if i < 33:
        return None
    previous, current = hourly[i - 1:i + 1]
    history = hourly[i - 13:i]
    if not all(finite(r['close'], r['mid'], r['high'], r['low']) for r in history + [current]):
        return None
    if last15 is None or not finite(last15['close'], last15['mid'], last15['slope']):
        return None
    if last15['end'] > current['end']:
        return None
    for sign, number in ((1, 1), (-1, 2)):
        cross = sign * (previous['close'] - previous['mid']) <= 0 < sign * (current['close'] - current['mid'])
        if not cross:
            continue
        prior_ratio = fmean(sign * (r['close'] - r['mid']) <= 0 for r in history)
        close_slope, _ = projection([r['close'] for r in history])
        line_slope, level = projection([r['high' if sign > 0 else 'low'] for r in history])
        if (prior_ratio >= ratio and sign * close_slope < 0 and sign * line_slope <= 0
                and sign * (current['close'] - level) > 0
                and sign * (current['close'] - current['open']) > 0
                and sign * (last15['close'] - last15['mid']) > 0 and sign * last15['slope'] > 0):
            return dict(strategy=number, sign=sign, level=level, prior_ratio=prior_ratio)
    return False


def midpoint_rebound(hour, within15, prior_daily, touch_tolerance=0.0005, allow_wick=False):
    """Daily SMA is known at each 15m close, never the future daily close.

    Default: near touch within 0.05% from the correct side, no wick crossing.
    This tolerance is ONLY a labelled study assumption. Canonical legacy
    close-rejection sensitivity permits crossing wicks; exact-touch also run.
    """
    if len(prior_daily) < 23 or not finite(hour['slope'], hour['close']):
        return None
    closes = prior_daily[-23:]
    if not all(finite(c) for c in closes):
        return None
    distances = []
    mids = []
    for j in range(3):
        end = len(closes) - 2 + j
        mid = fmean(closes[end - 20:end])
        mids.append(mid)
        distances.append(closes[end - 1] - mid)
    last19 = closes[-19:]
    for sign, number in ((1, 3), (-1, 4)):
        if not (sign * hour['slope'] < 0 and sign * (hour['close'] - hour['open']) > 0):
            continue
        if not all(sign * d > 0 for d in distances):
            continue
        if not all(abs(b) < abs(a) for a, b in zip(distances, distances[1:])):
            continue
        for bar in within15:
            if not (hour['start'] <= bar['start'] and bar['end'] <= hour['end']):
                continue
            if not finite(bar['open'], bar['close'], bar['high'], bar['low']):
                continue
            level = fmean(last19 + [bar['close']])
            day_slope = level - fmean(closes[-20:])
            extreme = bar['low'] if sign > 0 else bar['high']
            distance = sign * (extreme - level)
            touched = bar['low'] <= level <= bar['high'] if allow_wick else 0 <= distance <= level * touch_tolerance
            if (sign * day_slope > 0 and touched and sign * (bar['close'] - level) > 0
                    and sign * (bar['close'] - bar['open']) > 0
                    and sign * (hour['close'] - fmean(last19 + [hour['close']])) > 0):
                return dict(strategy=number, sign=sign, level=level, touch_end=bar['end'],
                            touch_distance_pct=100 * distance / level)
    return False


def first_reversal(minutes, start, opening, previous_close, sign, fraction=.10):
    """Close-confirmed proxy must be observable strictly BEFORE 09:35.

    The 09:34 minute closes at 09:35 and is too late for the image window.
    Missing earlier minutes invalidate this opening study opportunity.
    """
    rows = [minutes.get(start + 60 * j) for j in range(4)]
    if any(r is None for r in rows):
        return None
    for j, row in enumerate(rows):
        if sign * (row[4] - opening) >= fraction * abs(opening - previous_close) and sign * (row[4] - row[1]) > 0:
            return dict(at=start + 60 * (j + 1), price=row[4])
    return False


def future_path(minutes, at, sign, length=30):
    rows = [minutes.get(at + 60 * j) for j in range(length)]
    if any(r is None for r in rows):
        return dict(available=False)
    entry = rows[0][1]
    excursions = [100 * sign * (p / entry - 1) for r in rows for p in (r[2], r[3])]
    return dict(available=True, reference_next_minute_open=entry,
                close_pct=100 * sign * (rows[-1][4] / entry - 1),
                mfe_pct=max(0, *excursions), mae_pct=max(0, -min(excursions)))


def summarize(events, eligible):
    rows = []
    for n in NAMES:
        selected = [e for e in events if e['strategy'] == n]
        days = {(e['symbol'], e['day']) for e in selected}
        paths = [e['path30'] for e in selected if e['path30']['available']]
        denom = len(eligible[FAMILIES[n]])
        rows.append(dict(strategy=n, name=NAMES[n], events=len(selected), symbol_days=len(days),
                         eligible_symbol_days=denom, days_per100=100 * len(days) / denom if denom else None,
                         symbols=len({s for s, _ in days}), path30_n=len(paths),
                         favorable30=sum(p['close_pct'] > 0 for p in paths),
                         favorable30_pct=100 * fmean(p['close_pct'] > 0 for p in paths) if paths else None,
                         median_mfe30_pct=median(p['mfe_pct'] for p in paths) if paths else None,
                         median_mae30_pct=median(p['mae_pct'] for p in paths) if paths else None))
    return rows


def run_mode(source, quality=.8, trend_ratio=.7, touch=.0005, allow_wick=False, reversal_fraction=.10):
    calendar = json.loads((source / 'calendar.json').read_text())
    manifest = json.loads((source / 'source_manifest.json').read_text())
    timelines = {f: periods(calendar, f) for f in ('15M', 'HOUR_CLOCK', 'DAY')}
    events, coverage = [], {}
    eligible = {f: set() for f in set(FAMILIES.values())}
    split = calendar[int(.7 * len(calendar))][0]
    for item in manifest:
        symbol = item['symbol']
        minutes, counts = load_symbol(source, item)
        fifteen = frame(minutes, timelines['15M'][0], quality)
        hourly = frame(minutes, timelines['HOUR_CLOCK'][0], quality)
        # A daily CLOSE is usable if the actual final scheduled minute exists.
        # We do not certify the unobserved intraday high/low of a sparse day.
        daily = [minutes.get(b - 60, [None] * 5)[4] for a, b in timelines['DAY'][0]]
        counts.update(valid15=sum(r['valid'] for r in fifteen), scheduled15=len(fifteen),
                      validhour=sum(r['valid'] for r in hourly), scheduledhour=len(hourly),
                      final_daily_closes=sum(finite(c) for c in daily))
        known_gaps, known_distances = [], []
        by_end = {r['end']: r for r in fifteen}
        for d, (day, opening_stamp, closing_stamp) in enumerate(calendar):
            start = int(datetime.fromisoformat(opening_stamp).timestamp())
            stop = int(datetime.fromisoformat(closing_stamp).timestamp())
            fi = timelines['15M'][1][day]
            hi = timelines['HOUR_CLOCK'][1][day]
            fd = fifteen[fi:timelines['15M'][1][calendar[d + 1][0]]] if d + 1 < len(calendar) else fifteen[fi:]
            hd = hourly[hi:timelines['HOUR_CLOCK'][1][calendar[d + 1][0]]] if d + 1 < len(calendar) else hourly[hi:]
            first = minutes.get(start)
            prior_close = daily[d - 1] if d else None
            def add(found, at, price, status, **extra):
                n = found['strategy']
                assert (symbol, day) in eligible[FAMILIES[n]]
                events.append(dict(symbol=symbol, day=day, at=at, at_et=datetime.fromtimestamp(at, NY).isoformat(),
                                   partition='RECENT30' if day >= split else 'EARLY70', price=price,
                                   status=status, **found, **extra,
                                   path30=future_path(minutes, at, found['sign'])))
            # Hourly confirmations are evaluated only when that hour has closed.
            for offset, hour in enumerate(hd):
                i = hi + offset
                last = by_end.get(hour['end'])
                ct = trend_change(hourly, i, last, trend_ratio)
                if ct is not None:
                    eligible['Cambio Hora'].add((symbol, day))
                    if ct:
                        add(ct, hour['end'], hour['close'], 'QUANTIFIED_FORMATION')
                inside = [r for r in fd if hour['start'] <= r['start'] and r['end'] <= hour['end']]
                rb = midpoint_rebound(hour, inside, daily[:d], touch, allow_wick)
                if rb is not None and all(r['valid'] for r in inside) and inside:
                    eligible['Punto Medio'].add((symbol, day))
                    if rb:
                        add(rb, hour['end'], hour['close'], 'QUANTIFIED_FORMATION')
            # Opening-only strategies: thresholds use prior sessions exclusively.
            current_gap = abs(first[1] / prior_close - 1) * 100 if first and finite(prior_close) else None
            before = fifteen[max(0, fi - 68):fi]
            have15 = len(before) >= 68 and all(finite(r['mid'], r['upper'], r['lower']) for r in before)
            gap_history = known_gaps[-60:]
            if have15 and first and finite(prior_close) and len(gap_history) >= 20:
                reversals_ready = all(start + j * 60 in minutes for j in range(4))
                if reversals_ready:
                    eligible['Lateral apertura'].add((symbol, day))
                    last = before[-1]
                    width = (last['upper'] - last['lower']) / last['mid']
                    historical_widths = [(r['upper'] - r['lower']) / r['mid'] for r in before[:-1]][-60:]
                    slope, _ = projection([r['mid'] for r in before[-8:]])
                    lateral = abs(slope / fmean(r['mid'] for r in before[-8:])) * 100 <= .03
                    compressed = width <= float(pd.Series(historical_widths).quantile(.25))
                    exceptional = current_gap >= float(pd.Series(gap_history).quantile(.90))
                    for sign, number in ((-1, 5), (1, 6)):
                        outside = first[1] > last['upper'] if sign < 0 else first[1] < last['lower']
                        outward_gap = sign * (first[1] - prior_close) < 0
                        if lateral and compressed and exceptional and outside and outward_gap:
                            reversal = first_reversal(minutes, start, first[1], prior_close, sign, reversal_fraction)
                            if reversal:
                                add(dict(strategy=number, sign=sign, level=last['mid']), reversal['at'], reversal['price'],
                                    'QUANTIFIED_FORMATION_PREMARKET_UNVERIFIED', gap_pct=current_gap,
                                    previous_width_pct=100 * width)
            prior_hours = hourly[max(0, hi - 14):hi]
            distance = None
            if first and hi and finite(hourly[hi - 1]['mid']):
                distance = abs(first[1] / hourly[hi - 1]['mid'] - 1) * 100
            if (first and finite(prior_close, distance) and len(known_distances) >= 20
                    and len(prior_hours) == 14 and all(finite(r['mid'], r['ma40'], r['close']) for r in prior_hours)
                    and fi and finite(fifteen[fi]['upper'], fifteen[fi]['lower'])
                    and fifteen[fi]['observed'] == 15 and start + 900 in minutes):
                eligible['Imán'].add((symbol, day))
                bar = fifteen[fi]
                for trend, number in ((-1, 7), (1, 8)):
                    sustained = (all(trend * (r['mid'] - r['ma40']) > 0 and trend * (r['close'] - r['mid']) >= 0 for r in prior_hours)
                                 and trend * (prior_hours[-1]['mid'] - prior_hours[0]['mid']) > 0)
                    outside = bar['low'] > bar['upper'] if trend > 0 else bar['high'] < bar['lower']
                    far = distance >= float(pd.Series(known_distances[-60:]).quantile(.90))
                    if sustained and outside and far and trend * (first[1] - prior_close) > 0:
                        add(dict(strategy=number, sign=-trend, level=hourly[hi - 1]['mid']), start + 900,
                            minutes[start + 900][1], 'CANDIDATE_WORDEN_UNAVAILABLE', distance_pct=distance)
            # Append only after all current-session threshold comparisons.
            if finite(current_gap):
                known_gaps.append(current_gap)
            if finite(distance):
                known_distances.append(distance)
        coverage[symbol] = counts
        print(json.dumps(dict(symbol=symbol, quality=quality, events=sum(e['symbol'] == symbol for e in events))), flush=True)
    return dict(events=events, coverage=coverage, eligible={k: sorted(v) for k, v in eligible.items()},
                summary=summarize(events, eligible), split_day=split,
                calendar_sessions=len(calendar), start=calendar[0][0], end=calendar[-1][0])


def report(result, out):
    primary = result['modes']['BASE']
    rows = sorted(primary['summary'], key=lambda r: -r['symbol_days'])
    body = ['<!doctype html><html lang="es"><meta charset="utf-8"><title>Playback ocho estrategias</title>',
            '<style>body{font:16px system-ui;max-width:1250px;margin:35px auto;padding:15px;color:#17253b}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{padding:10px;border:1px solid #cbd5e1;text-align:left}th{background:#e6efff}.note{background:#fff2d2;padding:16px}h2{margin-top:35px}</style>',
            '<h1>Playback de las ocho estrategias originales</h1>',
            f'<p>{primary["start"]} a {primary["end"]} · {primary["calendar_sessions"]} sesiones de calendario · 19 símbolos · barras IEX de un minuto, sesión regular.</p>',
            '<p class="note"><b>Estudio exploratorio de formaciones cuantificadas.</b> Las imágenes dejan criterios visuales sin definición numérica. Estos conteos no son confirmaciones literales de todas sus condiciones ni operaciones ejecutables. Imán carece de Worden; lateral carece de preparación premarket verificable. No se cambiaron detectores, entradas, salidas o servicios de la app.</p>',
            '<h2>Qué indica este playback</h2><p><b>Cambio de Tendencia en Hora es la formación más recurrente bajo las definiciones estudiadas.</b> Encabeza también la comparación con el mismo panel y mantiene su presencia en ambos periodos. La frecuencia y el resultado posterior son preguntas distintas: este estudio no selecciona una estrategia por ganancia de opciones.</p>',
            '<p>Punto Medio depende mucho de cómo se defina tocar sin cruzar. Lateral de apertura tiene pocos casos y cambia al variar el mínimo de reversión. Imán no puede confirmarse sin Worden. El siguiente trabajo con mejor respaldo es revisar visualmente los casos de Cambio Hora y validar su línea de contactos, preservando la estrategia actual de la app.</p>',
            '<h2>Frecuencia por variante</h2><p>Un caso = símbolo y sesión con al menos una formación de esa variante. Eventos conserva confirmaciones horarias distintas. No se cuentan avisos repetidos como oportunidades adicionales. Denominadores distintos reflejan datos e historias requeridas; consultar también el panel común.</p>',
            '<table><tr><th>Estrategia</th><th>Eventos</th><th>Casos símbolo/día</th><th>Días evaluables</th><th>Por 100</th><th>Símbolos</th></tr>']
    for r in rows:
        body.append(f'<tr><td>{r["strategy"]}. {html.escape(r["name"])}</td><td>{r["events"]}</td><td>{r["symbol_days"]}</td><td>{r["eligible_symbol_days"]}</td><td>{r["days_per100"]:.2f}</td><td>{r["symbols"]}</td></tr>' if r['days_per100'] is not None else f'<tr><td>{r["name"]}</td><td colspan="5">Sin cobertura suficiente</td></tr>')
    body.append('</table><h2>Comparación con el mismo panel</h2><p>Solo sesiones/símbolos evaluables para las cuatro familias; elimina diferencias de cobertura entre familias, aunque unas solo ocurren en apertura y otras se observan durante el día.</p><table><tr><th>Variante</th><th>Casos / panel común</th></tr>')
    for r in result['matched_summary']:
        body.append(f'<tr><td>{html.escape(r["name"])}</td><td>{r["symbol_days"]} / {r["eligible_symbol_days"]}</td></tr>')
    body.append('</table><h2>Compañías: casos por estrategia</h2><table><tr><th>Símbolo</th>' + ''.join(f'<th>{n}</th>' for n in NAMES) + '</tr>')
    for symbol, value in result['by_symbol'].items():
        body.append('<tr><td>' + symbol + '</td>' + ''.join(f'<td>{value[str(n)]["days"]} / {value[str(n)]["eligible"]}</td>' for n in NAMES) + '</tr>')
    body.append('</table><p>Numerador: sesiones con formación. Denominador: sesiones evaluables para esa familia en ese símbolo. <b>0/0 significa no evaluable, nunca ausencia demostrada de oportunidades.</b> BABA, DIA, GLD, NIO y SLV no tienen cobertura suficiente para conclusiones por compañía en este archivo.</p><h2>Repetición en el tiempo</h2><p>Primer 70% y último 30% de sesiones de calendario; sin optimizar parámetros sobre el resultado.</p><table><tr><th>Variante</th><th>Periodo inicial casos/evaluables</th><th>Periodo reciente</th></tr>')
    for a, b in zip(result['partitions']['EARLY70'], result['partitions']['RECENT30']):
        body.append(f'<tr><td>{html.escape(a["name"])}</td><td>{a["symbol_days"]}/{a["eligible_symbol_days"]}</td><td>{b["symbol_days"]}/{b["eligible_symbol_days"]}</td></tr>')
    body.append('</table><h2>Sensibilidad de las interpretaciones</h2><table><tr><th>Modo</th>' + ''.join(f'<th>{n}</th>' for n in NAMES) + '</tr>')
    for name, mode in result['modes'].items():
        body.append('<tr><td>' + name + '</td>' + ''.join(f'<td>{r["symbol_days"]}/{r["eligible_symbol_days"]}</td>' for r in mode['summary']) + '</tr>')
    body.append('</table><h2>Recorrido posterior del subyacente</h2><p>Referencia: apertura del minuto siguiente a la confirmación, con 30 minutos posteriores consecutivos completos. No son rendimientos de opciones, ni tasa de éxito de las estrategias completas. En Imán la hora real de entrada depende del cruce Worden desconocido; su recorrido es solo descriptivo desde 09:45.</p><table><tr><th>Variante</th><th>Muestra completa 30min</th><th>Cierre favorable</th><th>MFE mediana</th><th>MAE mediana</th></tr>')
    for r in primary['summary']:
        def fmt(v): return 'ND' if v is None else f'{v:.3f}%'
        body.append(f'<tr><td>{html.escape(r["name"])}</td><td>{r["path30_n"]}</td><td>{r["favorable30"]} ({fmt(r["favorable30_pct"])})</td><td>{fmt(r["median_mfe30_pct"])}</td><td>{fmt(r["median_mae30_pct"])}</td></tr>')
    body.append('</table><h2>Definiciones y límites</h2><ol>')
    for text in result['methodology']:
        body.append('<li>' + html.escape(text) + '</li>')
    body.append('</ol><h2>Auditoría de cobertura</h2><p>No se interpolaron barras. Una ausencia en IEX puede significar ausencia de operaciones de esa fuente, sin demostrar ausencia de operaciones en el mercado consolidado. BASE exige apertura y minuto final reales y al menos 80% de los minutos en cada barra agregada; FULL_MINUTES exige 100%. Los cierres diarios usan únicamente el minuto final real. Las ventanas móviles no saltan intervalos ausentes. La vela expuesta de Imán exige sus 15 minutos completos siempre.</p><table><tr><th>Símbolo</th><th>Minutos</th><th>15m válidos/programados</th><th>Hora válidos/programados</th><th>Cierres diarios reales</th></tr>')
    for s, c in primary['coverage'].items():
        body.append(f'<tr><td>{s}</td><td>{c["valid"]}</td><td>{c["valid15"]}/{c["scheduled15"]}</td><td>{c["validhour"]}/{c["scheduledhour"]}</td><td>{c["final_daily_closes"]}</td></tr>')
    body.append('</table><p>Fuentes por SHA256, criterios, eventos, particiones y cobertura en analysis.json; detalle de cada evento en events.csv. Los huecos no son señales rechazadas ni errores demostrados del scanner actual.</p></html>')
    (out / 'REPORT.html').write_text('\n'.join(body), encoding='utf-8')


def run(source, out):
    out.mkdir(parents=True, exist_ok=True)
    definitions = dict(BASE={}, FULL_MINUTES=dict(quality=1.), CT_PRIOR80=dict(trend_ratio=.8),
                       PM_EXACT_TOUCH=dict(touch=0.), PM_TOUCH002=dict(touch=.0002),
                       PM_LEGACY_CROSSING_WICK=dict(allow_wick=True), LATERAL_ANY_REVERSAL=dict(reversal_fraction=0.),
                       LATERAL_RETRACE25=dict(reversal_fraction=.25))
    modes = {}
    base = None
    for name, args in definitions.items():
        # Reuse unaffected families; sensitivity is one parameter at a time.
        data = run_mode(source, **args)
        modes[name] = data
        if name == 'BASE':
            base = data
    eligible = {k: set(map(tuple, v)) for k, v in base['eligible'].items()}
    common = set.intersection(*eligible.values())
    matched_events = [e for e in base['events'] if (e['symbol'], e['day']) in common]
    by_symbol = {}
    for symbol in base['coverage']:
        by_symbol[symbol] = {str(n): dict(days=len({e['day'] for e in base['events'] if e['symbol'] == symbol and e['strategy'] == n}),
                                        eligible=sum(s == symbol for s, d in eligible[FAMILIES[n]])) for n in NAMES}
    partition = {}
    for label in ('EARLY70', 'RECENT30'):
        ev = [e for e in base['events'] if e['partition'] == label]
        elig = {k: {p for p in v if (p[1] >= base['split_day']) == (label == 'RECENT30')} for k, v in eligible.items()}
        partition[label] = summarize(ev, elig)
    result = dict(created_at=datetime.now(NY).isoformat(), source=str(source),
                  source_manifest_sha256=sha256((source / 'source_manifest.json').read_bytes()).hexdigest(),
                  script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  modes=modes, matched_summary=summarize(matched_events, {k: common for k in eligible}),
                  by_symbol=by_symbol, partitions=partition, methodology=[
        'Identidades y orden: docs/IMAGE_STRATEGY_REVIEW.md, páginas 190–205; cuatro familias con dos direcciones, no las ocho familias del antiguo scanner.',
        'Bollinger SMA20, desviación poblacional 2; regular 09:30–cierre oficial; Hora alineada al reloj (09:30–10:00 parcial, luego horas enteras). No equivalencia asumida con Nasdaq Basic + Pre/Post de TC2000.',
        'Cambio Hora: cruce SMA20 y regresión de máximos/mínimos de 13 barras previas, al menos 70% del lado anterior, pendiente previa contraria, vela horaria cerrada direccional y 15m alineado. Regresión y 70% proceden del detector histórico; no validan una línea visual de contactos. No se usa el atajo de gap sin vela cerrada.',
        'Punto Medio: pendiente diaria direccional calculada con 19 cierres previos y cierre intradía conocido; acercamiento de tres cierres previos a SU SMA20 histórica, dirección contraria Hora, rechazo 15m y confirmación horaria posterior dentro de la misma hora. BASE permite aproximación a 0.05% del nivel desde el lado correcto sin cruzar con la mecha. Esta tolerancia no está aprobada como regla operativa. Exacta, 0.02% y mecha cruzada se muestran aparte.',
        'Lateral: últimos ocho puntos medios con pendiente <=0.03%/barra; ancho al percentil25 de 60 barras anteriores; gap al percentil90 de 20–60 aperturas previas, fuera de bandas PREVIAS; primer cierre 1m contrario que recupera al menos 10% del gap antes de 09:35. Umbrales exploratorios del legado, sin exigir cierre posterior de 15m ni cierre de ambas bandas que no aparece en la imagen. No comprueba sobrecompra/sobreventa mediante otro oscilador ni preparación premarket.',
        'Imán: 14 horas anteriores (~dos sesiones) con MA20/40 ordenadas y precio del mismo lado; gap direccional y distancia a MA20 previa >=percentil90 de 20–60 aperturas previas; primera vela 15m ENTERA fuera de su banda al cierre. Worden y camino completo de medias superiores NO disponibles, por lo que ningún candidato se declara estrategia confirmada ni entrada ejecutable.',
        'Todas las comparaciones usan solo barras cerradas y umbrales históricos previos. Una hora/día no está disponible antes de su cierre. Los cierres diarios actuales se recalculan únicamente con el precio conocido en el instante de evaluación. No se usaron extremos futuros para formar eventos.',
        'Frecuencia es recurrencia de una formación bajo estas definiciones. No evalúa contratos, asks/bids históricos, costes, fondos, fills ni objetivo 10% de opciones. No demuestra que el radar actual omitió esas formaciones.',
        'Periodos inicial/reciente son descriptivos y no una prueba fuera de muestra virgen: este historial ya se utilizó en otras investigaciones. Los símbolos pueden moverse juntos; los casos no son ensayos estadísticos independientes.',
    ])
    (out / 'analysis.json').write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False), encoding='utf-8')
    with (out / 'events.csv').open('w', newline='', encoding='utf-8-sig') as f:
        fields = ['strategy', 'symbol', 'day', 'at_et', 'partition', 'status', 'price', 'sign']
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(base['events'])
    report(result, out)
    print(json.dumps(dict(summary=base['summary'], matched_symbol_days=len(common), by_symbol=by_symbol), ensure_ascii=False))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('out', type=Path)
    args = parser.parse_args()
    run(args.source, args.out)
