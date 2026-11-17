"""Candle chart image and raw bars for model chart reading (2026-11-17).

Built only from one saved analysis snapshot: the same completed bars and
program lines the trader sees. No account data, no model output. The PNG is
deterministic for a snapshot, so the image the model read can be re-rendered
later for the trader to inspect.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from io import BytesIO
from math import isfinite

WINDOWS = {'5m': 60, '1h': 20}
LABELS = {'5m': '5m', '1h': '1h'}
FIELDS = ('open', 'high', 'low', 'close')
FIELD_NAMES = {'open': '開', 'high': '最高', 'low': '最低', 'close': '收'}


def _price(value):
    """Two-decimal price string, as the model must copy it."""
    number = Decimal(str(value))
    if not number.is_finite() or number <= 0:
        raise ValueError('invalid price')
    return format(number.quantize(Decimal('0.01')), 'f')


def _clock(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime('%H:%M')


def _line_kind(layer_id):
    if '.support.' in layer_id:
        return 'S'
    if '.resistance.' in layer_id:
        return 'R'
    if layer_id == 'advice.stop':
        return 'Stop'
    if layer_id == 'advice.target':
        return 'Target'
    if layer_id == 'f5.range-high':
        return 'RangeHi'
    if layer_id == 'f5.range-low':
        return 'RangeLo'
    return None


def chart_input(analysis, context=None):
    """Closed bars and program lines of one snapshot, or None when 5m is missing.

    `analysis` is bundle['charts']['analysis']. Bars stay as plotted by the
    snapshot (already completed at the saved cutoff); nothing is resampled.
    """
    frames = (analysis or {}).get('frames') or {}
    result = dict(as_of_utc=(analysis or {}).get('as_of_utc'), frames={}, bid=None)
    for interval, size in WINDOWS.items():
        frame = frames.get(interval) or {}
        bars = frame.get('bars') or []
        if (frame.get('quality') or {}).get('status') in ('invalid', 'stale', 'unavailable') or not bars:
            continue
        try:
            rows = [dict(time=int(b['time']), **{k: _price(b[k]) for k in FIELDS},
                         volume=b['volume'] if type(b.get('volume')) is int and b['volume'] >= 0 else None) for b in bars]
        except (KeyError, TypeError, ValueError, InvalidOperation):
            continue
        lines, regions = [], []
        for layer in frame.get('layers') or []:
            try:
                if layer.get('kind') == 'line' and _line_kind(str(layer.get('id'))):
                    lines.append(dict(kind=_line_kind(str(layer['id'])), price=_price(layer['price'])))
                elif layer.get('kind') == 'region' and layer.get('id') == 'f5.fixed-range':
                    regions.append(dict(start=int(layer['start_time']), end=int(layer['end_time']),
                                        high=_price(layer['high']), low=_price(layer['low'])))
            except (KeyError, TypeError, ValueError, InvalidOperation):
                continue
        result['frames'][interval] = dict(all=rows, bars=rows[-size:], lines=lines, regions=regions)
    if '5m' not in result['frames']:
        return None
    quote = next((f for f in (context or {}).get('facts', []) if f.get('id') == 'quote'), None)
    try:
        result['bid'] = _price(quote['values']['bid']) if quote else None
    except (KeyError, TypeError, ValueError, InvalidOperation):
        result['bid'] = None
    return result


def bars_payload(inputs):
    """Rows [UTC HH:MM, open, high, low, close, tick volume]; only the prices may be quoted."""
    payload = dict(columns=['UTC時間', '開', '高', '低', '收', '量(tick)'])
    for interval, frame in inputs['frames'].items():
        payload[interval] = [[_clock(b['time'])] + [b[k] for k in FIELDS] + [b['volume']] for b in frame['bars']]
    lines = [dict(interval=i, kind=line['kind'], price=line['price'])
             for i, frame in inputs['frames'].items() for line in frame['lines']]
    if lines:
        payload['program_lines'] = lines
    if inputs.get('bid'):
        payload['snapshot_bid'] = inputs['bid']
    return payload


def chart_numbers(inputs):
    """Every quotable bar value and bar time -> where it comes from."""
    refs = {}
    for interval, frame in inputs['frames'].items():
        for bar in frame['bars']:
            clock = _clock(bar['time'])
            refs.setdefault(clock, []).append(dict(interval=interval, time_utc=clock, field='time'))
            for field in FIELDS:
                refs.setdefault(bar[field], []).append(dict(interval=interval, time_utc=clock, field=field, price=bar[field]))
    return refs


def chart_refs(text, numbers):
    """Bar values a model paragraph quoted, each with the bars it matches."""
    import re
    found = []
    for token in dict.fromkeys(re.findall(r'(?<![\d.])\d+(?:\.\d+)?(?![\d.])', text)):
        hits = [r for r in numbers.get(token, []) if r['field'] != 'time']
        if hits:
            found.append(dict(price=token, bars=[dict(interval=h['interval'], time_utc=h['time_utc'],
                                                       field=FIELD_NAMES[h['field']]) for h in hits[:3]]))
    return found


def _moving(values, n):
    out = [None]*len(values)
    for i in range(n-1, len(values)):
        out[i] = sum(values[i-n+1:i+1])/n
    return out


def _ticks(low, high, count=6):
    span = high-low
    if span <= 0:
        return [low]
    raw = span/count
    step = next(s for s in (0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 500, 1000) if s >= raw)
    start = (int(low/step)+1)*step
    ticks = []
    value = start
    while value < high:
        ticks.append(round(value, 2))
        value += step
    return ticks


def render_png(inputs):
    """1200 x 820 PNG: 5m panel (60 bars) above, 1h panel (20 bars) below."""
    from PIL import Image, ImageDraw, ImageFont
    width, height = 1200, 820
    image = Image.new('RGB', (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=13)
    small = ImageFont.load_default(size=11)
    title = ImageFont.load_default(size=15)
    up, down = (22, 140, 82), (200, 52, 52)
    colors = dict(S=(22, 140, 82), R=(200, 52, 52), Stop=(120, 60, 170), Target=(120, 60, 170),
                  RangeHi=(120, 120, 120), RangeLo=(120, 120, 120))
    draw.text((16, 8), 'XAUUSD BID completed candles, time UTC  |  snapshot ' + str(inputs.get('as_of_utc') or '')[:19].replace('T', ' ') +
              '  |  orange MA20, blue MA60, green S / red R = program pivots, bottom bars = tick volume', fill=(30, 30, 30), font=title)
    panels = [('5m', 36, 470), ('1h', 500, 800)]
    for interval, top, bottom in panels:
        frame = inputs['frames'].get(interval)
        left, right = 16, width-190
        draw.rectangle((left, top, right, bottom), outline=(200, 200, 200))
        if not frame:
            draw.text((left+10, top+10), interval+' candles unavailable in this snapshot', fill=(120, 120, 120), font=font)
            continue
        bars = frame['bars']
        closes_all = [float(b['close']) for b in frame['all']]
        ma = {n: _moving(closes_all, n)[-len(bars):] for n in (20, 60)}
        lows = [float(b['low']) for b in bars]
        highs = [float(b['high']) for b in bars]
        low, high = min(lows), max(highs)
        span = max(high-low, 0.5)
        # Program lines near the bars widen the scale; far ones are listed instead.
        near = [line for line in frame['lines'] if low-span*0.6 <= float(line['price']) <= high+span*0.6]
        far = [line for line in frame['lines'] if line not in near]
        prices = [float(line['price']) for line in near]+([float(inputs['bid'])] if inputs.get('bid') else [])
        prices = [p for p in prices if low-span*0.6 <= p <= high+span*0.6]
        low, high = min([low]+prices), max([high]+prices)
        pad = (high-low)*0.06 or 0.5
        low, high = low-pad, high+pad
        # The lower fifth of each panel holds broker tick volume under the candles.
        volume_bottom = bottom-22
        volume_top = volume_bottom-int((bottom-top)*0.2)
        plot_top, plot_bottom = top+26, volume_top-8

        def y(price):
            return plot_bottom-(price-low)/(high-low)*(plot_bottom-plot_top)

        step = (right-left-20)/len(bars)

        def x(i):
            return left+10+step*(i+0.5)

        label = '%s  last %d closed bars' % (LABELS[interval], len(bars))
        draw.text((left+8, top+5), label, fill=(30, 30, 30), font=font)
        for tick in _ticks(low, high):
            draw.line((left, y(tick), right, y(tick)), fill=(236, 236, 236))
            draw.text((right+6, y(tick)-7), '%.2f' % tick, fill=(110, 110, 110), font=small)
        times = {b['time']: i for i, b in enumerate(bars)}
        for region in frame['regions']:
            starts = [i for t, i in times.items() if region['start'] <= t < region['end']]
            if starts:
                draw.rectangle((x(min(starts))-step/2, y(float(region['high'])), x(max(starts))+step/2, y(float(region['low']))),
                               fill=(242, 242, 236), outline=(190, 190, 180))
        every = 12 if interval == '5m' else 4
        shown_day = None
        for i, bar in enumerate(bars):
            if i % every == 0 or i == len(bars)-1:
                draw.line((x(i), volume_bottom, x(i), volume_bottom+4), fill=(150, 150, 150))
                stamp = datetime.fromtimestamp(bar['time'], timezone.utc)
                # The date appears on the first label and wherever the UTC day changes.
                text = stamp.strftime('%m-%d %H:%M') if shown_day != stamp.date() else stamp.strftime('%H:%M')
                shown_day = stamp.date()
                draw.text((x(i)-(34 if len(text) > 5 else 16), volume_bottom+5), text, fill=(90, 90, 90), font=small)
        for n, color in ((20, (230, 140, 30)), (60, (40, 100, 210))):
            points = [(x(i), y(v)) if v is not None and low <= v <= high else None for i, v in enumerate(ma[n])]
            for a, b in zip(points, points[1:]):
                if a and b:
                    draw.line((a, b), fill=color, width=2)
        volumes = [b['volume'] for b in bars if b['volume'] is not None]
        draw.line((left, volume_top-4, right, volume_top-4), fill=(225, 225, 225))
        draw.text((right+6, volume_top), 'Vol (ticks)', fill=(110, 110, 110), font=small)
        draw.text((right+6, volume_bottom+5), 'time UTC', fill=(110, 110, 110), font=small)
        if volumes and max(volumes) > 0:
            draw.text((right+6, volume_top+14), 'max %d' % max(volumes), fill=(110, 110, 110), font=small)
            for i, bar in enumerate(bars):
                if bar['volume'] is None:
                    continue
                height = (volume_bottom-volume_top)*bar['volume']/max(volumes)
                color = (120, 190, 160) if float(bar['close']) >= float(bar['open']) else (225, 150, 150)
                draw.rectangle((x(i)-max(1, step*0.3), volume_bottom-height, x(i)+max(1, step*0.3), volume_bottom), fill=color)
        else:
            draw.text((left+10, volume_top+6), 'tick volume unavailable in this snapshot', fill=(140, 140, 140), font=small)
        body = max(2, int(step*0.62))
        for i, bar in enumerate(bars):
            o, h, l, c = (float(bar[k]) for k in FIELDS)
            color = up if c >= o else down
            draw.line((x(i), y(h), x(i), y(l)), fill=color, width=1)
            y1, y2 = sorted((y(o), y(c)))
            draw.rectangle((x(i)-body/2, y1, x(i)+body/2, max(y2, y1+1)), fill=color)
        labels = [dict(line, color=colors[line['kind']]) for line in near]
        if inputs.get('bid') and low <= float(inputs['bid']) <= high:
            labels.append(dict(kind='Bid', price=inputs['bid'], color=(20, 20, 20)))
        for line in labels:
            yy = y(float(line['price']))
            dash, gap = (2, 6) if line['kind'] == 'Bid' else (7, 12)
            for start in range(left, right, gap):
                draw.line((start, yy, min(start+dash, right), yy), fill=line['color'], width=1)
        # Labels keep price order top to bottom and never overlap each other.
        last = None
        for line in sorted(labels, key=lambda r: -float(r['price'])):
            ty = y(float(line['price']))-7
            if last is not None and ty < last+13:
                ty = last+13
            last = ty
            draw.text((right+64, ty), '%s %s' % (line['kind'], line['price']), fill=line['color'], font=small)
        if far:
            note = 'off chart: ' + ', '.join('%s %s' % (line['kind'], line['price']) for line in far[:4])
            draw.text((left+8, top+22-2), note, fill=(120, 120, 120), font=small)
    buffer = BytesIO()
    image.save(buffer, format='PNG', optimize=False)
    return buffer.getvalue()


def usable(inputs):
    return bool(inputs and all(isfinite(float(b['close'])) for b in inputs['frames']['5m']['bars']))
