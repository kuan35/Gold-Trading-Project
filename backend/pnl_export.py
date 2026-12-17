"""Closed-trade P&L export from the broker's own deal history (owner request 2026-11-23).

Money stays Decimal and is written as decimal strings. Rows come only from broker close deals,
so the export never mixes replay fills or synthetic data with real broker records.
"""
import csv
import io
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

TAIPEI = timezone(timedelta(hours=8))
COLUMNS = (('closed_at_taipei', '平倉時間(台灣)'), ('closed_at_utc', '平倉時間(UTC)'), ('side', '原持倉方向'),
           ('lot', '手數'), ('entry_price', '進場價'), ('exit_price', '出場價'), ('gross_pnl', '毛損益'),
           ('commission', '佣金'), ('swap', '隔夜費'), ('net_pnl', '淨損益'), ('cumulative_net', '累計淨損益'),
           ('balance_before', '平倉前餘額'), ('balance_after', '平倉後餘額'), ('return_pct', '單筆報酬%'),
           ('cumulative_return_pct', '累計報酬%'), ('position_id', '部位編號'), ('source', '資料來源'))
DAILY_COLUMNS = (('date', '日期(台灣)'), ('trades', '筆數'), ('wins', '勝'), ('losses', '敗'), ('net', '淨損益'),
                 ('start_balance', '當日起始餘額'), ('return_pct', '當日報酬%'))
BALANCE_SOURCE = {'BROKER_DEAL': '券商平倉回報', 'DERIVED_FROM_CURRENT_BALANCE': '由目前餘額回推（假設期間無出入金）',
                  'UNAVAILABLE': '無法取得'}
SIDES = {'BUY': '做多', 'SELL': '做空'}
RESULTS = {'WIN': '獲利', 'LOSS': '虧損'}


def _utc(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    except ValueError:
        return None
    return parsed.astimezone(timezone.utc) if parsed.tzinfo else None


def _money(value):
    try:
        number = Decimal(str(value)) if value not in (None, '') else Decimal('0')
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _pct(part, whole):
    return str((part * 100 / whole).quantize(Decimal('0.01'), ROUND_HALF_UP)) if whole else ''


def taipei_day_range(date_from=None, date_to=None):
    """Inclusive Taipei calendar days as a [start, end) UTC range; raises ValueError on a bad date."""
    start = datetime.combine(date.fromisoformat(date_from), time(), TAIPEI).astimezone(timezone.utc) if date_from else None
    end = datetime.combine(date.fromisoformat(date_to) + timedelta(days=1), time(), TAIPEI).astimezone(timezone.utc) if date_to else None
    if start and end and end <= start:
        raise ValueError('結束日期須不早於開始日期')
    return start, end


def _balances(counted, account):
    """Balance after each counted close: the broker's own figure, else derived back from the current balance."""
    broker = [_money(p['deal'].get('balance_after')) if p['deal'].get('balance_after') not in (None, '') else None for p in counted]
    current = _money((account or {}).get('balance')) if (account or {}).get('balance') not in (None, '') else None
    if counted and None not in broker:
        return broker, 'BROKER_DEAL'
    if counted and current is not None:
        after, running = [], current
        for p in reversed(counted):
            after.insert(0, running)
            running -= p['net']
        return after, 'DERIVED_FROM_CURRENT_BALANCE'
    return [None] * len(counted), 'UNAVAILABLE'


def _q(value):
    return str(value.quantize(Decimal('0.01'), ROUND_HALF_UP)) if value is not None else None


def performance(counted, start):
    """Win rate (with its sample), payoff ratio, profit factor, expectancy, streaks, drawdown and a per-trade Sharpe.

    Drawdown follows the real balance after each trade when it is known, else the running net from zero
    (then no percentage). The Sharpe ratio is the mean of per-trade returns over their sample standard
    deviation: per trade and not annualized, so it means little on a handful of trades.
    """
    nets = [p['net'] for p in counted]
    if not nets:
        return dict(win_rate_pct=None, win_rate_text='沒有已平倉交易', avg_win=None, avg_loss=None, payoff_ratio=None,
                    profit_factor=None, expectancy=None, largest_win=None, largest_loss=None, max_consecutive_wins=0,
                    max_consecutive_losses=0, max_drawdown_usd=None, max_drawdown_pct=None, sharpe_per_trade=None)
    wins, losses = [n for n in nets if n > 0], [n for n in nets if n < 0]
    avg_win = sum(wins) / len(wins) if wins else None
    avg_loss = sum(losses) / len(losses) if losses else None
    streak = {'win': 0, 'loss': 0}; best = {'win': 0, 'loss': 0}
    for n in nets:
        kind = 'win' if n > 0 else 'loss' if n < 0 else None
        for k in streak:
            streak[k] = streak[k] + 1 if k == kind else 0
            best[k] = max(best[k], streak[k])
    balances = start is not None and all(p.get('after') is not None for p in counted)
    curve, running = ([start] + [p['after'] for p in counted], None) if balances else ([Decimal('0')], Decimal('0'))
    if not balances:
        for n in nets:
            running += n; curve.append(running)
    peak, worst, worst_pct = curve[0], Decimal('0'), Decimal('0')
    for value in curve:
        peak = max(peak, value)
        worst = max(worst, peak - value)
        if balances and peak > 0:
            worst_pct = max(worst_pct, (peak - value) * 100 / peak)
    returns = [p['net'] * 100 / p['before'] for p in counted if p.get('before')]
    sharpe = None
    if len(returns) >= 2:
        mean = sum(returns) / len(returns)
        std = (sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)).sqrt()
        sharpe = mean / std if std else None
    return dict(win_rate_pct=_pct(Decimal(len(wins)), Decimal(len(nets))),
                win_rate_text=f'{len(nets)} 筆中 {len(wins)} 筆獲利' + ('（樣本少於 10 筆，僅供參考）' if len(nets) < 10 else ''),
                avg_win=_q(avg_win), avg_loss=_q(avg_loss),
                payoff_ratio=_q(avg_win / abs(avg_loss)) if avg_win is not None and avg_loss else None,
                profit_factor=_q(sum(wins) / abs(sum(losses))) if wins and losses else None,
                expectancy=_q(sum(nets) / len(nets)), largest_win=_q(max(wins)) if wins else None,
                largest_loss=_q(min(losses)) if losses else None, max_consecutive_wins=best['win'],
                max_consecutive_losses=best['loss'], max_drawdown_usd=_q(worst),
                max_drawdown_pct=_q(worst_pct) if balances else None, sharpe_per_trade=_q(sharpe))


def closed_trades(deals, *, source, since=None, until=None, side=None, result=None, account=None):
    """Broker close deals in [since, until), optionally one side or one result, oldest first.

    Balances are worked out on every close first, so a filtered row keeps its real balance before
    and after. A close whose realized P&L is missing stays visible with empty money columns and is
    left out of totals and out of a result filter. Each trade's return % is its net over the balance
    before it; the total is the net of the shown trades over the balance before the first of them.
    """
    closes = [d for d in deals or [] if d.get('role') == 'CLOSE' and _utc(d.get('executed_at_utc'))]
    closes.sort(key=lambda d: (_utc(d['executed_at_utc']), str(d.get('id'))))
    items = []
    for deal in closes:
        gross, commission, swap = (_money(deal.get(k)) for k in ('realized_gross_pnl', 'commission', 'swap'))
        known = deal.get('realized_gross_pnl') not in (None, '') and None not in (gross, commission, swap)
        items.append(dict(deal=deal, at=_utc(deal['executed_at_utc']), gross=gross, commission=commission, swap=swap,
                          net=gross + commission + swap if known else None))
    counted_all = [p for p in items if p['net'] is not None]
    after, balance_source = _balances(counted_all, account)
    for p, a in zip(counted_all, after):
        p['after'], p['before'] = a, (a - p['net'] if a is not None else None)

    def keep(p):
        if since is not None and p['at'] < since or until is not None and p['at'] >= until:
            return False
        if side and p['deal'].get('original_side') != side:
            return False
        if result and (p['net'] is None or (p['net'] > 0) != (result == 'WIN') or p['net'] == 0):
            return False
        return True

    shown = [p for p in items if keep(p)]
    counted = [p for p in shown if p['net'] is not None]
    start = counted[0].get('before') if counted else None
    rows, cumulative, wins, losses = [], Decimal('0'), 0, 0
    for p in shown:
        deal, net = p['deal'], p['net']
        known = net is not None
        if known:
            cumulative += net
            wins += net > 0; losses += net < 0
        before, after_balance = p.get('before'), p.get('after')
        rows.append(dict(closed_at_utc=p['at'].isoformat(), closed_at_taipei=p['at'].astimezone(TAIPEI).strftime('%Y-%m-%d %H:%M:%S'),
                         side=deal.get('original_side') or '', lot=deal.get('lot') or '',
                         entry_price=deal.get('position_entry_price') or '', exit_price=deal.get('execution_price') or '',
                         gross_pnl=str(p['gross']) if known else '', commission=str(p['commission']) if known else '',
                         swap=str(p['swap']) if known else '', net_pnl=str(net) if known else '',
                         cumulative_net=str(cumulative) if known else '',
                         balance_before=str(before) if before is not None else '',
                         balance_after=str(after_balance) if after_balance is not None else '',
                         return_pct=_pct(net, before) if known and before else '',
                         cumulative_return_pct=_pct(cumulative, start) if known and start else '',
                         position_id=str(deal.get('position_id') or ''), source=source))
    daily = {}
    for p in counted:
        day = daily.setdefault(p['at'].astimezone(TAIPEI).date().isoformat(),
                               dict(trades=0, wins=0, losses=0, net=Decimal('0'), start=p.get('before')))
        day['trades'] += 1; day['net'] += p['net']; day['wins'] += p['net'] > 0; day['losses'] += p['net'] < 0
    end = counted[-1].get('after') if counted else None
    summary = dict(trades=len(rows), counted=len(counted), wins=wins, losses=losses, net_total=str(cumulative),
                   since_utc=since.isoformat() if since else None, until_utc=until.isoformat() if until else None,
                   filters=dict(side=side, result=result), source=source,
                   start_balance=str(start) if start is not None else None, end_balance=str(end) if end is not None else None,
                   total_return_pct=_pct(cumulative, start) if start else None, balance_source=balance_source,
                   account_balance_now=(account or {}).get('balance'), account_equity_now=(account or {}).get('equity'),
                   daily=[dict(date=k, trades=v['trades'], wins=v['wins'], losses=v['losses'], net=str(v['net']),
                               start_balance=str(v['start']) if v['start'] is not None else None,
                               return_pct=_pct(v['net'], v['start']) if v['start'] else None) for k, v in daily.items()])
    summary['stats'] = performance(counted, start)
    return rows, summary


def _period(summary):
    show = lambda value: _utc(value).astimezone(TAIPEI).strftime('%Y-%m-%d %H:%M') if value else None
    start, end = show(summary.get('since_utc')), show(summary.get('until_utc'))
    return f"{start or '可取得的最早紀錄'} 起" + (f"，{end} 前" if end else '')


def to_csv(rows, summary):
    """UTF-8 with BOM so Excel opens the Chinese headers; daily totals, a balance line and a total line close it."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\r\n')
    writer.writerow([label for _, label in COLUMNS])
    for row in rows:
        writer.writerow([row[key] for key, _ in COLUMNS])
    dash = lambda value: value if value not in (None, '') else '—'
    if summary.get('daily'):
        writer.writerow([])
        writer.writerow(['每日損益'])
        writer.writerow([label for _, label in DAILY_COLUMNS])
        for day in summary['daily']:
            writer.writerow([dash(day[key]) if key in ('start_balance', 'return_pct') else day[key] for key, _ in DAILY_COLUMNS])
    filters = summary.get('filters') or {}
    writer.writerow([])
    writer.writerow(['篩選條件', f"期間：{_period(summary)}（台灣時間）", f"方向：{SIDES.get(filters.get('side'), '全部')}",
                     f"結果：{RESULTS.get(filters.get('result'), '全部')}"])
    writer.writerow(['淨值摘要', f"起始餘額 {dash(summary.get('start_balance'))}", f"結束餘額 {dash(summary.get('end_balance'))}",
                     f"總報酬 {dash(summary.get('total_return_pct'))}%", f"目前餘額 {dash(summary.get('account_balance_now'))}",
                     f"目前淨值 {dash(summary.get('account_equity_now'))}",
                     f"餘額來源：{BALANCE_SOURCE.get(summary.get('balance_source'), '無法取得')}"])
    s = summary.get('stats') or {}
    writer.writerow(['績效指標', f"勝率 {dash(s.get('win_rate_pct'))}%（{s.get('win_rate_text', '—')}）", f"賺賠比 {dash(s.get('payoff_ratio'))}",
                     f"獲利因子 {dash(s.get('profit_factor'))}", f"期望值 {dash(s.get('expectancy'))} USD/筆",
                     f"平均獲利 {dash(s.get('avg_win'))}", f"平均虧損 {dash(s.get('avg_loss'))}",
                     f"最大回撤 {dash(s.get('max_drawdown_usd'))} USD（{dash(s.get('max_drawdown_pct'))}%）",
                     f"夏普比率（每筆、未年化）{dash(s.get('sharpe_per_trade'))}", f"最大單筆獲利 {dash(s.get('largest_win'))}",
                     f"最大單筆虧損 {dash(s.get('largest_loss'))}", f"最多連勝 {s.get('max_consecutive_wins', 0)}",
                     f"最多連敗 {s.get('max_consecutive_losses', 0)}"])
    writer.writerow(['合計', f"{summary['counted']} 筆計入（{summary['wins']} 勝 {summary['losses']} 敗）",
                     '', '', '', '', '', '', '', summary['net_total'], '', '', '', '', dash(summary.get('total_return_pct')), '',
                     f"起算 {summary['since_utc'] or '可取得的最早紀錄'}"])
    return '﻿' + out.getvalue()


NUMERIC = {'lot', 'entry_price', 'exit_price', 'commission', 'swap', 'balance_before', 'balance_after'}
SIGNED = {'gross_pnl', 'net_pnl', 'cumulative_net', 'return_pct', 'cumulative_return_pct'}


def to_xlsx(rows, summary):
    """Excel workbook: trades, daily totals and an overview; gains in green and losses in red."""
    from .xlsx_export import workbook
    kind = lambda key: 'signed' if key in SIGNED else 'num' if key in NUMERIC else 'text'
    trades = [[(label, 'header') for _, label in COLUMNS]] + [[(row[key], kind(key)) for key, _ in COLUMNS] for row in rows]
    daily_kind = {'trades': 'num', 'wins': 'num', 'losses': 'num', 'net': 'signed', 'start_balance': 'num', 'return_pct': 'signed'}
    daily = [[(label, 'header') for _, label in DAILY_COLUMNS]] + [
        [(day[key], daily_kind.get(key, 'text')) for key, _ in DAILY_COLUMNS] for day in summary.get('daily') or []]
    filters = summary.get('filters') or {}
    overview = [[('項目', 'header'), ('內容', 'header')],
                [('資料來源', 'text'), (summary.get('source'), 'text')],
                [('期間（台灣時間）', 'text'), (_period(summary), 'text')],
                [('方向', 'text'), (SIDES.get(filters.get('side'), '全部'), 'text')],
                [('結果', 'text'), (RESULTS.get(filters.get('result'), '全部'), 'text')],
                [('已平倉筆數', 'text'), (summary['counted'], 'num')],
                [('勝', 'text'), (summary['wins'], 'num')], [('敗', 'text'), (summary['losses'], 'num')],
                [('淨損益', 'text'), (summary['net_total'], 'signed')],
                [('起始餘額', 'text'), (summary.get('start_balance'), 'num')],
                [('結束餘額', 'text'), (summary.get('end_balance'), 'num')],
                [('總報酬%', 'text'), (summary.get('total_return_pct'), 'signed')],
                [('目前餘額', 'text'), (summary.get('account_balance_now'), 'num')],
                [('目前淨值', 'text'), (summary.get('account_equity_now'), 'num')],
                [('餘額來源', 'text'), (BALANCE_SOURCE.get(summary.get('balance_source'), '無法取得'), 'text')]]
    s = summary.get('stats') or {}
    overview += [[('績效指標', 'header'), ('', 'text')],
                 [('勝率%', 'text'), (s.get('win_rate_pct'), 'num')], [('勝率樣本', 'text'), (s.get('win_rate_text'), 'text')],
                 [('賺賠比（平均獲利÷平均虧損）', 'text'), (s.get('payoff_ratio'), 'num')],
                 [('獲利因子（總獲利÷總虧損）', 'text'), (s.get('profit_factor'), 'num')],
                 [('期望值（USD/筆）', 'text'), (s.get('expectancy'), 'signed')],
                 [('平均獲利', 'text'), (s.get('avg_win'), 'signed')], [('平均虧損', 'text'), (s.get('avg_loss'), 'signed')],
                 [('最大單筆獲利', 'text'), (s.get('largest_win'), 'signed')], [('最大單筆虧損', 'text'), (s.get('largest_loss'), 'signed')],
                 [('最多連勝', 'text'), (s.get('max_consecutive_wins'), 'num')], [('最多連敗', 'text'), (s.get('max_consecutive_losses'), 'num')],
                 [('最大回撤（USD）', 'text'), (s.get('max_drawdown_usd'), 'num')], [('最大回撤%', 'text'), (s.get('max_drawdown_pct'), 'num')],
                 [('夏普比率（每筆、未年化）', 'text'), (s.get('sharpe_per_trade'), 'num')]]
    widths = [20, 26, 10, 7, 10, 10, 10, 8, 8, 10, 12, 12, 12, 11, 11, 12, 22]
    return workbook([('交易明細', trades, widths), ('每日損益', daily, [12, 7, 6, 6, 10, 13, 11]), ('摘要', overview, [18, 48])])
