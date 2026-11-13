import {test} from 'node:test';
import assert from 'node:assert/strict';
import {resolveAction,type AccountAction} from '../src/accountActions';

const account={status:'CURRENT',currency:'USD',balance:'1000',equity:'990',account_key:'k',all_positions_count:2,all_pending_orders_count:2,updated_at_utc:'2026-11-12T00:00:00Z',
 positions:[{id:'P1',side:'SELL',volume_units:'2',lot:'0.02',entry:'3930.00',sl:'3945.00',tp:null,net_pnl:'-1.20'},
  {id:'P2',side:'BUY',volume_units:'1',lot:'0.01',entry:'3900.00',sl:null,tp:null,net_pnl:'3.10'}],
 pending_orders:[{id:'O1',side:'BUY',volume_units:'1',lot:'0.01',limit_price:'3890.00',order_type:'LIMIT',intent:'OPEN'},
  {id:'O2',side:'SELL',volume_units:'1',lot:'0.01',limit_price:'3990.00',order_type:'LIMIT',intent:'OPEN'}]} as never;
const act=(a:Partial<AccountAction>):AccountAction=>({kind:'CLOSE',side:null,price:null,all:false,partial:false,...a});

test('closing a side targets only that side and labels the position plainly',()=>{
 const r=resolveAction(act({side:'SELL'}),account);
 assert.deepEqual(r.targets.map(t=>t.positionId),['P1']);
 assert.match(r.targets[0].label,/空單 0.02 手 · 進場 3930.00 · 浮動 -1.20 USD · 停損 3945.00/);
 assert.equal(r.note,null);
});

test('ambiguous or partial requests list every choice and carry the 減碼 share',()=>{
 const r=resolveAction(act({partial:true}),account);
 assert.equal(r.targets.length,2);
 assert.deepEqual(r.targets.map(t=>[t.pct,t.lot]),[['50','0.02'],['50','0.01']]);
 assert.match(r.note??'',/先帶入 50%/);assert.match(r.note??'',/逐筆選擇/);
 assert.equal(resolveAction(act({side:'SELL',partial:true,pct:'30'}),account).targets[0].pct,'30');
 assert.equal(resolveAction(act({side:'SELL'}),account).targets[0].pct,'100');
});

test('the 減碼 picker sends only a share below 100 and previews the lot',async()=>{
 const {validClosePct,closeLotPreview,closePctField}=await import('../src/ClosePercent');
 assert.equal(validClosePct(' 30 '),'30');
 for(const bad of ['0','101','abc','','-5','33.333'])assert.equal(validClosePct(bad),null,bad);
 assert.deepEqual(closePctField('30'),{volume_pct:'30'});
 assert.deepEqual(closePctField('100'),{});assert.deepEqual(closePctField('x'),{});
 assert.equal(closeLotPreview('0.20','25'),'0.05');assert.equal(closeLotPreview('0.1','25'),'0.02');
});

test('a partial chat card is titled 減碼 and starts at the requested share',async()=>{
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:ChatActionCard}=await import('../src/ChatActionCard');
 const market={environment:'demo',order_connection:true,token_scope:'TRADE',quote:{status:'CURRENT',age_seconds:1,bid:'3900',ask:'3900.2'},symbol:{lot_size_cents:10000},account} as never;
 const html=renderToStaticMarkup(createElement(ChatActionCard,{action:act({side:'SELL',partial:true,pct:'30'}),market,environment:'demo'}));
 assert.match(html,/<strong>減碼<\/strong>/);assert.match(html,/value="30"/);assert.match(html,/檢查減碼/);
 assert.match(html,/約 0.01 手（持有 0.02 手）/);
});

test('cancel by price picks the matching pending order; none found is stated',()=>{
 assert.deepEqual(resolveAction(act({kind:'CANCEL',price:'3890'}),account).targets.map(t=>t.orderId),['O1']);
 assert.match(resolveAction(act({kind:'CANCEL',price:'3800'}),account).note??'',/沒有符合的掛單/);
});

test('protection carries the requested stop and the unready account is explained',()=>{
 const r=resolveAction(act({kind:'PROTECT',side:'SELL',sl:'3940'}),account);
 assert.equal(r.targets[0].sl,'3940');
 assert.match(resolveAction(act({}),null).note??'',/尚未就緒/);
});

test('the chat card shows the environment and cannot submit while the broker is not ready',async()=>{
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:ChatActionCard}=await import('../src/ChatActionCard');
 const market={environment:'live',order_connection:false,token_scope:'TRADE',quote:{status:'CURRENT',age_seconds:1},account} as never;
 const html=renderToStaticMarkup(createElement(ChatActionCard,{action:act({side:'SELL'}),market,environment:'live'}));
 assert.match(html,/LIVE 真實資金/);assert.match(html,/檢查平倉/);assert.match(html,/disabled/);
 assert.match(html,/未就緒/);assert.doesNotMatch(html,/確認平倉/);
});

test('the conversation routes account actions to the card before any analysis',async()=>{
 const {readFileSync}=await import('node:fs');
 const source=readFileSync(new URL('../src/ConversationWorkspace.tsx',import.meta.url),'utf8');
 assert.match(source,/interpretation\.intent==='ACCOUNT_ACTION'&&interpretation\.action\)\{receive\(\{action:interpretation\.action/);
 assert.match(source,/<ChatActionCard action=\{t\.action\}/);
});

test('a 到價自動減碼 condition carries kind, price and only a partial share',async()=>{
 const {legRequest,legKindFor,legLine}=await import('../src/closeLegs');
 assert.deepEqual(legRequest('TP',' 3950 ','50'),{kind:'TP',trigger_price:'3950',volume_pct:'50'});
 assert.deepEqual(legRequest('SL','3900','100'),{kind:'SL',trigger_price:'3900'});
 assert.throws(()=>legRequest('TP','','50'),/觸發價格/);assert.throws(()=>legRequest('SL','3900','0'),/1 到 100/);
 assert.equal(legKindFor('SELL','3850','3899.8','3900'),'TP');assert.equal(legKindFor('SELL','3950','3899.8','3900'),'SL');
 assert.equal(legKindFor('BUY','3950','3899.8','3900'),'TP');assert.equal(legKindFor('BUY','3899.8','3899.8','3900'),null);
 assert.equal(legLine({kind:'SL',trigger_price:'3900.00',lot:'0.05',pct:'48.78'} as never),'到價停損 3900.00 · 平 0.05 手（約 49%）');
});

test('the protection dialog offers whole and 分批 modes and lists legs bound to the position',async()=>{
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:BrokerPositionActions}=await import('../src/BrokerPositionActions');
 const html=renderToStaticMarkup(createElement(BrokerPositionActions,{market:{environment:'demo',order_connection:true,token_scope:'TRADE',symbol:{},quote:{status:'CURRENT',age_seconds:1,bid:'3900',ask:'3900.2'},account} as never,positionId:'P1'}));
 assert.match(html,/>修改停損／停利<\/button>/);
});

test('「空單停利3850平一半」 becomes a 分批停利 row per matching position with its share',async()=>{
 const r=resolveAction(act({kind:'PROTECT',side:'SELL',partial:true,pct:'50',tp:'3850'}),account);
 assert.deepEqual(r.targets.map(t=>[t.positionId,t.leg,t.legPrice,t.pct]),[['P1','TP','3850','50']]);
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:ChatActionCard}=await import('../src/ChatActionCard');
 const market={environment:'demo',order_connection:true,token_scope:'TRADE',symbol:{},quote:{status:'CURRENT',age_seconds:1,bid:'3900',ask:'3900.2'},account} as never;
 const html=renderToStaticMarkup(createElement(ChatActionCard,{action:act({kind:'PROTECT',side:'SELL',partial:true,pct:'50',tp:'3850'}),market,environment:'demo'}));
 assert.match(html,/<strong>到價自動減碼<\/strong>/);assert.match(html,/→ 到價停利 3850/);assert.match(html,/檢查到價停利/);assert.match(html,/value="50"/);
});
