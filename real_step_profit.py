"""Pure REAL step-profit policy; persistence/dispatch belong to the ledger/service."""
from copy import deepcopy
from datetime import datetime
from decimal import Decimal,ROUND_CEILING,ROUND_FLOOR

TARGET='STEP10'
LABEL='Ganancia escalonada'
REVISION=2
EARLY_FLOOR_PCT=5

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
    floor=int(state['floor_pct']);newly_armed=False;trigger=False
    if floor<10 and bid>=level(10):
        # No future quote is used to decide whether the first goal continues.
        no_extension=bid<level(10)+tick if tick is not None else bid==level(10)
        if no_extension:
            trigger=True;state['trigger_detail']='FALLBACK10'
        else:floor=10;newly_armed=True
    elif not floor and (bid>=level(EARLY_FLOOR_PCT)+tick if tick is not None else bid>level(EARLY_FLOOR_PCT)):
        # A first touch is not a retracement. Arm only with a real price step
        # beyond the rounded floor; no invented tick when metadata is absent.
        floor=EARLY_FLOOR_PCT;newly_armed=True
    if floor:
        # Constant work even when one quote jumps across many levels.
        if tick is not None:
            below_bid=((bid/tick).to_integral_value(rounding=ROUND_CEILING)-1)*tick
            reached=int(((below_bid/cost-1)*10).to_integral_value(rounding=ROUND_FLOOR))*10
        else:reached=(int(((bid/cost-1)*10).to_integral_value(rounding=ROUND_CEILING))-1)*10
        floor=max(floor,reached)
        floor_price=max(level(floor),Decimal(state['floor_bid']) if state['floor_bid'] else Decimal(0))
        state['floor_pct']=floor;state['floor_bid']=str(floor_price)
        if not newly_armed and bid<=floor_price:trigger=True;state['trigger_detail']='RETRACE'
    if trigger:state['triggered']=True
    return state,'STEP' if trigger else None
