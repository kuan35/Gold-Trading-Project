from datetime import datetime,timedelta,timezone
from types import SimpleNamespace as N
from copy import deepcopy
from decimal import Decimal
import ast
from pathlib import Path
import pytest

from scripts import ctrader_account_payloads as payload


class Proto(N):
    def HasField(self,name):return hasattr(self,name) and getattr(self,name) is not None


def test_broker_pnl_preserves_sign_and_precision_in_account_currency():
    a={'balance':'10000.00','currency':'EUR','positions':[{'id':'1'},{'id':'2'}]}
    rows=[Proto(positionId=1,grossUnrealizedPnL=123456,netUnrealizedPnL=112345),
          Proto(positionId=2,grossUnrealizedPnL=-98765,netUnrealizedPnL=-99999)]
    r=payload.apply_unrealized(a,rows,4,{'1','2'},'2026-10-21T00:00:00+00:00')
    assert r['positions'][0]['net_pnl']=='11.2345'
    assert r['positions'][1]['net_pnl']=='-9.9999'
    assert r['net_unrealized_pnl']=='1.2346' and r['equity']=='10001.2346'
    assert r['currency']=='EUR' and r['pnl_status']=='CURRENT'
    assert 'net_pnl' not in a['positions'][0]


def test_missing_pnl_row_does_not_become_zero_or_confirm_wrong_equity():
    a={'balance':'100','currency':'USD','positions':[{'id':'1'},{'id':'2'}]}
    r=payload.apply_unrealized(a,[Proto(positionId=1,grossUnrealizedPnL=10,netUnrealizedPnL=8)],2,{'1','2'},'now')
    assert r['positions'][1]['net_pnl'] is None
    assert r['equity'] is None and r['pnl_status']=='INCOMPLETE'


def test_xau_positions_and_pending_use_broker_contract_size_and_whitelisted_fields():
    td=Proto(symbolId=4,tradeSide=2,volume=1250,openTimestamp=1800000000000,comment='private')
    p=Proto(positionId=91,tradeData=td,price=4000.5,stopLoss=4010.0)
    rows=payload.decode_positions([p],4,10000)
    assert rows[0]['lot']=='0.125' and rows[0]['volume_units']=='12.50'
    assert rows[0]['side']=='SELL' and rows[0]['tp'] is None
    assert 'private' not in str(rows)
    assert payload.decode_positions([p],8,10000)==[]


@pytest.mark.parametrize('raw,digits,expected', [(123456,4,'12.3456'), (0,2,'0.00'),
    (-100,2,'-1.00'), (123,None,None), (None,2,None), (123,13,None)])
def test_position_margin_uses_its_own_explicit_precision_never_guesses_cents(raw,digits,expected):
    p=Proto(positionId=91,tradeData=Proto(symbolId=4,tradeSide=1,volume=100),
        usedMargin=raw,moneyDigits=digits)
    row=payload.decode_positions([p],4,10000)[0]
    assert row['used_margin']==expected
    assert row['used_margin_source']==('BROKER_POSITION' if expected is not None else 'UNAVAILABLE')


def test_history_is_actual_execution_not_requested_volume_and_money_uses_own_precision():
    td=Proto(symbolId=4,tradeSide=1,volume=5000,openTimestamp=1800000000000)
    order=Proto(orderId=7,tradeData=td,orderType=2,orderStatus=2,executedVolume=2500,
        executionPrice=4001.25,clientOrderId='gd-example',utcLastUpdateTimestamp=1800000001000)
    r=payload.decode_order(order,4,10000)
    assert r['lot']=='0.5' and r['filled_lot']=='0.25' and r['status']=='FILLED'
    assert r['stop_price'] is None
    order.stopPrice=4010.25
    assert payload.decode_order(order,4,10000)['stop_price']=='4010.25'
    close=Proto(grossProfit=-12345,swap=10,commission=-50,moneyDigits=3)
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=2,
        filledVolume=2500,executionPrice=4000.1,executionTimestamp=1800000002000,
        dealStatus=2,closePositionDetail=close)
    d=payload.decode_deal(deal,4,10000)
    assert d['lot']=='0.25' and d['realized_gross_pnl']=='-12.345'
    assert d['swap']=='0.010' and d['commission']=='-0.050'
    assert d['role']=='CLOSE' and 'net_pnl' not in d


def test_orders_and_deals_carry_the_environment_they_came_from():
    # 2026-11-23: a LIVE pending order was listed with the DEMO source label.
    td=Proto(symbolId=4,tradeSide=2,volume=200,openTimestamp=1800000000000)
    order=Proto(orderId=7,tradeData=td,orderType=2,orderStatus=1,limitPrice=3590.2)
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=2,filledVolume=200,
        executionPrice=3590.2,executionTimestamp=1800000002000,dealStatus=2)
    assert payload.account_source(False)=='ctrader_demo_xauusd' and payload.account_source(True)=='ctrader_live_xauusd'
    assert payload.decode_order(order,4,10000)['source']=='ctrader_demo_xauusd'
    assert payload.decode_deal(deal,4,10000)['source']=='ctrader_demo_xauusd'
    live=payload.account_source(True)
    assert payload.decode_order(order,4,10000,live)['source']=='ctrader_live_xauusd'
    assert payload.decode_deal(deal,4,10000,live)['source']=='ctrader_live_xauusd'


def test_the_stream_labels_account_rows_with_its_own_environment():
    source=Path(__file__).resolve().parents[2].joinpath('scripts','stream_ctrader_demo.py').read_text(encoding='utf-8')
    assert 'account_label=account_source(is_live)' in source
    assert "decode_order(o,symbol_id,symbol_rules['lot_size_cents'],account_label)" in source
    assert "decode(item,symbol_id,symbol_rules['lot_size_cents'],account_label)" in source


def test_parent_marks_pnl_stale_independently_of_fresh_account_and_tick():
    from backend.demo_market_stream import DemoMarketStream
    stream=DemoMarketStream();stream._start=lambda:None;stream._status='CONNECTED'
    now=datetime.now(timezone.utc)
    stream._account={'status':'CURRENT','updated_at_utc':now.isoformat(),'positions':[{'id':'1','net_pnl':'5'}],
        'pnl_status':'CURRENT','pnl_updated_at_utc':(now-timedelta(seconds=20)).isoformat()}
    a=stream.snapshot()['account']
    assert a['status']=='CURRENT' and a['pnl_status']=='STALE'
    stream._status='DISCONNECTED'
    assert stream.snapshot()['account']['status']=='STALE'


def test_history_restores_status_after_restart_without_resending():
    from backend.demo_market_stream import DemoMarketStream
    stream=DemoMarketStream()
    stream._history={'broker_orders':{'status':'CURRENT','items':[
        {'client_order_id':'gd-saved','order_id':'12','status':'FILLED','execution_price':'4000.25'}]}}
    assert stream.order_status('gd-saved')['status']=='FILLED'
    assert stream.order_status('gd-other') is None
    assert stream._process is None


def test_entry_deal_preserves_its_commission():
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=1,
        filledVolume=1000,dealStatus=2,commission=-123,moneyDigits=2)
    row=payload.decode_deal(deal,4,10000)
    assert row['commission']=='-1.23' and row['realized_gross_pnl'] is None


@pytest.mark.parametrize('closing_side,entry,exit,expected', [(2, '4000', '4020', '0.5'), (1, '4000', '3980', '0.5')])
@pytest.mark.parametrize('status', [2,3])
def test_closed_deal_return_uses_actual_entry_and_exit_ignoring_commission_and_leverage(closing_side,entry,exit,expected,status):
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=closing_side,
        filledVolume=1000,dealStatus=status,executionPrice=exit,
        closePositionDetail=Proto(entryPrice=entry,grossProfit=123,commission=-999,moneyDigits=2))
    row=payload.decode_deal(deal,4,10000)
    assert row['position_entry_price']==entry
    assert row['original_side']==('BUY' if closing_side==2 else 'SELL')
    assert Decimal(row['price_return_pct'])==Decimal(expected)
    assert 'margin_roi_pct' not in row


@pytest.mark.parametrize('entry,exit,status,volume', [(None,'4020',2,1000), ('0','4020',2,1000),
    ('NaN','4020',2,1000), ('4000',None,2,1000), ('4000','Infinity',2,1000),
    ('4000','4020',4,1000), ('4000','4020',2,0)])
def test_invalid_or_unfilled_close_does_not_make_a_historical_return(entry,exit,status,volume):
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=2,
        filledVolume=volume,dealStatus=status,executionPrice=exit,
        closePositionDetail=Proto(entryPrice=entry,grossProfit=123))
    assert payload.decode_deal(deal,4,10000)['price_return_pct'] is None


def test_open_deal_does_not_claim_a_realized_price_return():
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=1,
        filledVolume=1000,dealStatus=2,executionPrice='4000')
    row=payload.decode_deal(deal,4,10000)
    assert row['price_return_pct'] is None and row['position_entry_price'] is None
    assert row['original_side'] is None


def test_old_pnl_reply_is_not_applied_to_a_reconciled_position_volume():
    # Exercise the real callback body without importing the SDK or opening sockets.
    tree=ast.parse(Path('scripts/stream_ctrader_demo.py').read_text(encoding='utf-8'))
    run=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='run')
    callback=next(n for n in run.body if isinstance(n,ast.FunctionDef) and n.name=='pnl_received')
    refreshed=[]
    account={'positions':[{'id':'1','lot':'0.20'}]}
    scope={'pending':{'pnl':True},'account_generation':2,'account':account,
        'refresh_pnl':lambda:refreshed.append(True)}
    exec(compile(ast.Module(body=[callback],type_ignores=[]),'callback','exec'),scope)
    scope['pnl_received'](object(),1)
    assert account=={'positions':[{'id':'1','lot':'0.20'}]}
    assert refreshed==[True] and scope['pending']['pnl'] is False


def test_a_close_deal_carries_the_broker_balance_after_it():
    # 2026-11-23: per-trade return % needs the balance the broker reports with each close.
    close=Proto(grossProfit=-202,swap=0,commission=0,moneyDigits=2,balance=9798,entryPrice=3616.46)
    deal=Proto(dealId=8,orderId=7,positionId=9,symbolId=4,tradeSide=2,filledVolume=100,
        executionPrice=3614.44,executionTimestamp=1800000002000,dealStatus=2,closePositionDetail=close)
    assert payload.decode_deal(deal,4,10000)['balance_after']=='97.98'
    opening=Proto(dealId=9,orderId=8,positionId=9,symbolId=4,tradeSide=1,filledVolume=100,
        executionPrice=3616.46,executionTimestamp=1800000001000,dealStatus=2)
    assert payload.decode_deal(opening,4,10000)['balance_after'] is None
