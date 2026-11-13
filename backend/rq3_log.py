"""RQ3 experiment log: one row per confirmed opening order (DEMO and LIVE kept apart).

2026-11-13 user decision (RQ3, human-AI collaboration vs baselines). Each row keeps
what is needed to judge the decision afterwards without re-reading chat history:
the order as confirmed, the program's own advice frozen with the draft (the
"system alone" shadow), the trader's view written before asking the AI, and the
DEMO order mirrored from a LIVE one. Outcomes are read later from broker records
by scripts/rq3_report.py; nothing here sends or changes an order.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import sqlite3
from threading import RLock

PRIOR_SIDES = ('BUY', 'SELL', 'WAIT', 'UNDECIDED')
COLUMNS = ('draft_id', 'environment', 'confirmed_at_utc', 'account_key', 'side', 'order_type', 'lot', 'price',
           'limit_price', 'sl', 'tp', 'stop_loss_usd', 'prior_side', 'prior_note', 'prior_set_at_utc',
           'advice_json', 'followed', 'mirror_of', 'mirror_draft_id', 'mirror_json', 'client_order_id',
           'order_id', 'position_id', 'status')


def _advice(bundle) -> dict | None:
    """The program's frozen advice for this draft: the shadow 'system alone' decision."""
    advice = ((bundle or {}).get('context') or {}).get('trade_advice')
    if not isinstance(advice, dict):
        return None
    protection = advice.get('protection') or {}
    return dict(action=advice.get('action'), side=advice.get('side'), reason_code=advice.get('reason_code'),
                signal=advice.get('signal'),
                entry=protection.get('entry') if protection.get('status') == 'AVAILABLE' else None,
                stop=protection.get('stop') if protection.get('status') == 'AVAILABLE' else None,
                target=protection.get('target') if protection.get('status') == 'AVAILABLE' else None,
                as_of=advice.get('as_of'))


def followed(side: str, advice: dict | None) -> str:
    """FOLLOWED / AGAINST / ADVICE_WAIT / NO_ADVICE, from the program's action at review time."""
    if not advice or advice.get('action') is None:
        return 'NO_ADVICE'
    action = advice['action']
    if action in ('BUY', 'SELL'):
        return 'FOLLOWED' if action == side else 'AGAINST'
    if action == 'ADJUST':
        return 'FOLLOWED' if advice.get('side') == side else 'AGAINST'
    return 'ADVICE_WAIT'


class Rq3Log:
    def __init__(self, path, *, environment: str):
        if environment not in ('demo', 'live'):
            raise ValueError('invalid environment')
        self.path, self.environment, self.lock = path, environment, RLock()

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute(f'CREATE TABLE IF NOT EXISTS decisions ({", ".join(c + " TEXT" for c in COLUMNS)}, PRIMARY KEY (draft_id))')
        try:
            yield db
            db.commit()
        finally:
            db.close()

    def record(self, draft: dict, result: dict, *, bundle=None, prior=None, mirror_of=None) -> dict | None:
        """Store a confirmed opening order once; later calls only refresh the broker receipt."""
        if not isinstance(draft, dict) or draft.get('intent', 'OPEN') != 'OPEN' or draft.get('side') not in ('BUY', 'SELL'):
            return None
        prior = prior or {}
        prior_side = prior.get('side') if prior.get('side') in PRIOR_SIDES else None
        advice = _advice(bundle)
        receipt = {k: (result or {}).get(k) for k in ('client_order_id', 'order_id', 'position_id', 'status')}
        risk = draft.get('risk') or {}
        stop_usd = (risk.get('live') or {}).get('stop_loss_usd') or risk.get('stop_loss_usd')
        row = dict(draft_id=draft['id'], environment=self.environment,
                   confirmed_at_utc=datetime.now(timezone.utc).isoformat(), account_key=draft.get('account_key'),
                   side=draft['side'], order_type=draft.get('order_type'), lot=draft.get('lot'), price=draft.get('price'),
                   limit_price=draft.get('limit_price'), sl=draft.get('sl'), tp=draft.get('tp'), stop_loss_usd=stop_usd,
                   prior_side=prior_side, prior_note=(prior.get('note') or '')[:500] or None,
                   prior_set_at_utc=prior.get('set_at_utc') if prior_side else None,
                   advice_json=json.dumps(advice) if advice else None, followed=followed(draft['side'], advice),
                   mirror_of=mirror_of, mirror_draft_id=None, mirror_json=None, **receipt)
        with self.lock, self._db() as db:
            existing = db.execute('SELECT * FROM decisions WHERE draft_id=?', (draft['id'],)).fetchone()
            if existing:
                db.execute('UPDATE decisions SET client_order_id=COALESCE(?,client_order_id),order_id=COALESCE(?,order_id),'
                           'position_id=COALESCE(?,position_id),status=COALESCE(?,status) WHERE draft_id=?',
                           (*receipt.values(), draft['id']))
            else:
                db.execute(f'INSERT INTO decisions ({",".join(COLUMNS)}) VALUES ({",".join("?" * len(COLUMNS))})',
                           tuple(row[c] for c in COLUMNS))
            return dict(db.execute('SELECT * FROM decisions WHERE draft_id=?', (draft['id'],)).fetchone())

    def get(self, draft_id) -> dict | None:
        with self._db() as db:
            row = db.execute('SELECT * FROM decisions WHERE draft_id=?', (draft_id,)).fetchone()
        return dict(row) if row else None

    def set_mirror(self, draft_id, mirror_draft_id, mirror: dict) -> None:
        with self.lock, self._db() as db:
            db.execute('UPDATE decisions SET mirror_draft_id=?,mirror_json=? WHERE draft_id=?',
                       (mirror_draft_id, json.dumps(mirror), draft_id))

    def refresh_receipt(self, draft_id, result: dict) -> None:
        if not isinstance(result, dict):
            return
        with self.lock, self._db() as db:
            db.execute('UPDATE decisions SET order_id=COALESCE(?,order_id),position_id=COALESCE(?,position_id),'
                       'status=COALESCE(?,status) WHERE draft_id=?',
                       (result.get('order_id'), result.get('position_id'), result.get('status'), draft_id))

    def rows(self) -> list[dict]:
        with self._db() as db:
            return [dict(r) for r in db.execute('SELECT * FROM decisions ORDER BY confirmed_at_utc, draft_id')]
