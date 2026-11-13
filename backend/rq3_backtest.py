"""RQ3 comparison on one common footing (2026-11-13).

Every row is measured per 0.01 lot (= 1 oz of XAUUSD), so a USD figure is also
"USD per 0.01 lot" and DEMO/LIVE account sizes never enter the comparison.
Return % divides by the price of 1 oz at the start of the period (an unlevered
price return). Strategy rules are fixed before the experiment week; signals use
only closed 5-minute bars and fill at the next bar's open, with one round-trip
cost per trade. These are historical descriptions, not forecasts.
"""
from __future__ import annotations

from decimal import Decimal as D
from math import comb

from .case_statistics import wilson

PARAMETERS = dict(ma=(20, 60), donchian=(20, 10))
SENSITIVITY = dict(ma=((10, 30), (20, 60), (50, 200)), donchian=((10, 5), (20, 10), (55, 20)))
SHADOW_MAX_BARS = 48  # a system-alone bracket left open after 4 hours closes at that bar's close


def bars_from(rows) -> list[dict]:
    out = []
    for row in sorted(rows, key=lambda r: r['time']):
        out.append(dict(time=int(row['time']), **{k: D(str(row[k])) for k in ('open', 'high', 'low', 'close')}))
    return out


def trade(side, entry_time, entry, exit_time, exit, cost, stop=None, note=None) -> dict:
    sign = 1 if side == 'BUY' else -1
    pnl = (exit - entry) * sign - cost
    risk = abs(entry - stop) if stop is not None else None
    return dict(side=side, entry_time=entry_time, entry=entry, exit_time=exit_time, exit=exit, pnl=pnl,
                r=(pnl / risk) if risk else None, note=note)


def run_positions(bars, desired, cost) -> list[dict]:
    """desired(i) -> -1/0/+1 decided at bar i's close; filled at bar i+1's open."""
    trades, position, entry, entry_time = [], 0, None, None
    for i in range(len(bars) - 1):
        want = desired(i)
        if want == position:
            continue
        fill = bars[i + 1]
        if position:
            trades.append(trade('BUY' if position > 0 else 'SELL', entry_time, entry, fill['time'], fill['open'], cost))
        position, entry, entry_time = want, fill['open'], fill['time']
    if position and bars:
        last = bars[-1]
        trades.append(trade('BUY' if position > 0 else 'SELL', entry_time, entry, last['time'] + 300, last['close'], cost,
                            note='期末平倉'))
    return trades


def buy_and_hold(bars, cost):
    return [trade('BUY', bars[0]['time'], bars[0]['open'], bars[-1]['time'] + 300, bars[-1]['close'], cost)] if bars else []


def ma_cross(bars, cost, fast, slow):
    closes = [b['close'] for b in bars]
    state = {'pos': 0}

    def desired(i):
        if i + 1 >= slow:
            f = sum(closes[i + 1 - fast:i + 1]) / fast
            s = sum(closes[i + 1 - slow:i + 1]) / slow
            if f > s:
                state['pos'] = 1
            elif f < s:
                state['pos'] = -1
        return state['pos']
    return run_positions(bars, desired, cost)


def donchian(bars, cost, entry_n, exit_n):
    state = {'pos': 0}

    def desired(i):
        if i < entry_n:
            return 0
        close = bars[i]['close']
        upper = max(b['high'] for b in bars[i - entry_n:i])
        lower = min(b['low'] for b in bars[i - entry_n:i])
        exit_low = min(b['low'] for b in bars[i - exit_n:i])
        exit_high = max(b['high'] for b in bars[i - exit_n:i])
        pos = state['pos']
        if pos > 0 and close < exit_low:
            pos = 0
        elif pos < 0 and close > exit_high:
            pos = 0
        if close > upper:
            pos = 1
        elif close < lower:
            pos = -1
        state['pos'] = pos
        return pos
    return run_positions(bars, desired, cost)


def bracket(bars, start_time, side, stop, target, cost, max_bars=SHADOW_MAX_BARS):
    """Enter at the first bar opening at/after start_time; exit at stop/target (stop first
    when one bar touches both, the conservative reading of OHLC) or after max_bars."""
    later = [b for b in bars if b['time'] >= start_time][:max_bars]
    if not later:
        return None
    entry = later[0]['open']
    for bar in later:
        hit_stop = stop is not None and (bar['low'] <= stop if side == 'BUY' else bar['high'] >= stop)
        hit_target = target is not None and (bar['high'] >= target if side == 'BUY' else bar['low'] <= target)
        if hit_stop:
            return trade(side, later[0]['time'], entry, bar['time'] + 300, stop, cost, stop, '停損')
        if hit_target:
            return trade(side, later[0]['time'], entry, bar['time'] + 300, target, cost, stop, '停利')
    return trade(side, later[0]['time'], entry, later[-1]['time'] + 300, later[-1]['close'], cost, stop, '時間到')


def metrics(trades, notional) -> dict:
    ordered = sorted(trades, key=lambda t: (t['exit_time'], t['entry_time']))
    n = len(ordered)
    wins = sum(t['pnl'] > 0 for t in ordered)
    total = sum((t['pnl'] for t in ordered), D(0))
    equity = peak = drawdown = D(0)
    for t in ordered:
        equity += t['pnl']
        peak = max(peak, equity)
        drawdown = max(drawdown, peak - equity)
    rs = [t['r'] for t in ordered if t.get('r') is not None]
    low, high = wilson(wins, n) if n else (None, None)
    q = lambda v, places='0.01': str(v.quantize(D(places))) if v is not None else None
    return dict(trades=n, wins=wins, win_rate_pct=q(D(wins) * 100 / n, '0.1') if n else None,
                win_ci_pct=[low, high] if n else None, total_usd_per_001_lot=q(total),
                return_pct=q(total * 100 / notional, '0.001') if notional else None,
                max_drawdown_usd_per_001_lot=q(drawdown),
                max_drawdown_pct=q(drawdown * 100 / notional, '0.001') if notional else None,
                mean_r=q(sum(rs, D(0)) / len(rs)) if rs else None, total_r=q(sum(rs, D(0))) if rs else None,
                r_trades=len(rs), small_sample=n < 10)


def sign_test(differences) -> dict:
    """Exact two-sided sign test on paired differences; ties are dropped."""
    better = sum(d > 0 for d in differences)
    worse = sum(d < 0 for d in differences)
    n = better + worse
    if not n:
        return dict(better=better, worse=worse, ties=len(differences), p_value=None)
    k = min(better, worse)
    p = min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)
    return dict(better=better, worse=worse, ties=len(differences) - n, p_value=round(p, 4))
