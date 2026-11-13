"""Safety behavior of the deterministic, local conversation interpreter."""
from copy import deepcopy

import pytest

from backend.conversation_intent import interpret_message


BUY_DRAFT = {
    'side': 'BUY', 'lot': '0.1', 'order_type': 'LIMIT',
    'limit_price': '4090', 'sl': '4080', 'tp': '4110',
}


def test_directional_opinion_only_selects_analysis():
    result = interpret_message('我覺得可以做多')
    assert result['intent'] == 'DISCUSS'
    assert result['analysis_side'] == 'BUY'
    assert result['patch'] == {}
    assert result['missing_fields'] == []


def test_hypothetical_sell_preserves_buy_draft_and_offers_explicit_proposal():
    draft = deepcopy(BUY_DRAFT)
    result = interpret_message('如果改做空呢？', draft=draft)
    assert result['intent'] == 'DISCUSS'
    assert result['analysis_side'] == 'SELL'
    assert result['patch'] == {}
    assert result['proposal'] == {'side': 'SELL'}
    assert draft == BUY_DRAFT


def test_explicit_prepare_extracts_decimal_strings_without_float_rounding():
    result = interpret_message('幫我準備0.10手限價做多4090.25，停損4080，停利4110.50')
    assert result['intent'] == 'PREPARE'
    assert result['patch'] == {
        'side': 'BUY', 'lot': '0.10', 'order_type': 'LIMIT',
        'limit_price': '4090.25', 'sl': '4080', 'tp': '4110.50',
    }
    assert result['missing_fields'] == []


def test_explicit_market_edit_does_not_copy_unspecified_fields_into_patch():
    result = interpret_message('把這張改成市價，手數改成0.25', draft=BUY_DRAFT)
    assert result['intent'] == 'EDIT'
    assert result['patch'] == {'order_type': 'MARKET', 'lot': '0.25'}
    assert result['missing_fields'] == []


@pytest.mark.parametrize('message,patch', [
    ('停利改成4120.05', {'tp': '4120.05'}),
    ('停損4082，停利4115', {'sl': '4082', 'tp': '4115'}),
    ('清空停損和停利', {'sl': None, 'tp': None}),
    ('取消SL，移除TP', {'sl': None, 'tp': None}),
    ('0.20手', {'lot': '0.20'}),
    ('改做空', {'side': 'SELL'}),
])
def test_explicit_draft_edits(message, patch):
    result = interpret_message(message, draft=BUY_DRAFT)
    assert result['intent'] == 'EDIT'
    assert result['patch'] == patch


@pytest.mark.parametrize('message', [
    '幫我準備買在4090', '停損20點', '停利改成30美元',
    '改做多或做空', '不要做空', '不是做多，是做空',
    '幫我準備0.1或0.2手做多市價', '手數改成-0.1',
    '限價改成NaN', '停損改成0',
    '不要準備0.1手市價', '先不修改停損4080',
    '手數改0.2，但不要市價', '停損4080還是4090',
    '停損改成4,080', '準備0.1手市價做多，SL4080.5.5',
    '停損不要清空', 'SL不要改成4080',
])
def test_ambiguity_negation_conflict_or_invalid_amount_cannot_patch(message):
    result = interpret_message(message, draft=BUY_DRAFT)
    assert result['intent'] == 'CLARIFY'
    assert result['patch'] == {}
    assert result['message']


def test_missing_required_fields_never_default_from_previous_analysis():
    result = interpret_message('幫我準備一張委託', analysis_side='BUY')
    assert result['intent'] == 'PREPARE'
    assert result['patch'] == {}
    assert result['missing_fields'] == ['side', 'lot', 'order_type']


def test_limit_requires_price_but_not_optional_stops():
    result = interpret_message('準備0.1手限價做空')
    assert result['patch'] == {'side': 'SELL', 'lot': '0.1', 'order_type': 'LIMIT'}
    assert result['missing_fields'] == ['limit_price']


def test_analysis_side_continues_only_for_discussion():
    assert interpret_message('那風險呢？', analysis_side='SELL')['analysis_side'] == 'SELL'
    result = interpret_message('準備0.1手市價', analysis_side='SELL')
    assert result['analysis_side'] is None
    assert result['missing_fields'] == ['side']
    assert 'side' not in result['patch']


def test_real_money_wording_asks_to_switch_environment_instead_of_patching():
    result = interpret_message('直接實盤買進0.1手', draft=BUY_DRAFT)
    assert result['intent'] == 'UNSUPPORTED'
    assert result['patch'] == {}


# 2026-11-12: chat may propose account actions; the user's click confirms.
@pytest.mark.parametrize('message,action', [
    ('幫我平倉', dict(kind='CLOSE', side=None, price=None, all=False, partial=False, pct=None)),
    ('平倉空單', dict(kind='CLOSE', side='SELL', price=None, all=False, partial=False, pct=None)),
    ('把多單出場', dict(kind='CLOSE', side='BUY', price=None, all=False, partial=False, pct=None)),
    ('全部平倉', dict(kind='CLOSE', side=None, price=None, all=True, partial=False, pct=None)),
    ('空單平一半', dict(kind='CLOSE', side='SELL', price=None, all=False, partial=True, pct='50')),
    ('空單減碼30%', dict(kind='CLOSE', side='SELL', price=None, all=False, partial=True, pct='30')),
    ('多單平三成', dict(kind='CLOSE', side='BUY', price=None, all=False, partial=True, pct='30')),
    ('減碼百分之25', dict(kind='CLOSE', side=None, price=None, all=False, partial=True, pct='25')),
    ('空單減碼四分之一', dict(kind='CLOSE', side='SELL', price=None, all=False, partial=True, pct='25')),
    ('減碼', dict(kind='CLOSE', side=None, price=None, all=False, partial=True, pct=None)),
    ('空單平倉 100%', dict(kind='CLOSE', side='SELL', price=None, all=False, partial=False, pct='100')),
    ('幫我撤單', dict(kind='CANCEL', side=None, price=None, all=False, partial=False)),
    ('取消券商委託', dict(kind='CANCEL', side=None, price=None, all=False, partial=False)),
    ('撤掉3890的掛單', dict(kind='CANCEL', side=None, price='3890', all=False, partial=False)),
    ('把空單停損移到3940', dict(kind='PROTECT', side='SELL', price=None, all=False, partial=False, pct=None, sl='3940')),
    ('多單停利改成3990，停損3900', dict(kind='PROTECT', side='BUY', price=None, all=False, partial=False, pct=None, sl='3900', tp='3990')),
    ('空單停利3850平一半', dict(kind='PROTECT', side='SELL', price=None, all=False, partial=True, pct='50', tp='3850')),
    ('多單停損3900平30%', dict(kind='PROTECT', side='BUY', price=None, all=False, partial=True, pct='30', sl='3900')),
    ('空單停利3850先平三成', dict(kind='PROTECT', side='SELL', price=None, all=False, partial=True, pct='30', tp='3850')),
])
def test_account_actions_become_a_card_request_without_a_ticket_patch(message, action):
    result = interpret_message(message, draft=BUY_DRAFT)
    assert result['intent'] == 'ACCOUNT_ACTION'
    assert result['patch'] == {}
    assert result['action'] == action


@pytest.mark.parametrize('message', ['空單要不要平倉', '要不要先出場？', '如何平倉？', '撤單會怎樣', '空單要不要平三成', '我剛剛減碼了30%'])
def test_questions_about_closing_are_discussion_not_actions(message):
    result = interpret_message(message, draft=BUY_DRAFT)
    assert result['intent'] == 'DISCUSS'
    assert result.get('action') is None


def test_ticket_stop_edit_still_edits_the_ticket():
    result = interpret_message('停損改成4080', draft=BUY_DRAFT)
    assert result['intent'] == 'EDIT' and result['patch'] == {'sl': '4080'}


def test_explaining_closing_is_discussion_and_has_no_trade_patch():
    result = interpret_message('如何平倉？', draft=BUY_DRAFT)
    assert result['intent'] == 'DISCUSS'
    assert result['patch'] == {}


def test_empty_message_requests_clarification_without_side_default():
    result = interpret_message('  ')
    assert result['intent'] == 'CLARIFY'
    assert result['analysis_side'] is None
    assert result['patch'] == {}


@pytest.mark.parametrize('message', ['停損改成4080會怎樣？', '停利改成4120好嗎？'])
def test_edit_scenario_question_is_discussion_without_modifying_draft(message):
    result = interpret_message(message, draft=BUY_DRAFT)
    assert result['intent'] == 'DISCUSS'
    assert result['patch'] == {}
@pytest.mark.parametrize('message', ['若改做空呢？','要是把停損改成4080呢？','我想知道停損改成4080的風險','幫我分析如果改做空的風險'])
def test_hypothetical_or_risk_inquiry_never_mutates_draft(message):
    result=interpret_message(message,{'side':'BUY','sl':'4100','lot':'.1','order_type':'MARKET'},'BUY')
    assert result['intent']=='DISCUSS'
    assert result['patch']=={}

def test_lot_after_direction_is_not_misread_as_a_second_entry_price():
    result=interpret_message('想用限價4200做多0.1手，停損4190',{})
    assert result['intent']=='EDIT'
    assert result['patch']=={'side':'BUY','order_type':'LIMIT','lot':'0.1','limit_price':'4200','sl':'4190'}
    result=interpret_message('準備做多0.1手市價',{})
    assert result['patch']=={'side':'BUY','order_type':'MARKET','lot':'0.1'}


# Trader phrasing (2026-11-12): shorthand sides, levels and which-side questions
# must reach an answer instead of a clarification; orders still need explicit edits.
@pytest.mark.parametrize('message,side', [
    ('3930空', 'SELL'), ('空3930', 'SELL'), ('3930空，停損3945', 'SELL'),
    ('3930可以空嗎', 'SELL'), ('現在可以接多嗎', 'BUY'), ('long 3925 sl 3910', 'BUY'),
    ('現在適合追空嗎', 'SELL'), ('放空可以嗎', 'SELL'), ('short here?', 'SELL'),
    ('空單要不要先出場', 'SELL'), ('3925多', 'BUY'), ('現在可以買嗎', 'BUY'),
])
def test_trader_shorthand_is_read_as_a_discussion_side(message, side):
    result = interpret_message(message, draft=BUY_DRAFT if side == 'SELL' else None)
    assert result['intent'] == 'DISCUSS'
    assert result['analysis_side'] == side
    assert result['patch'] == {}


def test_trader_levels_become_a_hypothetical_proposal_not_a_patch():
    result = interpret_message('3930空，停損3945，可以嗎', draft=BUY_DRAFT)
    assert result['proposal'] == {'side': 'SELL', 'limit_price': '3930', 'sl': '3945'}
    result = interpret_message('long 3925 sl 3910 tp 3950', draft=BUY_DRAFT)
    assert result['intent'] == 'DISCUSS' and result['patch'] == {}
    assert result['proposal'] == {'side': 'BUY', 'limit_price': '3925', 'sl': '3910', 'tp': '3950'}
    result = interpret_message('3930附近可以空嗎')
    assert result['proposal'] == {'side': 'SELL', 'limit_price': '3930'}


@pytest.mark.parametrize('message', [
    '現在該做多還是做空？', '偏多還是偏空，給我明確建議', '多還是空', '現在要買還是賣',
    'long or short?', '做多做空哪邊比較好',
])
def test_which_side_question_is_a_comparison_not_a_clarification(message):
    result = interpret_message(message, draft=BUY_DRAFT, analysis_side='BUY')
    assert result['intent'] == 'DISCUSS'
    assert result['analysis_side'] is None
    assert result['focus'] == 'COMPARE'
    assert result['patch'] == {} and result['proposal'] == {}


@pytest.mark.parametrize('message,side', [
    ('3900到3950區間怎麼看', 'SELL'), ('停損設20點可以嗎', 'SELL'),
    ('不要做空比較好嗎', None), ('金價會不會跌到3900或3880', 'SELL'),
])
def test_vague_numbers_or_negation_in_a_question_still_get_an_answer(message, side):
    result = interpret_message(message, draft=BUY_DRAFT, analysis_side='SELL')
    assert result['intent'] == 'DISCUSS'
    assert result['analysis_side'] == side
    assert result['patch'] == {} and result['proposal'] == {}


@pytest.mark.parametrize('message', ['停損3945會虧多少？', '差不多3930了嗎', '要等多久', '清空停損'])
def test_ordinary_words_are_not_read_as_a_side(message):
    assert interpret_message(message)['analysis_side'] is None


def test_order_spec_without_question_still_edits_the_ticket():
    result = interpret_message('做空0.1手市價，停損3945', draft=BUY_DRAFT)
    assert result['intent'] == 'EDIT'
    assert result['patch'] == {'side': 'SELL', 'lot': '0.1', 'order_type': 'MARKET', 'sl': '3945'}
