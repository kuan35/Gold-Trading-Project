import test from 'node:test';import assert from 'node:assert/strict';
import {createElement} from 'react';import {renderToStaticMarkup} from 'react-dom/server';
import {pinExecutionMarkers,OUTCOME_COLORS,type PriceResult} from '../src/TradeResult';
import {displayMarker} from '../src/chartMarkers';
import ConversationReply,{compactReplySections,chartRefText} from '../src/ConversationReply';
import type {MarketReply} from '../src/LiveAssistant';
import type {Marker} from '../src/types';

const raw:Marker[]=[
 {time:600,position:'belowBar',color:'green',shape:'arrowUp',text:'進場參考',action:'ENTRY',id:'reference-entry'},
 {time:1200,position:'aboveBar',color:'red',shape:'arrowDown',text:'平倉參考',action:'CLOSE',id:'reference-close'},
];
const result=(entry:string,exit:string,move:string,pct:string):PriceResult=>({status:'AVAILABLE',entry_price:entry,exit_price:exit,move_per_oz:move,price_return_pct:pct,margin_roi_pct:null,reason:'fixture'});

test('a profitable long is pinned to its fill prices with a green entry-to-exit link',()=>{
 const {markers,link}=pinExecutionMarkers(raw,result('2520.10','2521.30','1.20','0.0476'));
 assert.deepEqual(markers.map(m=>[m.shape,m.position,m.price]),[['arrowUp','atPriceBottom','2520.10'],['arrowDown','atPriceTop','2521.30']]);
 assert.equal(markers[0].text,'做多進場 2520.10');assert.match(markers[1].text,/^出場 2521.30（\+0\.0476%）$/);
 assert.deepEqual(link,{from:{time:600,price:2520.1},to:{time:1200,price:2521.3},color:OUTCOME_COLORS.positive});
 const shown=displayMarker(markers[1],[]);
 assert.equal(shown.position,'atPriceTop');assert.equal((shown as {price:number}).price,2521.3);
});

test('a short is read from the ledger result even when cached markers have no side or price',()=>{
 const {markers,link}=pinExecutionMarkers(raw,result('2520.00','2515.00','5.00','0.1984'));
 assert.deepEqual(markers.map(m=>[m.side,m.shape,m.position]),[['SELL','arrowDown','atPriceTop'],['SELL','arrowUp','atPriceBottom']]);
 assert.equal(link?.color,OUTCOME_COLORS.positive);
 const loss=pinExecutionMarkers(raw,result('2520.00','2521.00','-1.00','-0.0397'));
 assert.equal(loss.markers[0].side,'SELL');assert.equal(loss.link?.color,OUTCOME_COLORS.negative);
});

test('a price outside its reference bar is said plainly; missing results keep bar arrows',()=>{
 const off=pinExecutionMarkers([{...raw[0],side:'BUY',price_inside_bar:false},raw[1]],result('2520.10','2521.30','1.20','0.0476'));
 assert.match(off.markers[0].text,/價格不在此參考棒內/);
 const missing=pinExecutionMarkers(raw,{status:'UNAVAILABLE',move_per_oz:null,price_return_pct:null,margin_roi_pct:null,reason:'none'});
 assert.equal(missing.markers[0].position,'belowBar');assert.equal(missing.link,null);
});

const reply=(sections:MarketReply['sections']):MarketReply=>({message:'',provider:'codex_market_analysis',llm_status:'ok',model:'m',source:'s',market_status:'CURRENT',as_of_utc:'2026-11-17T09:00:00Z',quote_time_utc:null,snapshot_id:'a'.repeat(64),
 chart_reading:{status:'IMAGE_AND_BARS',intervals:['5m','1h'],image:true},sections,followups:[],evidence:[],draft:null});

test('the model chart reading stays visible with its bar references and image link',()=>{
 const reading={title:'看圖',text:'5分K UTC 08:55那根最高4121.00，高點墊高。',fact_ids:['chart'],source:'model' as const,chart_reading:true,
  chart_refs:[{price:'4121.00',bars:[{interval:'5m',time_utc:'08:55',field:'最高'}]}]};
 const r=reply([{title:'結論',text:'偏多',fact_ids:['f5.trend'],source:'model'},{title:'背景',text:'一小時偏多',fact_ids:['f15.trend'],source:'model'},reading]);
 assert.ok(compactReplySections(r).includes(reading));
 assert.equal(chartRefText(reading.chart_refs[0]),'4121.00＝5分K UTC 08:55 最高');
 const html=renderToStaticMarkup(createElement(ConversationReply,{reply:r,onChart:()=>{}}));
 assert.match(html,/AI 看圖判讀/);assert.match(html,/對照K棒：4121.00＝5分K UTC 08:55 最高/);
 assert.match(html,new RegExp(`/api/assistant/snapshots/${'a'.repeat(64)}/chart.png`));
});

test('a trade summary that did not use the chart says so plainly',()=>{
 const base=reply([{title:'綜合建議',text:'偏多',fact_ids:['f5.trend'],source:'model'}]);
 const advice={action:'WAIT',headline:'建議先等待'} as unknown as MarketReply['trade_advice'];
 const without=renderToStaticMarkup(createElement(ConversationReply,{reply:{...base,trade_advice:advice,chart_reading:{status:'IMAGE_AND_BARS',intervals:['5m'],image:true,summary_uses_chart:false}},onChart:()=>{},showTradeAdvice:false}));
 assert.match(without,/綜合建議未使用讀圖/);
 const used=renderToStaticMarkup(createElement(ConversationReply,{reply:{...base,trade_advice:advice,chart_reading:{status:'IMAGE_AND_BARS',intervals:['5m'],image:true,summary_uses_chart:true}},onChart:()=>{},showTradeAdvice:false}));
 assert.doesNotMatch(used,/綜合建議未使用讀圖/);
});
