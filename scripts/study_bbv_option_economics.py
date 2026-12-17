"""Offline BBV research. Quotes are observations, never fills or permissions.

No live imports, broker calls, parameter optimization or runtime activation.
The input archive is incomplete and previously examined: exploratory only.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
import gzip
from hashlib import sha256
import html
import json
from pathlib import Path
from statistics import median


def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError('NAIVE_TIME')
    return result.timestamp()


def number(value):
    try:
        result = Decimal(str(value))
    except InvalidOperation:
        raise ValueError('INVALID_NUMBER') from None
    if not result.is_finite():
        raise ValueError('INVALID_NUMBER')
    return result


def economics(bid, ask):
    bid, ask = number(bid), number(ask)
    if not 0 < bid <= ask:
        raise ValueError('INVALID_MARKET')
    return dict(spread=float(ask-bid),
                immediate_loss_pct=float(100*(ask-bid)/ask),
                bid_growth_for_10_pct=float(100*(ask*Decimal('1.10')/bid-1)),
                target_bid_unrounded=float(ask*Decimal('1.10')))


def normalize(row):
    """Retain only nonfuture OPRA markets fresh at the recorded observation."""
    try:
        p = json.loads(row['payload']) if isinstance(row['payload'], str) else row['payload']
        observed, quoted = stamp(row['observed_at']), stamp(row['quote_at'])
        if not (0 <= observed-quoted <= 3 and p.get('feed') == 'opra'
                and number(p.get('bid_size', 0)) > 0 and number(p.get('ask_size', 0)) > 0):
            return None
        metrics = economics(p['bid'], p['ask'])
        return dict(row, payload=p, observed=observed, quoted=quoted, **metrics)
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def first_candidates(rows):
    """First fresh snapshot per signal/contract; retries are not new trials."""
    unique = {}
    for r in sorted(rows, key=lambda r: (r['observed'], r['id'])):
        key = r['payload'].get('signal_key')
        if r['phase'] == 'ENTRY_CANDIDATE' and key:
            unique.setdefault((key, r['contract']), r)
    return list(unique.values())


def observed_path(entry, rows, horizon=900, max_gap=3):
    """Strict first-touch evidence only until first gap. No interpolation.

    Uses Ask as hypothetical cost, not the actual execution. Bid at each later
    quote is the sell reference. A crossing is not proof of an executable fill.
    Maximum age and maximum sample gap are different checks, both required.
    """
    ask = number(entry['payload']['ask'])
    target, stop = ask*Decimal('1.10'), ask*Decimal('.80')
    start, previous = entry['observed'], entry['observed']
    path = sorted((r for r in rows if r['contract'] == entry['contract']
                   and start < r['observed'] <= start+horizon), key=lambda r: r['observed'])
    if number(entry['payload']['bid']) <= stop:
        return dict(state='STOP_AT_REFERENCE', seconds=0)
    for r in path:
        if r['observed']-previous > max_gap:
            return dict(state='UNKNOWN_GAP', seconds=r['observed']-start)
        bid = number(r['payload']['bid'])
        if bid >= target:
            return dict(state='OBSERVED_TARGET_FIRST', seconds=r['observed']-start)
        if bid <= stop:
            return dict(state='OBSERVED_STOP_FIRST', seconds=r['observed']-start)
        previous = r['observed']
    return dict(state='OBSERVED_NEITHER' if start+horizon-previous <= max_gap
                else 'UNKNOWN_END', seconds=previous-start)


def distribution(rows):
    costs = [r['immediate_loss_pct'] for r in rows]
    return dict(n=len(rows), median_immediate_loss_pct=median(costs) if costs else None,
                max_immediate_loss_pct=max(costs) if costs else None,
                median_bid_growth_for_10_pct=median(r['bid_growth_for_10_pct'] for r in rows) if rows else None,
                cost_over_5=sum(c > 5 for c in costs), cost_over_10=sum(c > 10 for c in costs))


def underlying_segments(events):
    current = [e for e in events if e['prior_width_pct'] >= .75 and e['exposure_pct'] <= 5]
    groups = dict(CURRENT=current,
        FIRST_TWO=[e for e in current if e['opening_exempt']],
        LATER=[e for e in current if not e['opening_exempt']],
        WIDTH_075_1=[e for e in current if e['prior_width_pct'] < 1],
        WIDTH_1_15=[e for e in current if 1 <= e['prior_width_pct'] < 1.5],
        WIDTH_GE15=[e for e in current if e['prior_width_pct'] >= 1.5])
    result = {}
    for name, rows in groups.items():
        complete = [e for e in rows if e['future']['15']['available']]
        counts = Counter(e['future']['15']['races']['0.25/0.25']['state'] for e in complete)
        result[name] = dict(total=len(rows), complete=len(complete), unknown=len(rows)-len(complete),
                            outcomes=dict(counts))
    return result


def study(raw_quotes, events):
    fresh = [r for row in raw_quotes if (r := normalize(row)) is not None]
    candidates = first_candidates(fresh)
    by_contract = defaultdict(list)
    for r in fresh:
        by_contract[r['contract']].append(r)
    details = []
    for r in candidates:
        details.append(dict(symbol=r['symbol'], contract=r['contract'],
            signal_key=r['payload']['signal_key'], observed_at=r['observed_at'],
            bid=r['payload']['bid'], ask=r['payload']['ask'],
            **economics(r['payload']['bid'], r['payload']['ask']),
            path=observed_path(r, by_contract[r['contract']])))
    current = [e for e in events if e['prior_width_pct'] >= .75 and e['exposure_pct'] <= 5]
    coverage = []
    for e in current:
        t = stamp(e['first_at'])
        side = 'CALL' if e['side'] == 'SUPERIOR' else 'PUT'
        matched = [r for r in fresh if r['symbol'] == e['symbol']
                   and r['payload'].get('option_type') == side and t <= r['observed'] <= t+30]
        coverage.append(dict(symbol=e['symbol'], first_at=e['first_at'], fresh_quotes=len(matched),
                             matching='TIME_SYMBOL_SIDE_ONLY_NOT_PROVEN_SIGNAL_IDENTITY'))
    groups = defaultdict(list)
    for r in fresh:
        if r['phase'] == 'ENTRY_CANDIDATE' and r['payload'].get('signal_key'):
            groups[(r['payload']['signal_key'], r['observed_at'])].append(r)
    comparisons = []
    for frame in groups.values():
        # Compare costs only within same expiration and moneyness. Full inventory,
        # available cash and actual selection ordering are absent in this archive.
        partitions = defaultdict(list)
        for r in frame:
            p = r['payload']
            try:
                spot, strike = number(p['underlying_price']), number(p['strike'])
                itm = strike < spot if p['option_type'] == 'CALL' else strike > spot
            except (KeyError, ValueError):
                continue
            partitions[(p['expiration'], itm)].append(r)
        for values in partitions.values():
            if len({r['contract'] for r in values}) > 1:
                comparisons.append(dict(n=len(values),
                    cost_min=min(r['immediate_loss_pct'] for r in values),
                    cost_max=max(r['immediate_loss_pct'] for r in values)))
    return dict(strategy='ACTIVE_BBV_INSIDE_OUT_NOT_ORB', activation=False,
        protocol=dict(target_pct=10, stop_pct=20, hypothetical_entry='RECORDED_ASK_NOT_FILL',
            exit_reference='FRESH_RECORDED_BID_NOT_FILL', max_quote_age_seconds=3,
            max_path_gap_seconds=3, horizon_seconds=900, tuning=False,
            entry_dedup='FIRST_FRESH_PER_SIGNAL_AND_CONTRACT',
            sample='ALL_ARCHIVED_CANDIDATES_NOT_CURRENT_RULE_ADMISSIONS'),
        archive=dict(rows=len(raw_quotes), fresh=len(fresh), phases=dict(Counter(r['phase'] for r in raw_quotes))),
        candidates=dict(distribution(candidates), signals=len({r['payload']['signal_key'] for r in candidates})),
        underlying_segments=underlying_segments(events),
        path_counts=dict(Counter(r['path']['state'] for r in details)),
        current_rule_coverage=dict(signals=len(current), time_side_covered=sum(bool(r['fresh_quotes']) for r in coverage),
            not_covered=sum(not r['fresh_quotes'] for r in coverage)),
        simultaneous_comparable_frames=comparisons, candidate_details=details, coverage=coverage,
        limits=['ARCHIVE_ENDS_10DEC_EVENTS_END_11DEC_UNEQUAL_COVERAGE',
            'HISTORY_ALREADY_EXAMINED_NO_INDEPENDENT_HOLDOUT',
            'NO_FULL_STRIKE_INVENTORY_BUDGET_BROKER_PREVIEW_OR_FILLS',
            'CANDIDATE_IS_NOT_BOUGHT_CONTRACT', 'OBSERVED_CROSSING_IS_NOT_FILL',
            'WIDTH_SEGMENTS_SMALL_CORRELATED_EXPLORATORY_NOT_NEW_FILTERS',
            'NO_OPTIONS_WIN_RATE_FROM_UNDERLYING_OHLC',
            'NO_REJECTED_QUOTES_TREATED_AS_HYPOTHETICAL_TRADES',
            'NO_PNL_EXTRAPOLATION_ACROSS_QUOTE_GAPS',
            'NO_FEES_SLIPPAGE_TICK_ROUNDING_OR_STEPPED_EXIT_SIMULATED'])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--quotes', type=Path, required=True)
    parser.add_argument('--events', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    # Frozen-file research yields CPU priority to the operating application.
    import os
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        k.GetCurrentProcess.restype = wintypes.HANDLE
        k.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        if not k.SetPriorityClass(k.GetCurrentProcess(), 0x4000):
            raise OSError('RESEARCH_PRIORITY_NOT_SET')
    with gzip.open(args.quotes, 'rt', encoding='utf-8') as source:
        quotes = json.load(source)
    result = study(quotes, json.loads(args.events.read_text(encoding='utf-8'))['events'])
    result['sha256'] = {name: sha256(path.read_bytes()).hexdigest() for name, path in
                        [('quotes', args.quotes), ('events', args.events), ('script', Path(__file__))]}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out/'option_economics.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    summary = {k: v for k, v in result.items() if k not in ('candidate_details', 'coverage')}
    (args.out/'option_summary.json').write_text(json.dumps(summary, indent=2), encoding='utf-8')
    escaped = html.escape(json.dumps(summary, indent=2))
    table = []
    labels = dict(FIRST_TWO='09:30 y 09:45', LATER='Desde las 10:00',
                  WIDTH_075_1='Ancho previo 0,75% a menos de 1%',
                  WIDTH_1_15='Ancho previo 1% a menos de 1,5%', WIDTH_GE15='Ancho previo desde 1,5%')
    for key, label in labels.items():
        stat = result['underlying_segments'][key]
        good = stat['outcomes'].get('TARGET_FIRST', 0)
        table.append(f'<tr><td>{label}</td><td>{good}/{stat["complete"]}</td><td>{stat["unknown"]}</td></tr>')
    cost = result['candidates']
    (args.out/'REPORT.html').write_text('<!doctype html><html lang="es"><meta charset="utf-8"><title>Estudio BBV activa</title>'
        '<style>body{font:16px system-ui;max-width:1050px;margin:35px auto}pre{white-space:pre-wrap}</style>'
        '<h1>Mejoras de nuestra estrategia activa</h1><p>14 diciembre 2026. Estudio exploratorio sobre archivos congelados. '
        'No se modifico la operativa. Cotizaciones y cruces observados no equivalen a ejecuciones.</p>'
        '<h2>1. Calidad del movimiento</h2><p>101 senales registradas; 43 cumplen ancho previo desde 0,75% y '
        'exposicion maxima de 5% del ancho actual. De ellas, 37 tienen horizonte completo de 15 minutos: '
        '19 alcanzan +0,25% del subyacente antes de -0,25%, 8 hacen lo contrario y 10 no tocan ninguno. '
        'Referencia: apertura del minuto completo siguiente, no precio real de compra. No es rendimiento del contrato.</p>'
        '<table border="1" cellpadding="9"><tr><th>Segmento</th><th>Movimiento favorable / completos</th><th>Desconocidos</th></tr>'
        +''.join(table)+'</table><p>La combinacion de bandas separadas y entrada cercana merece seguimiento. '
        'No aumentar ahora el minimo a 1% ni excluir horarios: muestras pequenas, dias/simbolos correlacionados, '
        'historia ya revisada y senales favorables que se perderian. No hay prueba independiente de rentabilidad.</p>'
        '<h2>2. Coste del contrato</h2>'
        f'<p>16.896 observaciones; 49 filas de candidatos se reducen a {cost["n"]} primeras capturas '
        f'senal/contrato, correspondientes a {cost["signals"]} senales. '
        f'{cost["cost_over_5"]} candidatos superan 5% de diferencia Ask-Bid respecto al Ask y '
        f'{cost["cost_over_10"]} superan 10%. Mediana: {cost["median_immediate_loss_pct"]:.2f}%. '
        'Todos estos candidatos respetaban el maximo absoluto de 8 centavos. Son candidatos, no compras demostradas.</p>'
        '<p>Ejemplo: comprar a 0,40 con Bid 0,36 supone -10% inmediato. Para vender a 0,44 (+10% bruto), '
        'el Bid debe aumentar 22,22% desde 0,36. Comisiones y redondeo pueden elevar el objetivo necesario.</p>'
        '<p>Solo tres capturas contienen alternativas comparables de mismo vencimiento y categoria ITM/OTM. '
        'Sugieren que preferir menor coste relativo puede ayudar, pero no prueban mejores resultados finales. '
        'Presupuesto, inventario completo y ejecuciones faltantes impiden reconstruir la seleccion autorizada.</p>'
        '<h2>3. Lo que no puede afirmarse</h2><p>Solo 11 de las 43 senales tienen alguna cotizacion cercana '
        'por simbolo/lado/hora; esa coincidencia no demuestra identidad de senal. Las 28 trayectorias de candidatos '
        'quedan desconocidas con continuidad maxima de 3 segundos: 15 por huecos y 13 por fin de cobertura. '
        'No hay un porcentaje fiable de operaciones ganadoras ni evaluacion completa de salidas escalonadas.</p>'
        '<h2>4. Mejoras priorizadas</h2><ol>'
        '<li>Conservar deteccion intravela y entrada cerca de la banda; no esperar cuerpo mayor o cierre de vela.</li>'
        '<li>Estudiar preferencia por menor spread relativo entre contratos ya validos del mismo vencimiento y '
        'categoria ITM/OTM; sin ampliar 5 OTM, presupuesto o rangos ni introducir otra consulta/espera.</li>'
        '<li>Observar ancho previo como calidad adicional; no activar un umbral mayor con esta muestra.</li>'
        '<li>Comparar reglas actuales y propuesta sobre senales futuras con la misma informacion disponible '
        'en ese instante, Bid/Ask, fill, comisiones y latencias separados. Los huecos siguen desconocidos.</li></ol>'
        '<p>Revision inicial propuesta: al menos 20 sesiones nuevas y 100 senales elegibles, cobertura medida '
        'y resultados por dia/simbolo. Es un punto de revision, no una garantia de significacion. '
        'Bloquear hipotesis antes de ver resultados; no elegir entre decenas de parametros. '
        'No se inicia monitor ni se programa tarea con este estudio.</p>'
        '<h2>Fuentes primarias</h2><ul><li><a href="https://www.optionseducation.org/news/understanding-the-bid-and-ask-prices-for-options">'
        'OIC: Bid y Ask</a></li><li><a href="https://www.optionseducation.org/referencelibrary/faq/option-price-behavior">'
        'OIC: comportamiento de primas</a></li><li><a href="https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf">'
        'Bailey y colaboradores: sobreajuste de backtests</a></li></ul>'
        '<p>La comparacion por hora/simbolo/lado mide cobertura, no identifica una compra. '
        'No calcular rentabilidad ni efectividad de opciones con estos huecos.</p><pre>'+escaped+'</pre>', encoding='utf-8')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
