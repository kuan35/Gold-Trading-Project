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

test('ambiguous or partial requests list every choice and say what cannot be done',()=>{
 const r=resolveAction(act({partial:true}),account);
 assert.equal(r.targets.length,2);
 assert.match(r.note??'',/只能整筆平倉/);assert.match(r.note??'',/逐筆選擇/);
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
