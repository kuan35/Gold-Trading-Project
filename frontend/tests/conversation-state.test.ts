import {test} from 'node:test';
import assert from 'node:assert/strict';
import {emptyInput,patchInput,missingInput,acceptRevision,submissionLocked,discussionSide} from '../src/conversationState';
test('no implicit direction, type or lot; optional protection remains blank',()=>{
 assert.deepEqual(missingInput(emptyInput()),['方向','單型','手數']);
 const s=patchInput(emptyInput(),{side:'SELL',order_type:'LIMIT',lot:'.20',limit_price:'4200'});
 assert.deepEqual(missingInput(s),[]);assert.equal(s.sl,'');assert.equal(s.side,'SELL');
 assert.deepEqual(missingInput({...s,limit_price:''}),['限價']);
});
test('explicit clearing only touches supplied fields and stale requests cannot apply',()=>{
 const s=patchInput({...emptyInput(),side:'BUY',sl:'4000',tp:'4300'},{sl:null});
 assert.equal(s.sl,'');assert.equal(s.tp,'4300');assert.equal(s.side,'BUY');
 assert.equal(acceptRevision(4,5),false);assert.equal(acceptRevision(5,5),true);
});
test('unresolved submissions remain locked including unknown status and filled before account refresh',()=>{
 for(const status of ['UNKNOWN','ACCEPTED','PARTIALLY_FILLED','UNRECOGNIZED'])assert.equal(submissionLocked(status),true);
 assert.equal(submissionLocked('FILLED'),true);assert.equal(submissionLocked('FILLED','2026-10-22T01:00:00Z','2026-10-22T01:00:01Z'),false);
 assert.equal(submissionLocked('REJECTED'),false);
});
test('side-less stop edit preserves known analysis direction without adding an order side',()=>{
 assert.equal(discussionSide(null,'BUY','SELL'),'BUY');assert.equal(discussionSide('SELL','BUY','BUY'),'SELL');assert.equal(discussionSide(null,null,'SELL'),'SELL');assert.equal(discussionSide(null,null,null),null);
});

test('known submitted orders release the next draft only after a newer account snapshot',()=>{
 const at='2026-11-09T01:00:00Z',fresh='2026-11-09T01:00:02Z';
 for(const status of ['ACCEPTED','PARTIALLY_FILLED','FILLED']){
  assert.equal(submissionLocked(status,at,fresh),false);
  assert.equal(submissionLocked(status,at,at),true);
  assert.equal(submissionLocked(status,at,undefined),true);
 }
 for(const status of ['UNKNOWN','UNRECOGNIZED'])assert.equal(submissionLocked(status,at,fresh),true);
});

test('DEMO/LIVE switching waits only for work in flight or an unknown receipt',async()=>{
 const {environmentSwitchLocked}=await import('../src/conversationState');
 assert.equal(environmentSwitchLocked(true,null),true);
 assert.equal(environmentSwitchLocked(false,'UNKNOWN'),true);
 for(const status of ['ACCEPTED','FILLED','PARTIALLY_FILLED','REJECTED','CANCELLED',undefined,null])
  assert.equal(environmentSwitchLocked(false,status),false,String(status));
});

test('the RQ3 prior view is only sent once written, with the time it was written',async()=>{
 const {priorFields,emptyPrior}=await import('../src/Rq3Prior');
 assert.deepEqual(priorFields(emptyPrior()),{});
 assert.deepEqual(priorFields({side:'SELL',note:'  3893 壓力 ',set_at_utc:'2026-11-16T01:00:00.000Z'}),
  {prior_side:'SELL',prior_note:'3893 壓力',prior_set_at_utc:'2026-11-16T01:00:00.000Z'});
 assert.deepEqual(priorFields({side:'WAIT',note:'',set_at_utc:null}),{prior_side:'WAIT'});
});

test('the LIVE review offers mirroring to DEMO and sends the prior view with the confirmation',async()=>{
 const {createElement}=await import('react');const {renderToStaticMarkup}=await import('react-dom/server');
 const {default:Review}=await import('../src/ConversationOrderReview');
 const draft={id:'d',revision:1,side:'SELL',lot:'0.01',order_type:'LIMIT',price:'3893',sl:'3898',tp:'3886',expires_at_utc:'2999-01-01T00:00:00Z',
  risk:{before_lot:'0',after_lot:'0.01',stop_loss_usd:'5.00',scenarios:[],warnings:[],account_zero:null}} as never;
 const html=renderToStaticMarkup(createElement(Review,{draft,checkedRevision:1,currentRevision:1,environment:'live',accountLast4:'1234',accountCurrency:'USD',onClear:()=>{},onLock:()=>{},onHistory:()=>{}}));
 assert.match(html,/同步下到 DEMO/);
 const demo=renderToStaticMarkup(createElement(Review,{draft,checkedRevision:1,currentRevision:1,environment:'demo',onClear:()=>{},onLock:()=>{},onHistory:()=>{}}));
 assert.doesNotMatch(demo,/同步下到 DEMO/);
});
