"""Pure REAL step-profit policy; persistence/dispatch belong to the ledger/service."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR

TARGET='STEP10'
LABEL='Ganancia escalonada'
REVISION=5
EARLY_FLOOR_PCT=5
BREAKEVEN_ACTIVATION_PCT=Decimal('2.5')

def advance(previous,*,cost,bid,quote_at,increment=None):
    cost=Decimal(str(cost));bid=Decimal(str(bid))
    if not cost.is_finite() or not bid.is_finite() or cost<=0 or bid<=0:
        raise ValueError('STEP_PRICE_INVALID')
    stamp=datetime.fromisoformat(quote_at)
    if stamp.tzinfo is None:raise ValueError('STEP_TIMEZONE_REQUIRED')
    tick=Decimal(str(increment)) if increment is not None else None
    if tick is not None and (not tick.is_finite() or tick<=0):raise ValueError('STEP_INCREMENT_INVALID')
    state=deepcopy(previous) if previous else dict(revision=REVISION,entry_cost=str(cost),floor_pct=0,
        floor_bid=None,peak_bid=str(bid),last_quote_at=None,triggered=False,
        increment=str(tick) if tick is not None else None)
    # Freeze the activation grid: reconnecting must not lower a saved floor.
    if state.get('increment') is not None:tick=Decimal(state['increment'])
    if Decimal(state['entry_cost'])!=cost:raise ValueError('STEP_ENTRY_COST_CHANGED')
    if state['last_quote_at'] and stamp<=datetime.fromisoformat(state['last_quote_at']):return state,None
    if state['triggered']:return state,'STEP'
    state['revision']=REVISION
    def level(percent):
        price=cost*(1+Decimal(percent)/100)
        return (price/tick).to_integral_value(rounding=ROUND_CEILING)*tick if tick is not None else price
    state['last_quote_at']=quote_at
    state['peak_bid']=str(max(Decimal(state['peak_bid']),bid))
    floor=int(state['floor_pct']);was_armed=state.get('floor_bid') is not None;trigger=False
    armed=was_armed
    # Zero is a real protected floor; None alone means protection is unarmed.
    if not armed and bid>cost*(1+BREAKEVEN_ACTIVATION_PCT/100):armed=True
    if bid>=level(10):
        armed=True;floor=max(floor,EARLY_FLOOR_PCT)
    if armed:
        # Constant work even when one quote jumps across many levels.
        reached=int(((bid-cost)*20/cost).to_integral_value(rounding=ROUND_FLOOR))*5
        # Qualify the reached percentage on the frozen executable grid.
        # +10 -> +5, +15 -> +10, +20 -> +15, ...; never retro-arm
        # from an old peak and never lower an already persisted floor.
        if bid<level(reached):reached-=5
        if reached>=10:floor=max(floor,reached-5)
        floor_price=max(level(floor),Decimal(state['floor_bid']) if state['floor_bid'] else Decimal(0))
        state['floor_pct']=floor;state['floor_bid']=str(floor_price)
        # Coarse grids can put a newly raised floor at the observed peak.
        # Repeated peak quotes are not a retracement, even after persistence.
        if was_armed and bid<Decimal(state['peak_bid']) and bid<=floor_price:
            trigger=True;state['trigger_detail']='RETRACE'
    if trigger:state['triggered']=True
    return state,'STEP' if trigger else None
