"""Reference execution markers. Call only after ledger validation, never rank."""
from decimal import Decimal, InvalidOperation

from .trade_result import trade_result

# 2026-11-17: markers sit on the ledger fill price, not above/below the bar, and
# the arrow follows the trade side (a SELL entry points down, its exit points up).
ARROWS = {('BUY', 'ENTRY'): ('arrowUp', 'atPriceBottom'), ('BUY', 'CLOSE'): ('arrowDown', 'atPriceTop'),
          ('SELL', 'ENTRY'): ('arrowDown', 'atPriceTop'), ('SELL', 'CLOSE'): ('arrowUp', 'atPriceBottom')}


def _inside(bar, price):
    """Whether a ledger price lies within that reference bar's low..high."""
    try:
        value = Decimal(str(price))
        return Decimal(str(bar['low'])) <= value <= Decimal(str(bar['high']))
    except (KeyError, TypeError, ValueError, InvalidOperation):
        return None


def execution_overlay(source,profile,bars,*,cutoff):
    opened,closed=profile.get('reference_open_utc'),profile.get('reference_close_utc')
    value=dict(status='UNAVAILABLE',markers=[],result=trade_result(source),clock_status='UNKNOWN',
               alignment='PROJECT_REFERENCE',reason='沒有可追溯的已完成參考進出時點。')
    if (type(opened) is not int or type(closed) is not int or closed<opened or
        profile.get('as_of')!=opened or profile.get('reference_clock_basis') not in ('source_model_scenario','ledger_price_hypothesis') or
        type(cutoff) not in (int,float) or closed>cutoff):return value
    available={b['time']:b for b in bars if type(b.get('time')) is int and b['time']+300<=cutoff}
    result=value['result'];side=source.get('side')
    prices={'ENTRY':result.get('entry_price'),'CLOSE':result.get('exit_price')} if result.get('status')=='AVAILABLE' else {}
    markers=[]
    for action,t,label,color in [('ENTRY',opened,'進場參考','#1ca88b'),('CLOSE',closed,'平倉參考','#d16b72')]:
        floor=t//300*300
        if floor not in available:continue
        price=prices.get(action)
        shape,position=ARROWS.get((side,action),('arrowUp' if action=='ENTRY' else 'arrowDown','belowBar' if action=='ENTRY' else 'aboveBar'))
        if price is None:position='belowBar' if position=='atPriceBottom' else 'aboveBar' if position=='atPriceTop' else position
        markers.append(dict(time=floor,executed_at=t,position=position,
            color=color,shape=shape,text=label,
            action=action,price=price,price_inside_bar=_inside(available[floor],price) if price is not None else None,
            id='reference-'+action.lower(),side=side))
    return dict(value,status='AVAILABLE',markers=markers,opened_at=opened,closed_at=closed,
                reason='原單時間模型的參考棒；非整棒進場所在棒在當時尚未收盤，僅供事後觀看。')
