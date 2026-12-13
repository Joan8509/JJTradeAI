"""Offline temporal-width comparison; no live imports, orders or configuration."""
import argparse
from hashlib import sha256
import html
import json
import math
from pathlib import Path

if __package__:
    from . import study_bollinger_bandwidth as base
else:
    import study_bollinger_bandwidth as base


def prior_features(original):
    b = original['band_expansion']
    u, l = float(b['previous_upper']), float(b['previous_lower'])
    if not all(math.isfinite(x) for x in (u, l)) or not u > l > 0:
        raise ValueError('INVALID_PRIOR_BANDS')
    return dict(prior_width_pct=100 * (u-l) / ((u+l)/2),
                upper_opening_pct=100 * (float(b['upper'])-u)/(u-l),
                lower_opening_pct=100 * (l-float(b['lower']))/(u-l))


def select(events, minimum, metric='prior_width_pct'):
    return [e for e in events if e[metric] >= minimum]


def compare(raw):
    old = base.study(raw)
    originals = {}
    for event in raw['events']:
        try:
            f = base.feature(event)
            if base.stamp(f['first_at']) > base.stamp(raw['frozen_at']):
                continue
        except (ValueError, KeyError, TypeError):
            continue
        key = (f['symbol'], f['candle'], f['side'])
        if key not in originals or f['first_at'] < originals[key][0]:
            originals[key] = (f['first_at'], event)
    events = old['events']
    for event in events:
        key = (event['symbol'], event['candle'], event['side'])
        event.update(prior_features(originals[key][1]))
    tables = {}
    for metric in ('prior_width_pct', 'width_pct'):
        rows = []
        for threshold in base.WIDTHS:
            kept = select(events, threshold, metric)
            removed = [e for e in events if e[metric] < threshold]
            rows.append(dict(minimum=threshold, all=base.summarize(kept),
                earlier=base.summarize([e for e in kept if e['partition']=='EARLIER']),
                later=base.summarize([e for e in kept if e['partition']=='LATER']),
                discarded=base.summarize(removed), fast5m=base.summarize(kept,5,'0.1/0.1')))
        tables[metric] = rows
    sensitivity = {}
    for minimum in (.5, .75, 1):
        sensitivity[str(minimum)] = dict(
            by_symbol={s:dict(below=base.summarize([e for e in events if e['symbol']==s and e['prior_width_pct']<minimum]),
                above=base.summarize([e for e in events if e['symbol']==s and e['prior_width_pct']>=minimum])) for s in raw['symbols']},
            by_session_part={name:dict(base=base.summarize([e for e in events if e['opening_exempt']==flag]),
                selected=base.summarize([e for e in events if e['opening_exempt']==flag and e['prior_width_pct']>=minimum]))
                for name,flag in (('FIRST_TWO_CANDLES',True),('REST',False))},
            disagreement=dict(prior_only=base.summarize([e for e in events if e['prior_width_pct']>=minimum>e['width_pct']]),
                signal_only=base.summarize([e for e in events if e['width_pct']>=minimum>e['prior_width_pct']])))
    # Joint snapshot sensitivity, not a replay of waiting for higher expansion.
    joint = [dict(prior_minimum=w, each_band_minimum=a,
        stats=base.summarize([e for e in events if e['prior_width_pct']>=w and
                             min(e['upper_opening_pct'],e['lower_opening_pct'])+1e-9>=a]))
        for w in (0,.5,.75,1) for a in (3,4,5)]
    return dict(protocol=dict(version=1, sequence=['PREVIOUS_COMPLETED_CANDLE_WIDTH','CURRENT_OUTWARD_BREAKOUT_AND_BOTH_BANDS_OPEN'],
        width_definition='100*(upper-lower)/middle', expansion_definition='100*outward_displacement/previous_width',
        baseline_each_band_minimum=3, new_live_filter=False, threshold_selection='NONE_EXPLORATORY_FIXED_GRID'),
        frozen_at=raw['frozen_at'], days=old['days'], split_day=old['split_day'], baseline=old['baseline'],
        rejected=old['rejected'], comparisons=tables, sensitivities=sensitivity, joint_snapshot=joint, events=events,
        limits=old['limits']+['PREVIOUS_COMPLETED_WIDTH_IS_NOT_EXACT_WIDTH_AT_FIRST_INTRABAR_TOUCH',
            'FIRST_CAPTURED_COMPLETE_SIGNAL_DOES_NOT_MEASURE_EACH_BANDS_FIRST_OPENING_TIME',
            'CURRENT_OPENING_RECONSTRUCTION_NOT_USED','NO_OPTIMAL_THRESHOLD_SELECTED'])


def report(result):
    def pct(v): return '-' if v is None else f'{v:.1f}%'
    out = ['<!doctype html><html lang="es"><meta charset="utf-8"><title>Separacion previa y apertura posterior</title>',
        '<style>body{font:16px system-ui;max-width:1100px;margin:35px auto;padding:0 20px;color:#192d41}table{border-collapse:collapse;width:100%;margin:20px 0}td,th{padding:9px;border:1px solid #cad5df;text-align:right}td:first-child,th:first-child{text-align:left}p{line-height:1.6}</style>',
        '<h1>Primero separacion; despues apertura de ambas bandas</h1>',
        '<p>Investigacion sin cambios a REAL. Primera medida: ancho de la ultima vela de 15 minutos terminada, antes de la vela de salida. Segunda: salida desde dentro y apertura hacia afuera de CADA banda, al menos 3% del ancho previo. No exige esperar al cierre de la vela nueva.</p>',
        '<p>Comparacion: alcanzar +0.25% del subyacente antes de -0.25%, en 15 minutos desde la apertura del minuto siguiente al aviso. No mide +10% de una opcion ni el fill real. Historico de senales capturadas, no todas las oportunidades posibles.</p>',
        f'<p>{len(result["events"])} senales; {result["baseline"]["complete"]} con trayectoria completa. Corte temporal: {result["split_day"]}; ambas partes ya exploradas.</p>']
    for metric,title in (('prior_width_pct','Separacion PREVIA: orden solicitado'),('width_pct','Separacion AL AVISO: comparador anterior')):
        out += ['<h2>'+title+'</h2><table><tr><th>Minimo</th><th>Completos</th><th>Objetivo primero</th><th>Parte anterior</th><th>Parte posterior</th><th>Favorables descartados</th></tr>']
        for r in result['comparisons'][metric]:
            out.append(f'<tr><td>{r["minimum"]}%</td><td>{r["all"]["complete"]}</td><td>{pct(r["all"]["target_first_pct"])}</td><td>{pct(r["earlier"]["target_first_pct"])} (n={r["earlier"]["complete"]})</td><td>{pct(r["later"]["target_first_pct"])} (n={r["later"]["complete"]})</td><td>{r["discarded"]["outcomes"].get("TARGET_FIRST",0)}</td></tr>')
        out.append('</table>')
    out += ['<h2>Por compania: separacion previa minima 0.75%</h2><table><tr><th>Simbolo</th><th>Debajo</th><th>Desde 0.75%</th></tr>']
    for s,r in result['sensitivities']['0.75']['by_symbol'].items():
        out.append(f'<tr><td>{html.escape(s)}</td><td>{pct(r["below"]["target_first_pct"])} (n={r["below"]["complete"]})</td><td>{pct(r["above"]["target_first_pct"])} (n={r["above"]["complete"]})</td></tr>')
    out += ['</table><h2>Primeras dos velas frente al resto</h2><pre>',html.escape(json.dumps(result['sensitivities']['0.75']['by_session_part'],indent=2)),'</pre>',
        '<h2>Apertura individual posterior</h2><p>Se comprueba el desplazamiento superior e inferior por separado. Los registros conservan la primera senal completa al 3%, no todos los ticks previos. Exigir 4% o 5% sobre esa foto NO reproduce esperar su primer cruce; no se concluye que aumentar la apertura sea mejor o peor.</p>',
        '<h2>Limites</h2><ul>']
    out += ['<li>'+html.escape(s)+'</li>' for s in result['limits']]
    out.append('</ul></html>')
    return '\n'.join(out)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    data=args.input.read_bytes();result=compare(json.loads(data))
    result['source_sha256']=sha256(data).hexdigest()
    result['script_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    result['base_script_sha256']=sha256(Path(base.__file__).read_bytes()).hexdigest()
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/'analysis.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    (args.out/'playback.html').write_text(report(result),encoding='utf-8')
    print(json.dumps(dict(baseline=result['baseline'],prior_width=result['comparisons']['prior_width_pct'],
        segments=result['sensitivities']['0.75']['by_session_part']),indent=2))


if __name__=='__main__':main()
