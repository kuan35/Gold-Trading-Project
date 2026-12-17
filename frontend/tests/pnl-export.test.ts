import test from 'node:test';import assert from 'node:assert/strict';
import {createElement} from 'react';import {renderToStaticMarkup} from 'react-dom/server';
import {presetRange,pnlExportUrl,summaryText,taipeiDate} from '../src/pnlExport';
import PnlExportPanel from '../src/PnlExportPanel';

// 2026-11-25 is a Wednesday; 16:30 UTC on the 24th is already 00:30 on the 25th in Taipei.
const now=new Date('2026-11-24T16:30:00Z');

test('date presets are Taipei calendar days',()=>{
 assert.equal(taipeiDate(now),'2026-11-25');
 assert.deepEqual(presetRange({preset:'today'},now),{from:'2026-11-25',to:'2026-11-25'});
 assert.deepEqual(presetRange({preset:'week'},now),{from:'2026-11-23',to:'2026-11-25'});
 assert.deepEqual(presetRange({preset:'month'},now),{from:'2026-11-01',to:'2026-11-25'});
 assert.deepEqual(presetRange({preset:'custom',from:'2026-11-20',to:''},now),{from:'2026-11-20',to:undefined});
});

test('the export URL carries every filter for the panel environment and format',()=>{
 assert.equal(pnlExportUrl('live',{preset:'today',side:'SELL',result:'WIN'},'xlsx',now),
  '/api/live/pnl-export?format=xlsx&date_from=2026-11-25&date_to=2026-11-25&side=SELL&result=WIN');
 assert.equal(pnlExportUrl('demo',{preset:'custom'},'csv',now),'/api/broker/pnl-export?format=csv');
});

test('the preview sentence states counts, signed net, total return and balances',()=>{
 assert.equal(summaryText({trades:6,counted:6,wins:3,losses:3,net_total:'23.76',start_balance:'100.00',end_balance:'123.76',total_return_pct:'23.76'}),
  '6 筆（3 勝 3 敗），淨損益 +23.76 USD，總報酬 +23.76%，餘額 100.00 → 123.76');
 assert.match(summaryText({trades:2,counted:2,wins:1,losses:1,net_total:'15.12',start_balance:'100.00',end_balance:'115.12',total_return_pct:'15.12',
  stats:{win_rate_pct:'50.00',win_rate_text:'2 筆中 1 筆獲利（樣本少於 10 筆，僅供參考）',payoff_ratio:'8.49',profit_factor:'8.49',max_drawdown_pct:'2.02',sharpe_per_trade:'0.56'}}),
  /勝率 50\.00%（2 筆中 1 筆獲利（樣本少於 10 筆，僅供參考））.*賺賠比 8\.49.*最大回撤 2\.02%.*夏普 0\.56（每筆）/);
 assert.equal(summaryText({trades:0,counted:0,wins:0,losses:0,net_total:'0',start_balance:null,end_balance:null,total_return_pct:null}),'這個範圍沒有已平倉交易。');
});

test('the panel offers the coloured Excel and the CSV with the same filters',()=>{
 const html=renderToStaticMarkup(createElement(PnlExportPanel,{environment:'live'}));
 assert.match(html,/href="\/api\/live\/pnl-export\?format=xlsx&amp;date_from=\d{4}-\d{2}-\d{2}&amp;date_to=/);assert.match(html,/綠賺紅賠/);
 assert.match(html,/href="\/api\/live\/pnl-export\?format=csv&amp;date_from=/);
 assert.match(html,/今天/);assert.match(html,/本週/);assert.match(html,/本月/);assert.match(html,/自訂/);assert.match(html,/做空/);assert.match(html,/虧損/);
 assert.doesNotMatch(html,/重新開始後|昨天|近 7 天|包含重新開始前/);
});
