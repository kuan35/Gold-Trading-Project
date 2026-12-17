"""Whitelisted explanations of existing context-rule results; never ranks cases."""
from decimal import Decimal,InvalidOperation
import re
from .context_retrieval import METHOD,EVENT_LABELS,TAIL_LABELS,REJECTION_LABELS,THRESHOLDS
from .tick_volume import LIMIT as TICK_LIMIT

STATES={
 'PASSED':('有符合條件的案例','歷史案例通過目前情境試驗條件；不是完全相同或未來勝率。'),
 'NO_RULE_MATCH':('有資料，但沒有符合案例','有可比較案例，但全部未通過條件；另列最接近但未達門檻的案例供參考，不列入統計。'),
 'NO_COMPARABLE_CASES':('沒有合格比較池','沒有同方向、已成熟且觀察窗口不重疊的完整雙週期案例。'),
 'UNCERTAIN_EVENT':('事件階段尚不明確','目前收盤接近固定區間邊界，暫不判定符合案例。'),
 'INSUFFICIENT_DATA':('盤面或案例資料不足','所需已收棒或案例索引不足，不能解讀為所有案例都不像。'),
}
AXES=[('d5','path_distance_pct','五分鐘完整路徑','%'),('d1h','hour_path_distance_pct','一小時完整路徑','%'),
      ('dtail','tail_path_distance_pct','最近半小時路徑','%'),('vol_ratio','volatility_ratio','波動倍率','倍')]


NEAR_REFS='甲乙丙'


def near_cases(retrieval,status,thresholds,result,fact):
    """List up to three closest rejected cases apart from the passed ones.

    They explain how far the market is from any precedent; they are never
    counted, ranked into statistics or used as support for advice.
    """
    result['near_cases']=[]
    if status=='PASSED':return
    for n,case in enumerate((retrieval.get('near_cases') or [])[:len(NEAR_REFS)],1):
        metrics=[]
        for key,field,axis,unit in AXES:
            actual,tolerance=number(case.get(field)),number(thresholds.get(key))
            passed=None if actual is None or tolerance is None else Decimal(actual)<=Decimal(tolerance)
            metrics.append(dict(key=key,label=axis,actual=actual,tolerance=tolerance,unit=unit,passed=passed))
        failed=[str(x) for x in case.get('failed_checks') or []][:6]
        event=case.get('event_label') if case.get('event_label') in EVENT_LABELS.values() else '未知'
        result['near_cases'].append(dict(ref='近似'+NEAR_REFS[n-1],case_id=case.get('id'),metrics=metrics,event=event,
            tail_direction=case.get('tail_direction') if case.get('tail_direction') in TAIL_LABELS.values() else '未知',
            failed_checks=failed,representative=representative(case)))
    if result['near_cases']:
        values={'near_count':str(len(result['near_cases']))};parts=[]
        for n,row in enumerate(result['near_cases'],1):
            values[f'near{n}_failed_state']='、'.join(row['failed_checks']) or '條件未全部通過'
            values[f'near{n}_event_state']=row['event']
            parts.append(row['ref']+'事件{{near'+str(n)+'_event_state}}，未通過：{{near'+str(n)+'_failed_state}}')
        fact('history.near','沒有案例通過全部相似條件。最接近但未達門檻的{{near_count}}筆：'+'；'.join(parts)+'。這些只用來說明目前盤面離歷史前例有多遠，不列入歷史結果分布，也不作為建議依據。',values)


def number(value,places=5):
    try:
        d=Decimal(str(value))
        if not d.is_finite() or d<0:return None
        return f'{d:.{places}f}'
    except (InvalidOperation,ValueError,TypeError):return None


def count(value):return value if type(value) is int and value>=0 else None


def representative(case):
    """Local-only representative row; never a group sum or a net-profit claim."""
    try:
        amount=Decimal(str(case.get('profit')))
        if not amount.is_finite():raise InvalidOperation
        profit=format(amount,'f')
        result='WIN' if amount>0 else 'LOSS' if amount<0 else 'FLAT'
    except (InvalidOperation,ValueError,TypeError):
        result,profit='UNKNOWN',None
    currency=case.get('currency')
    currency=currency.strip().upper() if isinstance(currency,str) else None
    if currency is None or re.fullmatch('[A-Z]{3}',currency) is None:currency=None
    try:
        lot=Decimal(str(case.get('lot')))
        if not lot.is_finite() or lot<=0:raise InvalidOperation
        lot=format(lot,'f')
    except (InvalidOperation,ValueError,TypeError):lot=None
    return dict(result=result,profit=profit,currency=currency,currency_stated=currency is not None,
        side=case.get('side') if case.get('side') in ('BUY','SELL') else None,
        action=case.get('action') if case.get('action') in ('FIRST','ADD') else None,lot=lot)


def distribution(retrieval,status):
    """Use the complete ranked/deduplicated aggregate, never displayed rows."""
    keys=('total','wins','losses','flat','unknown')
    values={key:count(retrieval.get(key)) for key in keys}
    if (status=='INSUFFICIENT_DATA' or any(value is None for value in values.values()) or
            sum(values[key] for key in keys[1:])!=values['total'] or
            (status!='PASSED' and values['total']!=0)):
        values={key:None for key in keys}
    return dict(**values,basis='符合群代表單筆的歷史結果分布')


def valid_pass(retrieval,comparison):
    try:
        cases=retrieval['cases'];limits=comparison['thresholds']
        total=count(retrieval['total']);eligible=count(comparison['eligible_rows'])
        if not isinstance(cases,list) or not cases or total is None or eligible is None or not len(cases)<=total<=eligible:return False
        for key,expected in THRESHOLDS.items():
            if Decimal(str(limits[key]))!=Decimal(str(expected)):return False
        for case in cases:
            if not isinstance(case,dict) or not isinstance(case.get('id'),str) or not case['id']:return False
            check=case.get('context_check')
            if not isinstance(check,dict) or check.get('passed') is not True:return False
            for key,field,_,_ in AXES:
                actual=Decimal(str(case[field]));limit=Decimal(str(limits[key]))
                if not actual.is_finite() or actual<(1 if key=='vol_ratio' else 0) or actual>limit:return False
            tick=comparison.get('tick_volume') or {}
            if tick.get('enabled'):
                check=case.get('tick_comparison') or {}
                a,b,m=(Decimal(str(check.get(k))) for k in ('query_relative','case_relative','multiplier'))
                if (tick.get('query_status')!='AVAILABLE' or Decimal(str(tick.get('limit')))!=TICK_LIMIT or
                    not all(v.is_finite() and v>0 for v in (a,b,m)) or check.get('passed') is not True or
                    a!=Decimal(str(tick.get('query_relative'))) or not 1<=m<=TICK_LIMIT or m!=max(a/b,b/a)):return False
        return True
    except (KeyError,TypeError,ValueError,ArithmeticError):return False


def build_case_context(retrieval,query=None,*,snapshot_id=None):
    comparison=retrieval.get('comparison') or {};method=comparison.get('method')
    status=retrieval.get('rule_status')
    if method!=METHOD or status not in STATES:status='INSUFFICIENT_DATA'
    if status=='PASSED' and not valid_pass(retrieval,comparison):status='INSUFFICIENT_DATA'
    label,reason=STATES[status];query=query or {}
    result=dict(status=status,label=label,reason=reason,method=method,side=retrieval.get('query_side',query.get('side','未指定')),
        snapshot_id=snapshot_id,query_as_of_utc=retrieval.get('query_as_of_utc',query.get('as_of')),
        query_state=dict(event=comparison.get('query_event_label','未知'),tail_direction=comparison.get('query_tail_direction','未知')),
        counts=dict(eligible=count(comparison.get('eligible_rows')),passed=count(retrieval.get('total')) if status=='PASSED' else None if status=='INSUFFICIENT_DATA' else 0,displayed=0),
        cases=[],rejections=[],facts=[],distribution=distribution(retrieval,status))
    tick=comparison.get('tick_volume') or {'enabled':False}
    result['tick_volume']={k:tick[k] for k in ('enabled','skipped','limit','query_status','query_reason','query_relative','ruleset') if k in tick}
    def fact(ident,text,values):result['facts'].append(dict(id=ident,text=text,values=values))
    performance=retrieval.get('original_performance')
    if status=='PASSED' and isinstance(performance,dict) and performance.get('total')==result['counts']['passed']:
        from .case_statistics import aggregate_fact
        result['performance']=performance
        result['facts'].append(aggregate_fact(performance))
    fact('history.status','歷史案例判定：{{history_status_state}}。{{history_reason_state}}；操作方向{{history_side_state}}，通過{{history_count}}群。',
        dict(history_status_state=label,history_reason_state=reason,history_side_state={'BUY':'做多','SELL':'做空'}.get(result['side'],'未指定'),history_count=str(result['counts']['passed']) if result['counts']['passed'] is not None else '資料不足'))
    thresholds=comparison.get('thresholds') or {}
    if tick.get('skipped'):
        fact('history.tick_volume_skipped','LIVE盤面本次未比對tick報價活躍度：歷史案例的tick參考來自另一個報價源，不能直接比較；其餘情境條件照常檢查。',{})
    if tick.get('enabled'):
        fact('history.tick_volume','已納入tick報價活躍度條件：目前量比{{tick_query_ratio}}，差距最多{{tick_limit}}倍。{{tick_basis_state}}',
            dict(tick_query_ratio=number(tick.get('query_relative'),4) or '無法比較',tick_limit=str(TICK_LIMIT),
                tick_basis_state='量比是末根已收五分鐘tick數除以前20根均量；非成交量。歷史tick量是同來源的獨立原生參考，不是舊參考K線的成交量；缺量或缺棒不補零'))
    if status=='PASSED':
        for n,case in enumerate((retrieval.get('cases') or [])[:5],1):
            ref='案例'+'甲乙丙丁戊'[n-1];metrics=[];values={};pieces=[];differences=[]
            for key,field,axis,unit in AXES:
                actual,tolerance=number(case.get(field)),number(thresholds.get(key))
                passed=None if actual is None or tolerance is None else Decimal(str(case[field]))<=Decimal(str(thresholds[key]))
                metrics.append(dict(key=key,label=axis,actual=actual,tolerance=tolerance,unit=unit,passed=passed))
                values[f'hist{n}_{key}']=actual if actual is not None else '資料不足'
                values[f'hist{n}_{key}_limit']=tolerance if tolerance is not None else '資料不足'
                pieces.append(axis+'差距{{hist'+str(n)+'_'+key+'}}'+unit+'，試驗容忍{{hist'+str(n)+'_'+key+'_limit}}'+unit+'。')
                differences.append(f'{axis}：{actual}{unit}／容忍{tolerance}{unit}' if actual is not None and tolerance is not None else axis+'資料不足')
            activity=None
            if tick.get('enabled'):
                check=case['tick_comparison'];actual=number(check['multiplier']);tolerance=number(TICK_LIMIT)
                activity={k:check[k] for k in ('query_relative','case_relative','multiplier','limit')}
                metrics.append(dict(key='tick_ratio',label='tick報價活躍度倍率',actual=actual,tolerance=tolerance,unit='倍',passed=True))
                values.update({f'hist{n}_tick_ratio':actual,f'hist{n}_tick_ratio_limit':tolerance})
                pieces.append('tick報價活躍度差距{{hist'+str(n)+'_tick_ratio}}倍，容忍{{hist'+str(n)+'_tick_ratio_limit}}倍。')
            event=case.get('event_label') if case.get('event_label') in EVENT_LABELS.values() else '未知'
            tail=case.get('tail_direction') if case.get('tail_direction') in TAIL_LABELS.values() else '未知'
            qevent=result['query_state']['event'];qtail=result['query_state']['tail_direction']
            similarities=['買賣方向相同','案例與查詢事件階段相同' if event==qevent and event!='未知' else '事件資料需核對',
                '最近半小時方向不相反；不要求完全相同']
            if activity:similarities.append('tick報價活躍度差距不超過2倍，非成交量')
            result['cases'].append(dict(ref=ref,case_id=case.get('id'),metrics=metrics,event=event,tail_direction=tail,
                similarities=similarities,differences=differences,tick_activity=activity,representative=representative(case)))
            if n<=2:
                comparable = [m for m in metrics if m['actual'] is not None and m['tolerance'] is not None
                              and Decimal(str(m['tolerance'])) > 0]
                if comparable:
                    furthest = max(comparable, key=lambda m: Decimal(str(m['actual'])) / Decimal(str(m['tolerance'])))
                    key = f'hist{n}_difference_state'
                    values[key] = furthest['label']+'最接近該項容忍上限'
                    pieces.insert(0, '{{'+key+'}}。')
                values.update({f'hist{n}_event_state':event,f'hist{n}_tail_state':tail,f'hist{n}_query_tail_state':qtail})
                fact('history.case'+str(n),ref+'符合目前情境條件，事件為{{hist'+str(n)+'_event_state}}；案例末段{{hist'+str(n)+'_tail_state}}、目前末段{{hist'+str(n)+'_query_tail_state}}。'+''.join(pieces)+'仍有差距，不是完全重疊；容忍尚未人工校準。',values)
        result['counts']['displayed']=len(result['cases'])
    for key,value in sorted((comparison.get('rejections') or {}).items()):
        if key in REJECTION_LABELS and count(value) is not None and value>0:
            result['rejections'].append(dict(key=key,label=REJECTION_LABELS[key],count=value))
    if status=='NO_RULE_MATCH' and result['rejections']:
        values={};parts=[]
        for n,row in enumerate(result['rejections']):
            values['rejected_'+str(n)]=str(row['count'])
            parts.append(row['label']+'：{{rejected_'+str(n)+'}}列')
        fact('history.rejections','未通過原因（同一列可有多個原因，不能直接相加成案例數）：'+'；'.join(parts)+'。',values)
    near_cases(retrieval,status,thresholds,result,fact)
    fact('history.limits','以上僅依進場前已收棒與既定試驗條件比較；不以手數或盈虧排名，不作未來獲利判斷。原始案例時鐘尚未獨立核實。',{})
    return result
