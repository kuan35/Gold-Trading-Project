"""Local cTrader DEMO market cache and explicitly confirmed order bridge.

One child owns the SDK connection; public snapshots contain sanitized data.
"""

from __future__ import annotations

import atexit
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import json
import subprocess
import sys
from threading import Event, Lock, Thread
from time import monotonic

from .demo_quote_bridge import CONFIG, PRODUCT, sanitize_quote_result
from .margin_cache import MarginCache


def _margin_context(snapshot):
    account=snapshot.get('account') or {}
    exposure=lambda rows: [[p.get(k) for k in ('id','side','volume_units','limit_price','intent','position_id')] for p in rows]
    return json.dumps([account.get('account_key'),account.get('currency'),snapshot.get('symbol'),
                       account.get('all_positions_count'),account.get('all_pending_orders_count'),
                       exposure(account.get('positions',[])),exposure(account.get('pending_orders',[]))],sort_keys=True)


_ORDER_PROGRESS = {'UNKNOWN': 0, 'ACCEPTED': 1, 'PARTIALLY_FILLED': 2,
                   'REJECTED': 3, 'CANCELLED': 3, 'EXPIRED': 3, 'FILLED': 4,'APPLIED':4}


def _advance_order(previous: dict | None, incoming: dict) -> dict:
    """Keep late timeout/duplicate events from hiding a broker result."""
    if previous and _ORDER_PROGRESS.get(str(incoming.get('status')), 0) < _ORDER_PROGRESS.get(str(previous.get('status')), 0):
        return previous
    return {**(previous or {}), **{key: value for key, value in incoming.items() if value is not None}}


class DemoMarketStream:
    def __init__(self, *, config_path=CONFIG, module='scripts.stream_ctrader_demo') -> None:
        self.config_path,self.module=config_path,module
        self._lock = Lock()
        self._process: subprocess.Popen | None = None
        self._retry_after = 0.0
        self._status = 'NOT_CONFIGURED'
        self._scope = 'UNKNOWN'
        self._quote: dict | None = None
        self._account: dict | None = None
        self._bars: dict[str, list[dict]] = {}
        self._forming: dict[str, dict] = {}
        self._history: dict[str, dict] = {}
        self._symbol: dict | None = None
        self._orders_enabled = False
        self._tick_volume_source_key = None
        self._order_results: dict[str, dict] = {}
        self._commands:dict[str,dict]={}
        self._waiting: dict[str, Event] = {}
        self._margin_cache = MarginCache()

    def _start(self) -> None:
        if not self.config_path.is_file():
            self._status = 'NOT_CONFIGURED'
            return
        if self._process is not None and self._process.poll() is None:
            return
        now = monotonic()
        if now < self._retry_after:
            return
        self._retry_after = now + 8
        self._quote = None
        self._margin_cache.invalidate()
        self._account = None
        self._bars = {}
        self._history = {}
        self._forming = {}
        self._symbol = None
        self._tick_volume_source_key = None
        self._orders_enabled = False
        self._status = 'CONNECTING'
        try:
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
            process = subprocess.Popen(
                [sys.executable, '-u', '-m', self.module],
                cwd=PRODUCT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding='utf-8', bufsize=1, creationflags=flags)
        except OSError:
            self._status = 'UNAVAILABLE'
            return
        self._process = process
        Thread(target=self._consume, args=(process,), daemon=True,
               name='ctrader-demo-reader').start()

    def _consume(self, process: subprocess.Popen) -> None:
        assert process.stdout is not None
        try:
            for line in process.stdout:
                try:
                    item = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                if not isinstance(item, dict) or not isinstance(item.get('data'), dict):
                    continue
                with self._lock:
                    if self._process is not process:
                        break
                    kind, data = item.get('kind'), item['data']
                    if kind == 'status':
                        self._status = str(data.get('status', 'UNAVAILABLE'))
                        self._scope = str(data.get('scope', 'UNKNOWN'))
                        self._orders_enabled = bool(data.get('orders_enabled'))
                        if self._status!='CONNECTED':self._margin_cache.invalidate()
                    elif kind == 'symbol':
                        if self._symbol!=data:self._margin_cache.invalidate()
                        self._symbol = data
                    elif kind == 'tick_volume_source':
                        self._tick_volume_source_key = data.get('source_key')
                    elif kind == 'quote':
                        self._quote = sanitize_quote_result(
                            {'quote_status': data.get('freshness'), 'quote': data})
                    elif kind == 'account':
                        if _margin_context({'account':self._account})!=_margin_context({'account':data}):self._margin_cache.invalidate()
                        self._account = data
                    elif kind == 'expected_margin':
                        self._margin_cache.accept(data,now=monotonic())
                    elif kind == 'forming' and data.get('interval') in ('5m','15m','1h'):
                        self._forming[data['interval']]=data['forming']
                    elif kind in ('broker_orders','broker_deals'):
                        self._history[kind] = {'items':[],'has_more':False,**self._history.get(kind,{}),**data}
                    elif kind == 'bars' and data.get('interval') in ('5m', '15m', '1h'):
                        self._bars[data['interval']] = data.get('bars', [])
                    elif kind in ('order_result', 'order_event'):
                        ident = str(data.get('client_order_id', ''))
                        if ident.startswith('gd-') and ident in self._waiting:
                            self._order_results[ident] = _advance_order(self._order_results.get(ident), data)
                            self._waiting[ident].set()
                        elif ident.startswith('gd-') and ident in self._order_results:
                            self._order_results[ident] = _advance_order(self._order_results[ident], data)
        finally:
            with self._lock:
                if self._process is process:
                    # Preserve a child-reported setup/auth error so the UI can
                    # explain why reconnecting cannot complete.
                    if self._status in ('CONNECTING', 'CONNECTED'):
                        self._status = 'DISCONNECTED'
                    self._process = None
                    self._margin_cache.invalidate()
                    for waiting in self._waiting.values():
                        waiting.set()
            process.stdout.close()

    def _snapshot_locked(self) -> dict:
        quote = deepcopy(self._quote) if self._quote else sanitize_quote_result(
            {'quote_status': self._status})
        if quote['source_time_utc']:
            try:
                source_time = datetime.fromisoformat(quote['source_time_utc'])
                age = max(0.0, (datetime.now(timezone.utc) - source_time).total_seconds())
                quote['age_seconds'] = round(age, 3)
                quote['status'] = ('CURRENT' if age <= 120 and self._status == 'CONNECTED'
                                   else 'STALE')
            except ValueError:
                quote['status'] = 'UNAVAILABLE'
                quote['bid'] = quote['ask'] = None
        account = deepcopy(self._account)
        if account:
            try:
                updated = datetime.fromisoformat(account['updated_at_utc'])
                age = (datetime.now(timezone.utc) - updated).total_seconds()
                if self._status != 'CONNECTED' or age > 90 or age < -5:
                    account['status'] = 'STALE'
            except (KeyError, TypeError, ValueError):
                account['status'] = 'STALE'
            try:
                pnl_age=(datetime.now(timezone.utc)-datetime.fromisoformat(account['pnl_updated_at_utc'])).total_seconds()
                if self._status!='CONNECTED' or pnl_age>10 or pnl_age < -5:
                    account['pnl_status']='STALE'
            except (KeyError,TypeError,ValueError):
                account['pnl_status']='UNAVAILABLE'
        return {'source': 'ctrader_demo_xauusd', 'environment': 'demo',
                'connection_status': self._status, 'token_scope': self._scope,
                'order_connection': bool(self._orders_enabled and self._symbol and
                                         self._status == 'CONNECTED' and
                                         quote['status'] == 'CURRENT' and account and
                                         account.get('status') == 'CURRENT'),
                'quote': quote, 'account': account,
                'symbol': deepcopy(self._symbol)}

    def snapshot(self) -> dict:
        with self._lock:
            self._start()
            return self._snapshot_locked()

    def query_snapshot(self) -> dict:
        with self._lock:
            self._start()
            value = self._snapshot_locked()
            value['bars'] = deepcopy(self._bars)
            value['tick_volume_source_key'] = self._tick_volume_source_key
            return value

    def expected_margin(self, snapshot:dict, volume:int) -> dict | None:
        """Schedule a read-only query; never wait for the broker or use order IPC."""
        with self._lock:
            current=self._snapshot_locked();account=current.get('account') or {}
            if (self.module not in ('scripts.stream_ctrader_demo','scripts.stream_ctrader_live_trade') or current['connection_status']!='CONNECTED'
                or current['quote']['status']!='CURRENT' or account.get('status')!='CURRENT'
                or account.get('currency')!='USD' or not account.get('account_key')
                or _margin_context(snapshot)!=_margin_context(current)
                or not isinstance(volume,int) or not 0<volume<=2**63-1):return None
            value,command=self._margin_cache.get(_margin_context(current),volume,now=monotonic())
            if command:
                try:
                    assert self._process is not None and self._process.stdin is not None
                    self._process.stdin.write(json.dumps(command)+'\n');self._process.stdin.flush()
                except (OSError,ValueError,AssertionError):
                    self._margin_cache.accept(dict(request_id=command['request_id'],status='UNAVAILABLE'),now=monotonic())
            return value

    def place_order(self, command: dict, timeout: float = 15) -> dict:
        ident = str(command['client_order_id'])
        waiting = Event()
        with self._lock:
            self._commands[ident]=deepcopy(command)
            self._start()
            if not self._snapshot_locked()['order_connection']:
                return {'client_order_id': ident, 'status': 'REJECTED',
                        'error_code': 'DEMO_TRADE_UNAVAILABLE'}
            if ident in self._waiting or ident in self._order_results:
                return self._order_results.get(ident, {'client_order_id': ident, 'status': 'UNKNOWN'})
            self._waiting[ident] = waiting
            try:
                assert self._process is not None and self._process.stdin is not None
                self._process.stdin.write(json.dumps(dict(command, kind='place_order')) + '\n')
                self._process.stdin.flush()
            except (OSError, ValueError, AssertionError):
                self._order_results[ident] = {'client_order_id': ident, 'status': 'UNKNOWN'}
                self._waiting.pop(ident, None)
                return self._order_results[ident]
        waiting.wait(timeout)
        with self._lock:
            self._waiting.pop(ident, None)
            result = self._order_results.get(ident)
            if result is None:
                result = {'client_order_id': ident, 'status': 'UNKNOWN'}
                self._order_results[ident] = result
            return deepcopy(result)

    def order_status(self, ident: str) -> dict | None:
        with self._lock:
            latest=self._order_results.get(ident)
            data=self._history.get('broker_orders',{})
            if data.get('status')=='CURRENT':
                # The position's SL/TP protection order carries the same client id; it is
                # not the submitted order, so it must not supply its id or fill price.
                row=next((r for r in data.get('items',[]) if r.get('client_order_id')==ident and r.get('order_type')!='PROTECTION'),None)
                if row:
                    from .order_binding import history_result
                    command=self._commands.get(ident)
                    context=dict(command,closing_side=command.get('side')) if command else None
                    history=history_result(row,context)
                    if not context and latest and latest.get('error_code')=='UNVERIFIED_CLOSE_ORDER':return deepcopy(latest)
                    latest=_advance_order(latest,history)
            return deepcopy(latest)

    def activity_snapshot(self) -> dict:
        with self._lock:
            self._start()
            value=self._snapshot_locked()
            history=deepcopy(self._history)
            for data in history.values():
                try:
                    age=(datetime.now(timezone.utc)-datetime.fromisoformat(data['updated_at_utc'])).total_seconds()
                    if self._status!='CONNECTED' or age>45 or age < -5:data['status']='STALE'
                except (KeyError,TypeError,ValueError):data['status']='UNAVAILABLE'
            value['history']=history
            return value

    def bars(self, interval: str) -> dict:
        if interval not in ('5m', '15m', '1h'):
            raise ValueError('unsupported interval')
        with self._lock:
            self._start()
            bars = deepcopy(self._bars.get(interval, []))
            return {'source': 'ctrader_demo_xauusd', 'environment': 'demo',
                    'status': ('CURRENT' if bars and self._status == 'CONNECTED'
                               else 'STALE' if bars else self._status), 'interval': interval,
                    'closed_only': True, 'bars': bars}

    def chart_snapshot(self,interval:str,now_ms:int|None=None) -> dict:
        """Forming bars are exposed only through the drawing stream."""
        value=self.bars(interval)
        with self._lock:
            forming=deepcopy(self._forming.get(interval))
            now_ms=now_ms if now_ms is not None else int(datetime.now(timezone.utc).timestamp()*1000)
            age=now_ms-forming.get('updated_at_ms',0) if forming else None
            span={'5m':300,'15m':900,'1h':3600}[interval]
            if self._status!='CONNECTED' or age is None or not -1000<=age<=5000 or forming['bar']['time']!=now_ms//(span*1000)*span:
                forming=None
            return dict(value,closed_only=False,forming=forming,
                forming_status='CURRENT' if forming else 'WAITING',price_basis='BID',volume_basis='observed_bid_updates')

    def stop(self) -> None:
        with self._lock:
            process, self._process = self._process, None
        if process and process.poll() is None:
            process.terminate()


stream = DemoMarketStream()
atexit.register(stream.stop)
