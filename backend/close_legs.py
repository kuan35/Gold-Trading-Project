"""到價自動減碼: locally held take-profit / stop conditions for part of a position.

2026-11-13 user decision. A DEMO test showed cTrader records a position-tied LIMIT
or STOP as an *opening* order, so 分批停利／停損 cannot rest at the broker. Instead
the trader reviews and confirms a condition here ("price reaches X -> close Y% of
this position"); a monitor watches the broker quote and, once the price reaches X,
sends the native market close for that volume through the same reviewed close
path and no-resend journal as a manual 減碼.

Rules that keep it safe:
- Every condition is confirmed by the user first; the model never creates one.
- All active conditions on one position add up to at most the volume it holds,
  so a fill always leaves the others within what remains.
- A condition fires at most once (ACTIVE -> SENDING is an atomic claim).
- A condition whose position is gone (two reads in a row) or flipped side is voided.
- Only a CURRENT quote no older than 5 s can fire it. The backend must be running;
  the broker's own whole-position stop remains the last line of protection.
DEMO and LIVE each have their own store and monitor; neither reads the other.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
import json
import sqlite3
from threading import Event, RLock, Thread
from time import monotonic
from uuid import uuid4

from .broker_orders import _close_position, _partial_volume, _positive_int, _price
from .engine import DomainError, amount, money

KINDS = {'TP': '停利', 'SL': '停損'}
OPEN = ('ACTIVE', 'SENDING', 'SENT')
RETRY_SECONDS = 5


def _now():
    return datetime.now(timezone.utc)


def reached(kind: str, side: str, trigger: D, bid: D, ask: D) -> bool:
    """A long closes at the bid, a short at the ask."""
    price = bid if side == 'BUY' else ask
    if kind == 'TP':
        return price >= trigger if side == 'BUY' else price <= trigger
    return price <= trigger if side == 'BUY' else price >= trigger


class CloseLegs:
    def __init__(self, orders, path, *, environment: str = 'demo'):
        self.orders, self.path, self.environment = orders, path, environment
        self.lock = RLock()
        self.drafts: dict[str, dict] = {}
        self.missing: dict[str, int] = {}
        self.retry_after: dict[str, float] = {}
        self._open = None

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE IF NOT EXISTS legs (id TEXT PRIMARY KEY, confirm_key TEXT NOT NULL UNIQUE, '
                   'account_key TEXT NOT NULL, position_id TEXT NOT NULL, position_side TEXT NOT NULL, kind TEXT NOT NULL, '
                   'trigger_price TEXT NOT NULL, volume_cents INTEGER NOT NULL, lot TEXT NOT NULL, pct TEXT NOT NULL, '
                   'status TEXT NOT NULL, note TEXT, close_draft_id TEXT, receipt_json TEXT, '
                   'created_at_utc TEXT NOT NULL, updated_at_utc TEXT NOT NULL)')
        try:
            yield db
            db.commit()
        finally:
            db.close()

    # ---- reading -------------------------------------------------------
    def active_volume(self, account_key, position_id) -> int:
        with self._db() as db:
            row = db.execute("SELECT COALESCE(SUM(volume_cents),0) FROM legs WHERE account_key=? AND position_id=? "
                             "AND status IN ('ACTIVE','SENDING','SENT')", (account_key, position_id)).fetchone()
        return int(row[0])

    def has_open(self) -> bool:
        if self._open is None:
            with self._db() as db:
                self._open = bool(db.execute("SELECT 1 FROM legs WHERE status IN ('ACTIVE','SENDING','SENT') LIMIT 1").fetchone())
        return self._open

    def list(self, account_key) -> list[dict]:
        if not account_key:
            return []
        with self._db() as db:
            rows = db.execute("SELECT * FROM legs WHERE account_key=? ORDER BY CASE WHEN status IN ('ACTIVE','SENDING','SENT') THEN 0 ELSE 1 END, "
                              "updated_at_utc DESC LIMIT 40", (account_key,)).fetchall()
        return [self._public(dict(r)) for r in rows]

    @staticmethod
    def _public(row: dict) -> dict:
        receipt = json.loads(row.get('receipt_json') or 'null') or {}
        return dict(id=row['id'], position_id=row['position_id'], position_side=row['position_side'], kind=row['kind'],
                    trigger_price=row['trigger_price'], lot=row['lot'], pct=row['pct'], status=row['status'],
                    note=row.get('note'), created_at_utc=row['created_at_utc'], updated_at_utc=row['updated_at_utc'],
                    receipt={k: receipt.get(k) for k in ('status', 'execution_price', 'error_code')} if receipt else None)

    # ---- review and confirm -------------------------------------------
    def _validate(self, snapshot, position_id, kind, trigger_price, volume_pct, *, expected_volume=None):
        if kind not in KINDS:
            raise DomainError('條件類型須為停利或停損')
        quote, account, symbol = self.orders._check_snapshot(snapshot)
        position, position_volume = _close_position(account, position_id)
        if expected_volume is not None and position_volume != expected_volume:
            raise DomainError('部位手數已改變，請重新檢查條件', 409)
        trigger = _price(trigger_price, '觸發價', int(symbol['digits']))
        if trigger is None:
            raise DomainError('請填寫觸發價')
        bid, ask = amount(quote['bid'], '賣出價'), amount(quote['ask'], '買進價')
        if reached(kind, position['side'], trigger, bid, ask):
            raise DomainError('目前報價已經到達這個價格；要立刻平倉請用「平倉／減碼」' if kind == 'TP' else
                              '目前報價已越過這個停損價；要立刻平倉請用「平倉／減碼」')
        volume = position_volume if volume_pct in (None, '') else _partial_volume(position_volume, volume_pct, symbol)
        lot_size = _positive_int(symbol.get('lot_size_cents'), '合約大小')
        used = self.active_volume(account['account_key'], position_id)
        if used + volume > position_volume:
            raise DomainError(f'這個部位已設的到價減碼合計 {D(used) / lot_size} 手，加上這筆 {D(volume) / lot_size} 手'
                              f'會超過持有的 {D(position_volume) / lot_size} 手；請先取消部分條件或降低比例', 409)
        return account, position, position_volume, volume, lot_size, trigger

    def create_draft(self, snapshot, position_id, *, kind, trigger_price, volume_pct=None) -> dict:
        if hasattr(self.orders, '_limits'):
            self.orders._limits()  # LIVE must be enabled locally before a condition can be set
        account, position, position_volume, volume, lot_size, trigger = self._validate(
            snapshot, position_id, kind, trigger_price, volume_pct)
        lot = str(D(volume) / lot_size)
        pct = money(D(volume) * 100 / position_volume)
        now = _now()
        move = ('漲到' if position['side'] == 'BUY' else '跌到') if kind == 'TP' else ('跌到' if position['side'] == 'BUY' else '漲到')
        draft = dict(id=uuid4().hex, revision=1, environment=self.environment, intent='CLOSE_LEG', kind=kind,
                     position_id=position_id, position_side=position['side'], trigger_price=str(trigger), lot=lot, pct=pct,
                     position_lot=str(D(position_volume) / lot_size), volume_cents=volume, position_volume_cents=position_volume,
                     account_key=account['account_key'], volume_pct=volume_pct,
                     created_at_utc=now.isoformat(), expires_at_utc=(now + timedelta(seconds=30)).isoformat(),
                     explanation=(f'確認後設定到價自動{KINDS[kind]}：{"賣出價" if position["side"] == "BUY" else "買進價"}{move} {trigger} 時，'
                                  f'Gold Desk 自動以市價平倉 {lot} 手（約 {pct}%）。只在本機後端開著時有效；市價成交可能滑價；'
                                  '部位先被平掉時這個條件自動作廢。cTrader 上的整筆停損停利不變。'))
        with self.lock:
            self.drafts[draft['id']] = draft
        return {k: v for k, v in draft.items() if k not in ('account_key', 'volume_cents', 'position_volume_cents')}

    def cancel_draft(self, draft_id) -> dict:
        with self.lock:
            self.drafts.pop(draft_id, None)
        return dict(status='CANCELLED')

    def confirm(self, draft_id, revision, key, snapshot) -> dict:
        if not key or len(key) > 128:
            raise DomainError('缺少有效確認識別碼')
        with self.lock:
            with self._db() as db:
                existing = db.execute('SELECT * FROM legs WHERE confirm_key=?', (key,)).fetchone()
            if existing:
                return self._public(dict(existing))
            draft = self.drafts.get(draft_id)
            if not draft or draft['revision'] != revision:
                raise DomainError('條件草稿已失效，請重新檢查', 409)
            if _now() >= datetime.fromisoformat(draft['expires_at_utc']):
                raise DomainError('條件草稿已超過 30 秒，請重新檢查', 409)
            account, *_rest, volume, _lot, _trigger = self._validate(
                snapshot, draft['position_id'], draft['kind'], draft['trigger_price'], draft['volume_pct'],
                expected_volume=draft['position_volume_cents'])
            if account['account_key'] != draft['account_key'] or volume != draft['volume_cents']:
                raise DomainError('帳戶或部位已改變，請重新檢查條件', 409)
            stamp = _now().isoformat()
            row = dict(id=uuid4().hex, confirm_key=key, account_key=draft['account_key'], position_id=draft['position_id'],
                       position_side=draft['position_side'], kind=draft['kind'], trigger_price=draft['trigger_price'],
                       volume_cents=draft['volume_cents'], lot=draft['lot'], pct=draft['pct'], status='ACTIVE',
                       note=None, close_draft_id=None, receipt_json=None, created_at_utc=stamp, updated_at_utc=stamp)
            with self._db() as db:
                db.execute(f'INSERT INTO legs ({",".join(row)}) VALUES ({",".join("?" * len(row))})', tuple(row.values()))
            self.drafts.pop(draft_id, None)
            self._open = True
            return self._public(row)

    def cancel(self, leg_id, account_key) -> dict:
        with self.lock, self._db() as db:
            row = db.execute('SELECT * FROM legs WHERE id=? AND account_key=?', (leg_id, account_key)).fetchone()
            if not row:
                raise DomainError('找不到這個條件', 404)
            if row['status'] != 'ACTIVE':
                raise DomainError('這個條件已觸發或結束，不能取消；請看回報', 409)
            db.execute("UPDATE legs SET status='CANCELLED',note=?,updated_at_utc=? WHERE id=? AND status='ACTIVE'",
                       ('你已取消', _now().isoformat(), leg_id))
            self._open = None
            return self._public(dict(db.execute('SELECT * FROM legs WHERE id=?', (leg_id,)).fetchone()))

    # ---- monitor -------------------------------------------------------
    def _set(self, db, leg_id, status, note=None, **fields):
        sets = dict(status=status, note=note, updated_at_utc=_now().isoformat(), **fields)
        db.execute(f'UPDATE legs SET {",".join(k + "=?" for k in sets)} WHERE id=?', (*sets.values(), leg_id))

    def check(self, snapshot) -> list[str]:
        """One pass over open conditions; returns the ids it sent this pass."""
        sent = []
        if not self.has_open():
            return sent
        account = (snapshot or {}).get('account') or {}
        quote = (snapshot or {}).get('quote') or {}
        with self.lock, self._db() as db:
            rows = [dict(r) for r in db.execute("SELECT * FROM legs WHERE status IN ('ACTIVE','SENDING','SENT')").fetchall()]
            for row in rows:
                if row['status'] == 'SENT':
                    self._reconcile(db, row)
                elif row['status'] == 'SENDING':
                    # A crash between claim and journal: the order may or may not exist. Never resend.
                    self._set(db, row['id'], 'UNKNOWN', '送出結果不明，請至持倉與紀錄或 cTrader 核對，勿重送')
            fresh = (snapshot or {}).get('connection_status') == 'CONNECTED' and quote.get('status') == 'CURRENT' \
                and isinstance(quote.get('age_seconds'), (int, float)) and 0 <= quote['age_seconds'] <= 5 \
                and account.get('status') == 'CURRENT' and account.get('account_key')
            if not fresh:
                return sent
            bid, ask = D(str(quote['bid'])), D(str(quote['ask']))
            positions = {p['id']: p for p in account.get('positions', [])}
            for row in rows:
                if row['status'] != 'ACTIVE' or row['account_key'] != account['account_key']:
                    continue
                position = positions.get(row['position_id'])
                if position is None:
                    self.missing[row['id']] = self.missing.get(row['id'], 0) + 1
                    if self.missing[row['id']] >= 2:
                        self._set(db, row['id'], 'VOIDED', '部位已平倉，條件自動作廢')
                    continue
                self.missing.pop(row['id'], None)
                if position.get('side') != row['position_side']:
                    self._set(db, row['id'], 'VOIDED', '部位方向已不同，條件自動作廢')
                    continue
                if not reached(row['kind'], row['position_side'], D(row['trigger_price']), bid, ask):
                    continue
                if monotonic() < self.retry_after.get(row['id'], 0):
                    continue
                claimed = db.execute("UPDATE legs SET status='SENDING',updated_at_utc=? WHERE id=? AND status='ACTIVE'",
                                     (_now().isoformat(), row['id'])).rowcount
                db.commit()
                if claimed != 1:
                    continue
                held = int(D(position['volume_units']) * 100)
                volume = min(row['volume_cents'], held)
                try:
                    draft_id, receipt = self.orders.trigger_close(snapshot, row['position_id'], volume, 'leg-' + row['id'])
                except DomainError as error:
                    # Nothing was journaled or sent: re-arm and try again after a pause.
                    self.retry_after[row['id']] = monotonic() + RETRY_SECONDS
                    self._set(db, row['id'], 'ACTIVE', f'已到價但這次未送出：{error}；稍後重試')
                    continue
                status = receipt.get('status')
                final = 'DONE' if status == 'FILLED' else 'FAILED' if status in ('REJECTED', 'CANCELLED', 'EXPIRED') else 'SENT'
                note = {'DONE': '已到價並成交', 'FAILED': '券商拒絕，請看回報', 'SENT': '已送出，等待券商回報'}[final]
                self._set(db, row['id'], final, note, close_draft_id=draft_id, receipt_json=json.dumps(receipt))
                sent.append(row['id'])
            self._open = None
        return sent

    def _reconcile(self, db, row):
        try:
            receipt = self.orders.status(row['close_draft_id'])
        except DomainError:
            return
        status = receipt.get('status')
        if status == 'FILLED':
            self._set(db, row['id'], 'DONE', '已到價並成交', receipt_json=json.dumps(receipt))
        elif status in ('REJECTED', 'CANCELLED', 'EXPIRED'):
            self._set(db, row['id'], 'FAILED', '券商拒絕，請看回報', receipt_json=json.dumps(receipt))


class LegMonitor:
    """Daemon that runs CloseLegs.check on the broker cache once a second."""

    def __init__(self, legs, snapshot_callable, *, interval=1.0):
        self.legs, self.snapshot_callable, self.interval = legs, snapshot_callable, interval
        self._stop = Event()
        self._thread = None
        self.last_error = None

    def tick(self):
        if not self.legs.has_open():
            return []
        return self.legs.check(self.snapshot_callable())

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = Thread(target=self._run, name=f'gold-close-legs-{self.legs.environment}', daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.wait(self.interval):
            try:
                self.tick()
                self.last_error = None
            except Exception as error:  # keep watching; the next pass retries
                self.last_error = type(error).__name__

    def stop(self):
        self._stop.set()
