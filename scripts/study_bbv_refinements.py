"""Three fixed causal BBV hypotheses; no execution imports or activation."""
import argparse
from hashlib import sha256
import html
import json
import math
from pathlib import Path
from scripts import study_bbv_precision as bbv


def impulse_pct(original):
    b=original['band_expansion']
    width=float(b['previous_upper'])-float(b['previous_lower'])
    sign=1 if original['side']=='SUPERIOR' else -1 if original['side']=='INFERIOR' else 0
    if width<=0 or not sign:raise ValueError('INVALID_IMPULSE')
    value=100*sign*(float(original['price'])-float(original['opening']))/width
    if not math.isfinite(value):raise ValueError('INVALID_IMPULSE')
    return value


def qualifies(event, policy):
    if policy=='BASE':return True
    if policy=='EXPOSURE_MAX5':return event['exposure_pct']<=5
    if policy=='IMPULSE_MIN25':return event['impulse_pct']>=25
    if policy=='BOTH_ALREADY5':return event['expansion_pct']+1e-9>=5
    raise ValueError('UNKNOWN_POLICY')


def study(raw):
    result=bbv.study(raw)
    selected=[e for e in result['events'] if e['prior_width_pct']>=.75]
    originals={}
    for original in raw['events']:
        try:
            e=bbv.base.feature(original)
        except (KeyError,TypeError,ValueError):continue
        originals[(e['symbol'],e['candle'],e['side'],e['first_at'])]=original
    for e in selected:
        e['impulse_pct']=impulse_pct(originals[(e['symbol'],e['candle'],e['side'],e['first_at'])])
    policies={}
    for policy in ('BASE','EXPOSURE_MAX5','IMPULSE_MIN25','BOTH_ALREADY5'):
        kept=[e for e in selected if qualifies(e,policy)]
        removed=[e for e in selected if not qualifies(e,policy)]
        policies[policy]=dict(all=bbv.group(kept),discarded=bbv.group(removed),
            earlier=bbv.group([e for e in kept if e['partition']=='EARLIER']),
            later=bbv.group([e for e in kept if e['partition']=='LATER']),
            first_two=bbv.group([e for e in kept if e['opening_exempt']]),
            rest=bbv.group([e for e in kept if not e['opening_exempt']]),
            first_observed_daily=bbv.group(bbv.first_daily(kept)))
    return dict(strategy='ACTIVE_BBV_INSIDE_OUT_NOT_ORB',
        protocol=dict(fixed_hypotheses=list(policies),combinations_tested=False,
            threshold_tuning=False,activation=False,
            impulse='100*direction*(signal_price-official_open)/previous_band_width',
            exposure='100*distance_outside_current_band/current_width',
            both_already5='FIRST_RECORDED3_SNAPSHOT_NOT_WAIT_FOR5',
            outcome='UNDERLYING_PLUS025_BEFORE_MINUS025_15MIN_FROM_NEXT_MINUTE_OPEN'),
        policies=policies,events=selected,limits=result['limits']+[
            'HYPOTHESES_TESTED_ON_PREVIOUSLY_EXAMINED_HISTORY_NO_INDEPENDENT_HOLDOUT',
            'HIGHER_RATE_MAY_DISCARD_GOOD_SIGNALS_OR_CHANGE_FIRST_COMPANY',
            'NO_RULE_ENABLED_NO_WAIT_FOR_MORE_PRICE_OR_EXPANSION'])


def main():
    p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    data=args.input.read_bytes();r=study(json.loads(data))
    r['source_sha256']=sha256(data).hexdigest()
    r['script_sha256']=sha256(Path(__file__).read_bytes()).hexdigest()
    args.out.mkdir(parents=True,exist_ok=True)
    (args.out/'analysis.json').write_text(json.dumps(r,indent=2),encoding='utf-8')
    summary={name:{part:{'n':value['15']['complete'],'pct':value['15']['target_first_pct'],
                        'outcomes':value['15']['outcomes']} for part,value in groups.items()}
             for name,groups in r['policies'].items()}
    (args.out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    labels=dict(BASE='Regla activa',EXPOSURE_MAX5='Precio cercano: fuera hasta 5% del ancho',
                IMPULSE_MIN25='Recorrido desde apertura >=25% del ancho previo',
                BOTH_ALREADY5='Ambas bandas ya >=5% en la primera captura')
    lines=['<!doctype html><html lang="es"><meta charset="utf-8"><title>Mejoras en estudio de BBV activa</title>',
           '<style>body{font:16px system-ui;max-width:1100px;margin:35px auto;padding:20px}table{border-collapse:collapse}td,th{padding:10px;border:1px solid #ccc}p{line-height:1.6}</style>',
           '<h1>Mejoras en estudio de nuestra estrategia ACTIVA</h1>',
           '<p>Se conserva salida desde dentro de Bollinger, separacion previa 0,75% y apertura de cada banda 3%. Ninguna hipotesis nueva esta activada. Comparacion exploratoria de la misma muestra ya estudiada, sin optimizar umbrales ni combinaciones.</p>',
           '<p>Resultado: +0,25% del SUBYACENTE antes de -0,25%, en 15 minutos desde el open del minuto siguiente. No es ganancia de opciones. Cercania5% significa distancia del precio a la banda dividida por el ancho entre bandas, no 5% de ganancia.</p>',
           '<table><tr><th>Hipotesis</th><th>Casos completos</th><th>Favorables</th><th>Anterior</th><th>Posterior</th><th>Favorables descartados</th></tr>']
    def fmt(stat):
        return '-' if stat['pct'] is None else f'{stat["pct"]:.1f}% (n={stat["n"]})'
    for name,groups in summary.items():
        lines.append(f'<tr><td>{html.escape(labels[name])}</td><td>{groups["all"]["n"]}</td><td>{fmt(groups["all"])}</td><td>{fmt(groups["earlier"])}</td><td>{fmt(groups["later"])}</td><td>{groups["discarded"]["outcomes"].get("TARGET_FIRST",0)}</td></tr>')
    lines+=['</table><h2>Lectura practica</h2>',
            '<p>La cercania a la banda es una candidata para observacion. Aumenta la proporcion en esta muestra, pero descarta nueve movimientos favorables y en primera senal diaria mantiene ocho favorables de trece completos. No demuestra mejora de rentabilidad ni justifica un bloqueo nuevo.</p>',
            '<p>Exigir mayor recorrido desde apertura no mejora la referencia. La fila de apertura5% es solo una foto del primer aviso3%: un caso no permite evaluar esperar al primer cruce5%. Conservar entrada inmediata al cumplirse la regla actual, sin esperar recorridos/aperturas mayores.</p>',
            '<p>Siguiente comparacion prospectiva: cercania al primer aviso, tiempo de compra y Bid/Ask del contrato, sin cambiar admision. Cobertura faltante es desconocida, no ausencia de oportunidad.</p><ul>']
    lines.extend('<li>'+html.escape(x)+'</li>' for x in r['limits'])
    (args.out/'REPORT.html').write_text('\n'.join(lines+['</ul></html>']),encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
