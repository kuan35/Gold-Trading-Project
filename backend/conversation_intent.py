"""Conservative local interpretation; returned patches never authorize an order.

Only a bounded set of explicit Chinese/English field phrases is supported. Values
stay decimal strings; broker precision, lot rules and price relationships remain
the existing review endpoint's responsibility. Unsupported/ambiguous text is never
partially applied. Previous analysis direction is discussion context, not a default
order side. The supplied draft is read only.
"""
from decimal import Decimal, InvalidOperation
import re
import unicodedata


_NUMBER = r'(?<![\d.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?![\d.])'
# Trader shorthand: 「3930空」「空3930」「可以接多嗎」「long」. A bare 多/空 counts
# only next to a price or as the object of a modal verb, so 多少/多久/清空/差不多
# never select a side.
_NOT_SIDE_BEFORE = r'(?<![多空偏看做清留翻不最很許太較差淨掏落天架真接追放開加進])'
_TAIL = r'(?=$|[\s,，。.!！?？、;；:]|單|嗎|呢|吧|可|好|如何|怎)'
_ASK = r'(?=嗎|呢|吧|$|[\s,，。?？!！])'
_MODAL = r'(?:可以|能|該|要|想|適合|直接)\s*(?:接|追|放|做|開)?'


def _shorthand(char: str) -> str:
    return (_NOT_SIDE_BEFORE + char + r'(?=\s*\d)|\d\s*' + char + _TAIL
            + '|' + _MODAL + char + _ASK)


_SIDE = {
    'BUY': (r'做多|看多|偏多|多單|買進|買入|買單|買在|接多|追多|抄底|進多|開多|加多|翻多'
            r'|(?<![a-z])(?:buy|long)(?![a-z])|' + _shorthand('多')
            + r'|\d\s*買' + _ASK + r'|(?:可以|能|該|要|適合|現在)\s*買' + _ASK),
    'SELL': (r'做空|看空|偏空|空單|賣出|賣單|賣在|追空|放空|摸頂|進空|開空|加空|翻空'
             r'|(?<![a-z])(?:sell|short)(?![a-z])|' + _shorthand('空')
             + r'|\d\s*賣' + _ASK + r'|(?:可以|能|該|要|適合|現在)\s*賣' + _ASK),
}
_COMPARE = (r'多\s*(?:還是|或是|或|vs\.?|/|跟|與|和)\s*(?:做|偏|看)?空'
            r'|空\s*(?:還是|或是|或|vs\.?|/|跟|與|和)\s*(?:做|偏|看)?多'
            r'|買\s*(?:還是|或是|或)\s*賣|賣\s*(?:還是|或是|或)\s*買'
            r'|(?<![a-z])(?:long\s*(?:or|vs\.?|/)\s*short|short\s*(?:or|vs\.?|/)\s*long)(?![a-z])')
_QUESTION_FORMS = r'要不要|該不該|能不能|可不可以|好不好|會不會|是不是|有沒有|適不適合|行不行'
_LABELS = {
    'lot': r'手數|lot(?:s)?', 'limit_price': r'限價|進場價|委託價',
    'sl': r'停損|止損|(?<![a-z])sl(?![a-z])',
    'tp': r'停利|止盈|(?<![a-z])tp(?![a-z])',
}
_AFTER = {'limit_price': r'進場|入場|進(?![步化行])', 'sl': _LABELS['sl'], 'tp': _LABELS['tp']}
_LINK = r'\s*(?:(?:改成|改為|修改為|調整為|設為|設定為|設定|設在|設|改|為|是|到|:|=)\s*)?'
_CLEAR = r'清空|清除|移除|刪除|取消|不設(?:定)?|不要'


def _positive_string(value: str) -> str | None:
    try:
        number = Decimal(value)
        return value.lstrip('+') if number.is_finite() and number > 0 else None
    except InvalidOperation:
        return None


def _extract_fields(text: str) -> tuple[dict, bool]:
    """Return only explicit values and an ambiguity flag; never infer units."""
    fields: dict = {}
    ambiguous = False
    for side, pattern in _SIDE.items():
        if re.search(pattern, text):
            if 'side' in fields:
                ambiguous = True
            fields['side'] = side
    types = [value for value, pattern in (
        ('MARKET', r'市價|\bmarket\b'), ('LIMIT', r'限價|\blimit\b')
    ) if re.search(pattern, text)]
    if len(types) > 1:
        ambiguous = True
    elif types:
        fields['order_type'] = types[0]

    for field, label in _LABELS.items():
        values = re.findall(r'(?:' + label + ')' + _LINK + '(' + _NUMBER + ')', text)
        if field == 'lot':
            values += re.findall('(' + _NUMBER + r')\s*(?:手|\blots?\b)', text)
        if field == 'limit_price':
            # A stated entry price is preserved but doesn't itself imply LIMIT.
            values += re.findall(r'(?:買在|賣在|做多|做空|接多|追多|追空|放空|(?<![a-z])(?:long|short|buy|sell)(?![a-z])|'
                                 + _NOT_SIDE_BEFORE + r'[多空])\s*(' + _NUMBER + r')(?!\s*(?:手|lots?\b))', text)
            values += re.findall('(' + _NUMBER + r')\s*(?:附近|左右|上下)?\s*(?:可以|能|要|該|適合)?\s*(?:接|追|放|做)?[多空]' + _TAIL, text)
            values += re.findall(r'(?:進場|入場|(?<![a-z])entry(?![a-z]))' + _LINK + '(' + _NUMBER + ')', text)
        # Traders also write the price first (「3955停損」「3940進」); used only
        # when the label-first form is absent, so 「停損3945停利3990」 stays exact.
        if not values and field in _AFTER:
            values = re.findall('(' + _NUMBER + r')\s*(?:' + _AFTER[field] + ')', text)
        distinct = list(dict.fromkeys(values))
        clear = field in ('sl', 'tp') and bool(re.search(
            r'(?:' + _CLEAR + r')\s*(?:' + label + r')|(?:' + label + r')\s*(?:' + _CLEAR + ')', text))
        # One clear instruction can apply to a joined SL/TP pair.
        if field in ('sl', 'tp') and re.search(r'(?:' + _CLEAR + r')\s*(?:停損|止損|sl)\s*(?:和|及|與|、|/|跟)\s*(?:停利|止盈|tp)', text):
            clear = True
        if len(distinct) > 1 or (clear and distinct):
            ambiguous = True
        elif clear:
            fields[field] = None
        elif distinct:
            value = _positive_string(distinct[0])
            if value is None:
                ambiguous = True
            else:
                fields[field] = value

    # Alternatives, ranges, percentages or relative amounts require explicit input.
    if re.search(r'\d\s*(?:或(?:者)?|還是|到|至|~|～|—)\s*[\d.]|\d\s*(?:點|pips?\b|美元|美金|%|百分)', text):
        ambiguous = True
    # Explicitly clearing optional stops is allowed; other negation cannot be
    # interpreted as the opposite direction or ignored while patching a field.
    stop_label = r'(?:停損|止損|停利|止盈|sl|tp)'
    if re.search(stop_label + r'\s*(?:不要|不設(?:定)?)\s*(?:清空|清除|取消|移除|刪除|改|設|\d)', text):
        ambiguous = True
    without_clears = re.sub(r'(?:' + _CLEAR + r')\s*' + stop_label, '', text)
    without_clears = re.sub(stop_label + r'\s*(?:' + _CLEAR + ')', '', without_clears)
    if fields and re.search(r'不|別|勿|否定|\bnot\b|\bdon.t\b', without_clears):
        ambiguous = True
    if re.search(r'(?:nan|inf(?:inity)?)\b', text):
        ambiguous = True
    if re.search(r'\d,\d|\d[\d.]*\.\d*\.', text):
        ambiguous = True
    # Don't ignore an incomplete explicit field edit and apply another field.
    for field, label in _LABELS.items():
        if re.search(r'(?:' + label + r')\s*(?:改成|改為|設為|設定為)', text) and field not in fields:
            ambiguous = True
        if re.search(r'(?:' + label + ')' + _LINK + r'[-+\d.]', text) and field not in fields:
            ambiguous = True
    return fields, ambiguous


def _sides(text: str) -> list[str]:
    return [side for side, pattern in _SIDE.items() if re.search(pattern, text)]


def _negated_side(text: str) -> bool:
    plain = re.sub(_QUESTION_FORMS, ' ', text)
    return bool(re.search(r'(?:不|別|勿|沒)\s*(?:要|想|該|能|可以|會|是|用)?\s*(?:再)?\s*'
                          r'(?:做|接|追|放|開|加)?\s*(?:多|空|買|賣|buy|sell|long|short)', plain))


_HOLDING = r'空單|多單|持倉|部位|倉位|這筆單|我的單'
_LEVEL_LABELS = ('停損', '止損', '停利', '止盈', '(?<![a-z])sl(?![a-z])', '(?<![a-z])tp(?![a-z])')
# A share such as 「停利30%」「停損三成」 is not a price.
_PROTECT_LEVEL = r'\s*(?:移到|移至|改成|改為|改到|調到|調整到|設在|設為|設到|設|改|到|:|=)?\s*(' + _NUMBER + r')(?!\s*(?:[%％]|成))'


def _account_action(text: str) -> dict | None:
    """Parse an imperative account action; targets are resolved on screen."""
    held = [side for side, word in (('BUY', '多單'), ('SELL', '空單')) if word in text]
    side = held[0] if len(held) == 1 else None
    if re.search(_HOLDING, text) and re.search(r'停損|止損|停利|止盈|(?<![a-z])(?:sl|tp)(?![a-z])', text):
        levels = {}
        for field, label in (('sl', r'停損|止損|(?<![a-z])sl(?![a-z])'), ('tp', r'停利|止盈|(?<![a-z])tp(?![a-z])')):
            found = re.findall('(?:' + label + ')' + _PROTECT_LEVEL, text)
            if len(set(found)) == 1 and _positive_string(found[0]):
                levels[field] = _positive_string(found[0])
        if levels:
            # 「停利3850平一半」: a 分批 leg for that share instead of the whole-position level.
            pct = _close_pct(re.sub('(?:' + '|'.join(_LEVEL_LABELS) + ')' + _PROTECT_LEVEL, ' ', text))
            leg = pct is not None and pct != '100'
            return dict(kind='PROTECT', side=side, price=None, all=False, partial=leg, pct=pct if leg else None, **levels)
        return None
    if re.search(r'撤單|撤掉|撤銷|刪掉掛單|取消(?:既有|券商|這張|這筆|全部|所有)?(?:\S{0,6})?(?:掛單|委託|訂單)', text):
        prices = re.findall(_NUMBER, text)
        return dict(kind='CANCEL', side=side, price=_positive_string(prices[0]) if len(prices) == 1 else None,
                    all=bool(re.search(r'全部|所有', text)), partial=False)
    if re.search(r'平倉|平掉|出場|砍掉|砍單|全平|平一半|平半|減碼|減倉|平\s*(?:[1-9]|[一二兩三四五六七八九])\s*成|平\s*\d{1,3}(?:\.\d+)?\s*[%％]|平\s*[三四]分之[一二三]', text):
        pct = _close_pct(text)
        whole = bool(re.search(r'全部|全平|所有', text)) and pct is None
        return dict(kind='CLOSE', side=side, price=None, all=whole,
                    partial=pct != '100' and not whole and (pct is not None or bool(re.search(r'一半|部分|平半|減碼|減倉', text))),
                    pct=pct)
    return None


_TENTHS = {'一': 1, '二': 2, '兩': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
_FRACTIONS = {'四分之一': '25', '三分之一': '33', '三分之二': '67', '四分之三': '75'}


def _close_pct(text: str) -> str | None:
    """減碼 share as a percentage string: 30%、百分之30、三成、一半、四分之一."""
    found = re.search(r'(\d{1,3}(?:\.\d+)?)\s*[%％]|百分之\s*(\d{1,3}(?:\.\d+)?)', text)
    if found:
        value = Decimal(found.group(1) or found.group(2))
        return format(value.normalize(), 'f') if 0 < value <= 100 else None
    tenths = re.search(r'([1-9]|[一二兩三四五六七八九])\s*成', text)
    if tenths:
        digit = tenths.group(1)
        return str((int(digit) if digit.isdigit() else _TENTHS[digit]) * 10)
    fraction = next((pct for word, pct in _FRACTIONS.items() if word in text), None)
    if fraction:
        return fraction
    return '50' if re.search(r'一半|平半', text) else None


def _missing(fields: dict) -> list[str]:
    missing = [key for key in ('side', 'lot', 'order_type') if fields.get(key) in (None, '')]
    if fields.get('order_type') == 'LIMIT' and fields.get('limit_price') in (None, ''):
        missing.append('limit_price')
    return missing


def interpret_message(message: str, draft: dict | None = None,
                      analysis_side: str | None = None) -> dict:
    """Classify text and propose an explicit patch without mutating input state.

    ``proposal`` contains explicit candidate fields for a deliberate apply action;
    it is not permission to mutate a draft. ``patch`` is nonempty only for an
    unambiguous PREPARE/EDIT. Missing required fields do not trigger defaults, and
    SL/TP are never required. Unsupported grammar falls back to discussion or a
    single clarification; this is not a general natural-language trading parser.
    """
    text = unicodedata.normalize('NFKC', message).strip().lower()
    previous_side = analysis_side if analysis_side in ('BUY', 'SELL') else None

    def result(intent: str, *, side=None, patch=None, proposal=None,
               explanation='', missing=None, focus=None, action=None) -> dict:
        return dict(intent=intent, analysis_side=side, patch=patch or {},
                    proposal=proposal or {}, message=explanation,
                    missing_fields=missing or [], focus=focus, action=action)

    if not text:
        return result('CLARIFY', explanation='請說明要分析的盤面或要準備的委託。')
    educational = bool(re.search(r'如何|怎麼|是什麼|意思|教我|流程', text))
    if re.search(r'實盤|真實資金', text) and not educational:
        return result('UNSUPPORTED', explanation='要用真實資金請先在畫面上方切換到 LIVE，再說要下的單；系統會產生確認卡由你按確認。')
    # 2026-11-12: imperative close/cancel/protect requests become a card the
    # user confirms; questions about them stay discussion.
    asking = bool(re.search(r'要不要|該不該|能不能|可不可以|會怎樣|會不會|是否|應該|建議|什麼時候|何時|為什麼|嗎|呢|[?？]', text))
    narrated = bool(re.search(r'(?:已經|已|剛剛|剛)\S{0,4}(?:平倉|出場|撤單|減碼|減倉|平掉)|(?:平倉|出場|撤單|減碼|減倉|平掉)了', text))
    action = None if educational or asking or narrated else _account_action(text)
    if action:
        labels = {'CLOSE': '減碼' if action.get('partial') else '平倉', 'CANCEL': '取消掛單', 'PROTECT': '修改停損停利'}
        return result('ACCOUNT_ACTION', action=action,
                      explanation=f'已準備{labels[action["kind"]]}確認卡；按確認前不會送出。')
    sides = _sides(text)
    prepare = bool(re.search(r'準備|建立|新增|開一張|下單|幫我(?:買進|買入|賣出)|\bprepare\b|\bcreate\b', text))
    edit = bool(re.search(r'改成|改為|改做|修改|調整|設為|設定|清空|清除|移除|刪除|取消(?:sl|tp|停損|停利)', text))
    fields, ambiguous = _extract_fields(text)
    # Comparing bullish/bearish signals is not a request for two order sides.
    # Keep this exception qualitative and read-only: any quantity or order edit
    # goes through the original ambiguity checks below.
    overview = (re.search(r'盤面|走勢',text) and re.search(r'訊號|信號',text)
                and '偏多' in text and '偏空' in text
                and not re.search(r'\d|買|賣|做多|做空|下單|委託|準備|建立|修改|改成|改為|設定|手數|停損|停利|限價',text))
    which_side = re.search(_COMPARE, text) or (len(sides) > 1 and re.search(r'哪(?:一)?邊|哪個|比較', text))
    if overview or (which_side and not prepare and not edit and 'lot' not in fields and '各' not in text):
        return result('DISCUSS', focus='COMPARE',
                      explanation='比較做多與做空兩邊的盤面與歷史案例；委託維持原值。')
    side = fields.get('side')
    hypothetical = bool(re.search(r'如果|假如|假設|倘若|萬一|若|要是|想知道|想問|請問|會怎樣|好嗎|可以嗎|\bif\b|what if', text))
    opinion = bool(re.search(r'覺得|認為|看法|可以嗎|適合嗎|是否|怎麼|如何|會不會|分析|討論|' + _QUESTION_FORMS, text))
    question = hypothetical or educational or opinion or bool(re.search(r'[?？]|嗎|呢', text))
    numeric_edit = any(key in fields for key in ('lot', 'limit_price', 'sl', 'tp'))
    # A trader's plan (「3930空，停損3945」) without size or order type is discussed
    # with its levels; only explicit order wording edits the ticket.
    plan_only = 'side' in fields and not ({'lot', 'order_type'} & fields.keys())
    order_like = prepare or edit or (draft is not None and bool(fields) and not question
                                     and not (plan_only and not ambiguous))
    stated_entry = ('limit_price' in fields and 'order_type' not in fields
                    and re.search(r'買在|賣在|進場價|委託價', text))
    if ambiguous or (stated_entry and order_like):
        if order_like or (len(sides) > 1 and numeric_edit):
            return result('CLARIFY', explanation='請明確指定單一方向、手數、單型與絕對價格；這次尚未修改委託。')
        # A question with a range, points or negation still deserves an answer;
        # it just never becomes an order field.
        guess = sides[0] if len(sides) == 1 and not _negated_side(text) else None
        return result('DISCUSS', side=guess if sides else previous_side,
                      explanation='先依盤面回答；這句有區間、點數或否定字眼，不會拿來改委託。')
    if (hypothetical or educational or (opinion and not prepare and not edit)
            or (plan_only and not prepare and not edit)):
        return result('DISCUSS', side=side or previous_side, proposal=fields,
                      explanation='依此方向與點位分析；準備中的委託保留原值。')
    if prepare or edit or (draft is not None and numeric_edit):
        intent = 'EDIT' if draft is not None and not prepare else 'PREPARE'
        if not fields and edit:
            return result('CLARIFY', explanation='請指定要修改的欄位與數值。')
        effective = dict(draft or {})
        effective.update(fields)
        return result(intent, side=side, patch=fields, proposal=fields,
                      explanation='已辨識明確欄位，仍須檢查委託並由你確認。',
                      missing=_missing(effective))
    return result('DISCUSS', side=side or previous_side, proposal=fields,
                  explanation='依此方向討論盤面；如要建立委託，請明確要求準備委託。')
