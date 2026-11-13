"""Build the RQ3 table: human-AI collaboration (DEMO, LIVE) vs rule-only and three baselines.

Run from product/ after the experiment week (backend running for broker records):

  python -m scripts.update_history_library --from 2026-11-16          # store the week's 5m bars
  python -m backend.trade_advice_replay --start 2026-11-16 --end 2026-11-21 \\
      --baseline 0.70 --stress 1.40 --output rq3/advice_replay.json      # 純規則 row
  python -m scripts.rq3_report --start 2026-11-16 --end 2026-11-21 --cost 0.70 \\
      --advice-replay rq3/advice_replay.json --output rq3/report.md

Reads only local files and the local backend's read-only activity endpoints; it
sends no orders. Output stays in product/private (it contains account trades).
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal as D
import json
from pathlib import Path
import sqlite3
import urllib.request

from backend.rq3_backtest import (PARAMETERS, SENSITIVITY, bars_from, bracket, buy_and_hold, donchian, ma_cross,
                                  metrics, sign_test, trade)
from backend.trade_advice_replay import _market_chunks

ROOT = Path(__file__).resolve().parents[1]
STEP = 300


def _date(text):
    return int(datetime.strptime(text, '%Y-%m-%d').replace(tzinfo=timezone.utc).timestamp())


def _stamp(text):
    return int(datetime.fromisoformat(text.replace('Z', '+00:00')).timestamp())


def decisions(path, start, end):
    if not path.is_file():
        return []
    with sqlite3.connect(path) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute('SELECT * FROM decisions ORDER BY confirmed_at_utc, draft_id')]
    return [r for r in rows if start <= _stamp(r['confirmed_at_utc']) < end]


def fetch_deals(api, environment):
    prefix = '/api/live' if environment == 'live' else '/api/broker'
    request = urllib.request.Request(f'{api}{prefix}/activity?offset=0&limit=200', headers={'Origin': 'http://127.0.0.1:8766'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())['broker_deals'].get('items', [])


def actual_trade(row, deals):
    """The decision's real outcome from broker deals, per 0.01 lot, net of commission and swap."""
    position = row.get('position_id')
    if not position and row.get('order_id'):
        position = next((d['position_id'] for d in deals if d.get('order_id') == row['order_id'] and d.get('role') == 'OPEN'), None)
    opens = [d for d in deals if position and d.get('position_id') == position and d.get('role') == 'OPEN']
    closes = [d for d in deals if position and d.get('position_id') == position and d.get('role') == 'CLOSE']
    if not opens:
        return dict(status='NOT_FILLED')
    open_lot = sum(D(d['lot']) for d in opens)
    close_lot = sum((D(d['lot']) for d in closes), D(0))
    entry = sum(D(d['execution_price']) * D(d['lot']) for d in opens) / open_lot
    if close_lot < open_lot:
        return dict(status='OPEN', entry=entry)
    exit_price = sum(D(d['execution_price']) * D(d['lot']) for d in closes) / close_lot
    money = sum(D(d.get('realized_gross_pnl') or 0) + D(d.get('commission') or 0) + D(d.get('swap') or 0) for d in closes)
    money += sum(D(d.get('commission') or 0) for d in opens)
    pnl = money / (close_lot * 100)  # USD per oz = USD per 0.01 lot
    stop = D(row['sl']) if row.get('sl') else None
    return dict(status='CLOSED', trade=dict(side=row['side'], entry_time=_stamp(min(d['executed_at_utc'] for d in opens)),
                entry=entry, exit_time=_stamp(max(d['executed_at_utc'] for d in closes)), exit=exit_price, pnl=pnl,
                r=pnl / abs(entry - stop) if stop and entry != stop else None, note=None))


def shadow(row, bars, cost):
    """What the program alone advised at the same moment, run as a bracket on the same bars."""
    advice = json.loads(row['advice_json']) if row.get('advice_json') else None
    side = (advice or {}).get('action')
    if side == 'ADJUST':
        side = advice.get('side')
    if side not in ('BUY', 'SELL'):
        return dict(kind='WAIT', pnl=D(0))
    stop = D(advice['stop']) if advice.get('stop') else None
    target = D(advice['target']) if advice.get('target') else None
    result = bracket(bars, _stamp(row['confirmed_at_utc']) // STEP * STEP + STEP, side, stop, target, cost)
    return dict(kind=side, pnl=result['pnl'] if result else None, trade=result)


def rule_only(path, rows, start, end):
    report = json.loads(path.read_text(encoding='utf-8'))
    trades = []
    for record in report.get('records', []):
        side, clock = record.get('advice_action'), record.get('as_of_utc')
        if side not in ('BUY', 'SELL') or not record.get('result') or not start <= clock < end or clock not in rows:
            continue
        entry = D(str(rows[clock]['open']))
        pnl = D(str(record['result'][side]['baseline_pct'])) * entry / 100
        trades.append(dict(side=side, entry_time=clock, entry=entry, exit_time=clock + 1800, exit=None, pnl=pnl, r=None))
    return trades


def build(start, end, cost, replay_path=None, api=None, root=ROOT / 'private'):
    rows, _source, _digests = _market_chunks(root / 'history_native', start, end)
    period = bars_from([r for t, r in rows.items() if start <= t < end])
    after = bars_from([r for t, r in rows.items() if t >= start])
    if not period:
        raise ValueError('這段期間沒有 5 分 K；請先執行 scripts.update_history_library')
    notional = period[0]['open']
    table, extra = {}, {}
    for environment, label in (('demo', '人機協作 (DEMO 模擬單)'), ('live', '人機協作 (LIVE 小額實單)')):
        rows_env = decisions(root / f'rq3_{environment}.sqlite3', start, end)
        deals = fetch_deals(api, environment) if api and rows_env else []
        outcomes = []
        for row in rows_env:
            outcome = actual_trade(row, deals)
            outcome['shadow'] = shadow(row, after, cost)
            outcomes.append((row, outcome))
        closed = [(row, o) for row, o in outcomes if o['status'] == 'CLOSED']
        table[label] = metrics([o['trade'] for _, o in closed], notional)
        table[label]['decisions'] = len(rows_env)
        table[label]['not_closed'] = sum(o['status'] != 'CLOSED' for _, o in outcomes)
        differences = [o['trade']['pnl'] - o['shadow']['pnl'] for _, o in closed if o['shadow']['pnl'] is not None]
        changed = [o['trade']['pnl'] for row, o in closed if row.get('prior_side') in ('BUY', 'SELL', 'WAIT') and row['prior_side'] != row['side']]
        kept = [o['trade']['pnl'] for row, o in closed if row.get('prior_side') == row['side']]
        follow = {}
        for row, o in closed:
            follow.setdefault(row.get('followed') or 'NO_ADVICE', []).append(o['trade']['pnl'])
        mean = lambda xs: str((sum(xs, D(0)) / len(xs)).quantize(D('0.01'))) if xs else None
        extra[environment] = dict(
            paired_vs_system_alone=dict(pairs=len(differences), mean_difference_usd_per_001_lot=mean(differences),
                                        **sign_test(differences)),
            prior_changed=dict(count=len(changed), mean_usd_per_001_lot=mean(changed)),
            prior_kept=dict(count=len(kept), mean_usd_per_001_lot=mean(kept)),
            by_advice={k: dict(count=len(v), mean_usd_per_001_lot=mean(v)) for k, v in sorted(follow.items())},
            outcomes=[dict(draft_id=row['draft_id'], side=row['side'], status=o['status'], followed=row.get('followed'),
                           prior_side=row.get('prior_side'), mirror_of=row.get('mirror_of'),
                           pnl_usd_per_001_lot=str(o['trade']['pnl'].quantize(D('0.01'))) if o['status'] == 'CLOSED' else None,
                           r=str(o['trade']['r'].quantize(D('0.01'))) if o['status'] == 'CLOSED' and o['trade']['r'] is not None else None,
                           shadow=o['shadow']['kind'],
                           shadow_pnl_usd_per_001_lot=str(o['shadow']['pnl'].quantize(D('0.01'))) if o['shadow']['pnl'] is not None else None,
                           entry=str(o['trade']['entry']) if o['status'] == 'CLOSED' else None,
                           exit=str(o['trade']['exit']) if o['status'] == 'CLOSED' else None)
                      for row, o in outcomes])
    mirrors = []
    live_by_id = {o['draft_id']: o for o in extra['live']['outcomes']}
    for o in extra['demo']['outcomes']:
        live = live_by_id.get(o.get('mirror_of'))
        if live and o['entry'] and live['entry']:
            sign = D(1) if live['side'] == 'BUY' else D(-1)
            mirrors.append(dict(live=live['draft_id'], demo=o['draft_id'],
                                entry_slip=str(((D(live['entry']) - D(o['entry'])) * sign).quantize(D('0.01'))),
                                exit_slip=str(((D(o['exit']) - D(live['exit'])) * sign).quantize(D('0.01'))),
                                pnl_difference=str((D(live['pnl_usd_per_001_lot']) - D(o['pnl_usd_per_001_lot'])).quantize(D('0.01')))))
    extra['mirror_pairs'] = mirrors
    table['純規則 (系統建議回測)'] = metrics(rule_only(root / replay_path, rows, start, end), notional) if replay_path else None
    table['Buy and Hold'] = metrics(buy_and_hold(period, cost), notional)
    fast, slow = PARAMETERS['ma']
    table[f'均線交叉策略 (MA{fast}/{slow})'] = metrics(ma_cross(period, cost, fast, slow), notional)
    entry_n, exit_n = PARAMETERS['donchian']
    table[f'通道突破策略 (Donchian {entry_n}/{exit_n})'] = metrics(donchian(period, cost, entry_n, exit_n), notional)
    extra['sensitivity'] = {f'MA{a}/{b}': metrics(ma_cross(period, cost, a, b), notional) for a, b in SENSITIVITY['ma']}
    extra['sensitivity'].update({f'Donchian {a}/{b}': metrics(donchian(period, cost, a, b), notional) for a, b in SENSITIVITY['donchian']})
    return dict(start_utc=datetime.fromtimestamp(start, timezone.utc).isoformat(),
                end_exclusive_utc=datetime.fromtimestamp(end, timezone.utc).isoformat(), cost_usd_per_oz=str(cost),
                notional_usd=str(notional), bars=len(period), source='cTrader DEMO native BID 5m (history_native)',
                table=table, analysis=extra)


def markdown(report) -> str:
    cell = lambda m, key: '—' if not m or m.get(key) is None else m[key]
    lines = [f"# RQ3 結果（{report['start_utc'][:10]} 至 {report['end_exclusive_utc'][:10]}，不含結束日）", '',
             f"單位：每 0.01 手（1 盎司）；報酬率＝總損益 ÷ 期初 1 盎司價格 {report['notional_usd']} USD（不含槓桿）。"
             f"回測成本 {report['cost_usd_per_oz']} USD/盎司（來回）；人機協作用券商實際成交與佣金。", '',
             '| 策略 | 交易次數 | 勝率（N 中 X，95% 區間） | 報酬率 | 損益 USD/0.01手 | 最大回撤 USD/0.01手 | 平均 R |',
             '|---|---|---|---|---|---|---|']
    for name, m in report['table'].items():
        if not m:
            lines.append(f'| {name} | 未提供回放檔 | | | | | |');continue
        win = f"{m['win_rate_pct']}%（{m['trades']} 中 {m['wins']}，{m['win_ci_pct'][0]}%–{m['win_ci_pct'][1]}%）{'，樣本少' if m['small_sample'] else ''}" if m['trades'] else '—'
        lines.append(f"| {name} | {m['trades']} | {win} | {cell(m, 'return_pct')}% | {cell(m, 'total_usd_per_001_lot')} | "
                     f"{cell(m, 'max_drawdown_usd_per_001_lot')}（{cell(m, 'max_drawdown_pct')}%） | {cell(m, 'mean_r')} |")
    for environment in ('demo', 'live'):
        a = report['analysis'][environment];p = a['paired_vs_system_alone']
        lines += ['', f'## {environment.upper()}：同一時間點 人機協作 vs 系統單獨', '',
                  f"配對 {p['pairs']} 組；人機較好 {p['better']}、較差 {p['worse']}、相同 {p['ties']}；"
                  f"平均差 {p['mean_difference_usd_per_001_lot'] or '—'} USD/0.01手；符號檢定 p＝{p['p_value'] if p['p_value'] is not None else '—'}。",
                  f"問 AI 後改變原本想法：{a['prior_changed']['count']} 筆，平均 {a['prior_changed']['mean_usd_per_001_lot'] or '—'}；"
                  f"維持原本想法：{a['prior_kept']['count']} 筆，平均 {a['prior_kept']['mean_usd_per_001_lot'] or '—'}。",
                  '依程式建議：' + '；'.join(f"{k} {v['count']} 筆平均 {v['mean_usd_per_001_lot'] or '—'}" for k, v in a['by_advice'].items())]
    lines += ['', '## LIVE 與 DEMO 同步單成交差異（正值＝LIVE 較不利）', '']
    pairs = report['analysis']['mirror_pairs']
    lines += [f"- 進場 {m['entry_slip']}、出場 {m['exit_slip']}、損益差 {m['pnl_difference']} USD/0.01手" for m in pairs] or ['- 尚無已平倉的同步單']
    lines += ['', '## 參數敏感度（事先固定的參數以外）', '', '| 參數 | 交易次數 | 損益 USD/0.01手 | 最大回撤 |', '|---|---|---|---|']
    lines += [f"| {k} | {m['trades']} | {m['total_usd_per_001_lot']} | {m['max_drawdown_usd_per_001_lot']} |"
              for k, m in report['analysis']['sensitivity'].items()]
    lines += ['', '以上皆為該期間的歷史描述，不代表未來表現；一週樣本只能當可行性的初步證據。']
    return '\n'.join(lines) + '\n'


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--start', required=True, help='UTC YYYY-MM-DD')
    parser.add_argument('--end', required=True, help='exclusive UTC YYYY-MM-DD')
    parser.add_argument('--cost', required=True, help='round-trip USD per oz for backtests, e.g. 0.70')
    parser.add_argument('--advice-replay', help='trade_advice_replay JSON, relative to product/private')
    parser.add_argument('--api', default='http://127.0.0.1:8765', help='local backend for broker records; "none" to skip')
    parser.add_argument('--output', required=True, help='new .md path relative to product/private')
    args = parser.parse_args(argv)
    root = ROOT / 'private'
    output = (root / args.output).resolve()
    if not output.is_relative_to(root.resolve()) or output.suffix != '.md' or output.exists():
        parser.error('請指定 product/private 內尚未存在的 .md 報告路徑')
    report = build(_date(args.start), _date(args.end), D(args.cost), args.advice_replay,
                   None if args.api == 'none' else args.api, root)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(markdown(report), encoding='utf-8')
    output.with_suffix('.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(f'已寫入 {output.relative_to(ROOT)}；交易次數：' + '、'.join(f"{k} {v['trades'] if v else '—'}" for k, v in report['table'].items()))


if __name__ == '__main__':
    raise SystemExit(main())
