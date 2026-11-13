"""De-identified gold position facts for the chat (2026-11-12 user approval).

Only numbers the trader needs to manage an open position reach the model:
side, size, entry, close price, floating P/L, stop/target and the P/L if the
stop is hit. Account ids, keys and last digits never leave this module. Values
are Decimal strings; nothing is estimated when the broker did not report it.
"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import re

ENVIRONMENTS = {'live': 'LIVE（真實資金）', 'demo': 'DEMO（模擬）'}
MAX_POSITIONS = 5
MAX_PENDING = 3
POSITION_WORDS = re.compile(r'持倉|部位|倉位|單子|空單|多單|我的單|出場|平倉|減碼|加碼|續抱|抱單|砍單|停損|停利|浮虧|浮盈|虧損|賺了|虧了|帳戶|掛單|撤單')


def asks_about_positions(question: str) -> bool:
    return bool(POSITION_WORDS.search(str(question)))


def _number(value):
    try:
        number = Decimal(str(value))
        return number if number.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def _text(value, places=2):
    return format(value.quantize(Decimal(1).scaleb(-places)), 'f')


def _held(opened, now):
    try:
        start = datetime.fromisoformat(str(opened).replace('Z', '+00:00')).timestamp()
    except (TypeError, ValueError):
        return '資料不足'
    minutes = int(max(0, now - start) // 60)
    return f'{minutes // 60}小時{minutes % 60}分' if minutes >= 60 else f'{minutes}分'


def position_facts(snapshot: dict, *, now: float) -> list[dict]:
    environment = ENVIRONMENTS.get(snapshot.get('environment'), '券商')
    account = snapshot.get('account') or {}
    if account.get('status') != 'CURRENT':
        return [dict(id='position.summary', text='{{pos_env_state}}帳戶持倉：{{pos_status_state}}。不能當成沒有持倉。',
                     values=dict(pos_env_state=environment, pos_status_state='帳戶資料未就緒，暫時讀不到持倉'))]
    quote = snapshot.get('quote') or {}
    bid, ask = _number(quote.get('bid')), _number(quote.get('ask'))
    positions = list(account.get('positions') or [])
    pending = [o for o in account.get('pending_orders') or [] if o.get('intent', 'OPEN') == 'OPEN']
    facts = []
    lots = {'BUY': Decimal(0), 'SELL': Decimal(0)}
    for n, p in enumerate(positions[:MAX_POSITIONS], 1):
        key = f'pos{n}'
        side = p.get('side')
        sign = Decimal(1) if side == 'BUY' else Decimal(-1)
        entry, sl, tp = _number(p.get('entry')), _number(p.get('sl')), _number(p.get('tp'))
        ounces, lot = _number(p.get('volume_units')), _number(p.get('lot'))
        if lot is not None and side in lots:
            lots[side] += lot
        mark = bid if side == 'BUY' else ask           # the price this position closes at
        pnl = _number(p.get('net_pnl'))
        values = {
            f'{key}_side_state': '多單' if side == 'BUY' else '空單',
            f'{key}_lot': p.get('lot') or '資料不足',
            f'{key}_entry': p.get('entry') or '資料不足',
            f'{key}_mark': _text(mark) if mark is not None else '報價未就緒',
            f'{key}_pnl': _text(pnl) if pnl is not None else '資料不足',
            f'{key}_pnl_state': '目前資料不足' if pnl is None else '浮盈' if pnl > 0 else '浮虧' if pnl < 0 else '持平',
            f'{key}_sl': p.get('sl') or '未設定',
            f'{key}_tp': p.get('tp') or '未設定',
            f'{key}_held': _held(p.get('opened_at_utc'), now) if p.get('opened_at_utc') else '資料不足',
        }
        if sl is None:
            values[f'{key}_stop_pnl'] = '未設停損，損失沒有上限'
            values[f'{key}_stop_distance'] = '未設停損'
        else:
            values[f'{key}_stop_pnl'] = (_text((sl - entry) * ounces * sign)
                                         if entry is not None and ounces is not None else '資料不足')
            values[f'{key}_stop_distance'] = _text(abs(mark - sl)) if mark is not None else '報價未就緒'
        facts.append(dict(id=f'position.{n}', text=(
            '持倉{{' + key + '_side_state}}{{' + key + '_lot}}手：進場價{{' + key + '_entry}}，目前平倉價{{' + key + '_mark}}，'
            '浮動盈虧{{' + key + '_pnl}} USD（{{' + key + '_pnl_state}}）；停損{{' + key + '_sl}}、停利{{' + key + '_tp}}；'
            '若觸及停損，這筆總損益約{{' + key + '_stop_pnl}} USD，距停損{{' + key + '_stop_distance}}美元／盎司；持有{{' + key + '_held}}。'
            '損益未含之後的隔夜費與滑價。'), values=values))
    for n, o in enumerate(pending[:MAX_PENDING], 1):
        key = f'pend{n}'
        facts.append(dict(id=f'position.pending{n}', text=(
            '掛單：{{' + key + '_side_state}}{{' + key + '_lot}}手{{' + key + '_type_state}}，價格{{' + key + '_price}}，'
            '停損{{' + key + '_sl}}、停利{{' + key + '_tp}}。'),
            values={f'{key}_side_state': '做多' if o.get('side') == 'BUY' else '做空',
                    f'{key}_lot': o.get('lot') or '資料不足',
                    f'{key}_type_state': {'LIMIT': '限價', 'STOP': '停止單'}.get(o.get('order_type'), '委託'),
                    f'{key}_price': o.get('limit_price') or o.get('stop_price') or '資料不足',
                    f'{key}_sl': o.get('sl') or '未設定', f'{key}_tp': o.get('tp') or '未設定'}))
    total = _number(account.get('xau_net_unrealized_pnl'))
    other = max(0, int(account.get('all_positions_count') or 0) - len(positions))
    summary = dict(id='position.summary', text=(
        '{{pos_env_state}}帳戶黃金持倉{{pos_count}}筆（多單{{pos_buy_lots}}手、空單{{pos_sell_lots}}手），'
        '黃金浮動盈虧合計{{pos_total_pnl}} USD；掛單{{pos_pending_count}}筆；其他商品持倉{{pos_other_count}}筆。'),
        values=dict(pos_env_state=environment, pos_count=str(len(positions)),
                    pos_buy_lots=format(lots['BUY'].normalize(), 'f') if lots['BUY'] else '0',
                    pos_sell_lots=format(lots['SELL'].normalize(), 'f') if lots['SELL'] else '0',
                    pos_total_pnl=_text(total) if total is not None else '資料不足',
                    pos_pending_count=str(len(pending)), pos_other_count=str(other)))
    return [summary] + facts
