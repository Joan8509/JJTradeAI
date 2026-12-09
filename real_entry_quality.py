"""Local REAL-entry qualification after the existing strategy is validated.

No signal clock, network, permission, timer or order side effects. Opening
exemption follows the official 15m candle, not the time a request is inspected.
"""
from datetime import datetime
from decimal import Decimal,InvalidOperation
from zoneinfo import ZoneInfo

REVISION=1
NY=ZoneInfo('America/New_York')
POST_OPENING_MINIMUM_PCT=Decimal('0.75')


def minimum_pct(value):
    try:
        result=Decimal(str(value))
        if not result.is_finite() or not 0<result<=100:raise ValueError
        return result
    except (InvalidOperation,TypeError,ValueError):raise ValueError('ENTRY_QUALITY_CONFIGURATION_INVALID') from None


def measure(tick,minimum):
    try:
        required=minimum_pct(minimum)
        candle=datetime.fromisoformat(tick['signal']['candle'].replace('Z','+00:00'))
        if candle.tzinfo is None or candle.utcoffset() is None:raise ValueError
        local=candle.astimezone(NY)
        if local.minute%15 or local.second or local.microsecond:raise ValueError
        side=tick['signal']['side'];g=tick['geometry']
        price,upper,lower=(Decimal(str(g[k])) for k in ('price','upper','lower'))
        if not all(v.is_finite() for v in (price,upper,lower)) or upper<=lower:raise ValueError
        if side=='SUPERIOR':distance=price-upper
        elif side=='INFERIOR':distance=lower-price
        else:raise ValueError
        if distance<=0:raise ValueError
        exempt=local.weekday()<5 and local.hour==9 and local.minute in (30,45)
        applied=Decimal(0) if exempt else required
        pct=100*distance/(upper-lower)
        return dict(revision=REVISION,minimum_pct=str(applied),exposure_pct=str(pct),
            opening_exempt=exempt,passes=pct>=applied,candle=candle.isoformat())
    except (KeyError,AttributeError,TypeError,ValueError,InvalidOperation):
        raise ValueError('ENTRY_QUALITY_GEOMETRY_INVALID') from None
