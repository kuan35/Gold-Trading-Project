"""Official released US data (BLS) as tokenised facts, 2026-11-12 user approval.

Values come from the BLS public API (v1 without a key, v2 with BLS_API_KEY),
are cached locally for six hours and enter the chat only as program tokens, so a
model cannot alter them. They are released values, not market expectations, so
nothing here can say a release was above or below consensus.
"""
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
from threading import RLock
import time
import urllib.request

SERIES = {'CUSR0000SA0': 'cpi', 'CUSR0000SA0L1E': 'core_cpi', 'CES0000000001': 'nfp', 'LNS14000000': 'unemployment'}
TTL = 6 * 3600
DATA_WORDS = r'CPI|通膨|物價|非農|就業|失業|PCE|數據|公布'
MISSING = '資料不足'


def post_json(url, body):
    request = urllib.request.Request(url, data=body.encode(), headers={'Content-Type': 'application/json',
                                                                      'User-Agent': 'GoldDesk/1.0 (local)'})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read(1_000_000))


def _rows(series):
    rows = []
    for row in series.get('data') or []:
        try:
            if str(row['period']).startswith('M') and row['period'] != 'M13':
                rows.append((int(row['year']), int(row['period'][1:]), Decimal(str(row['value']))))
        except (KeyError, ValueError, InvalidOperation, TypeError):
            continue
    return sorted(rows, reverse=True)


def _pct(new, old):
    return format(((new / old - 1) * 100).quantize(Decimal('0.1')), 'f') + '%' if old else MISSING


def summarize(payload):
    by_name = {SERIES[s['seriesID']]: _rows(s) for s in (payload.get('Results') or {}).get('series') or []
               if isinstance(s, dict) and s.get('seriesID') in SERIES}
    values = dict(cpi_mom=MISSING, cpi_yoy=MISSING, core_cpi_mom=MISSING, nfp_change=MISSING, unemployment=MISSING,
                  data_period_state=MISSING)
    cpi = by_name.get('cpi') or []
    if cpi:
        year, month, latest = cpi[0]
        values['data_period_state'] = f'{year}年{month}月'
        previous = next((v for y, m, v in cpi if (y, m) == ((year, month - 1) if month > 1 else (year - 1, 12))), None)
        year_ago = next((v for y, m, v in cpi if (y, m) == (year - 1, month)), None)
        values['cpi_mom'] = _pct(latest, previous) if previous else MISSING
        values['cpi_yoy'] = _pct(latest, year_ago) if year_ago else MISSING
    core = by_name.get('core_cpi') or []
    if len(core) > 1:
        values['core_cpi_mom'] = _pct(core[0][2], core[1][2])
    nfp = by_name.get('nfp') or []
    if len(nfp) > 1:
        values['nfp_change'] = format((nfp[0][2] - nfp[1][2]).normalize(), 'f') + '千人'
    jobless = by_name.get('unemployment') or []
    if jobless:
        values['unemployment'] = format(jobless[0][2], 'f') + '%'
    return values


class MacroData:
    def __init__(self, root, *, fetch=post_json, clock=time.time):
        self.path = Path(root) / 'macro-data.json'
        self.fetch, self.clock, self.lock = fetch, clock, RLock()

    def _payload(self):
        with self.lock:
            try:
                cached = json.loads(self.path.read_text(encoding='utf8'))
                if self.clock() - cached['fetched'] < TTL:
                    return cached['payload'], cached['fetched']
            except (OSError, ValueError, KeyError, TypeError):
                pass
            key = os.getenv('BLS_API_KEY', '').strip()
            url = 'https://api.bls.gov/publicAPI/' + ('v2' if key else 'v1') + '/timeseries/data/'
            body = dict(seriesid=list(SERIES), **({'registrationkey': key} if key else {}))
            payload = self.fetch(url, json.dumps(body))
            if not isinstance(payload, dict) or payload.get('status') != 'REQUEST_SUCCEEDED':
                raise ValueError('BLS request not successful')
            now = self.clock()
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(dict(fetched=now, payload=payload)), encoding='utf8')
            temp.replace(self.path)
            return payload, now

    def fact(self):
        try:
            payload, _ = self._payload()
            values = dict(summarize(payload), data_status_state='美國勞工統計局（BLS）已公布值')
        except (OSError, ValueError, KeyError, TypeError):
            values = dict(summarize({}), data_status_state='官方數據暫時讀不到，未用舊值或推估補上')
        text = ('最新美國官方數據BLS（{{data_status_state}}，期間{{data_period_state}}）：CPI月增{{cpi_mom}}、年增{{cpi_yoy}}；'
                '核心CPI月增{{core_cpi_mom}}；非農就業較前月增減{{nfp_change}}；失業率{{unemployment}}。'
                '這些是公布值，不是市場預期，不能據此判斷高於或低於預期。')
        return dict(id='macro.data', text=text, values=values)


def wants_data(question):
    import re
    return bool(re.search(DATA_WORDS, str(question), re.I))
