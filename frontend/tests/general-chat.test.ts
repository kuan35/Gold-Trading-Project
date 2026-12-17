import test from 'node:test';import assert from 'node:assert/strict';
import {generalQuestion,curatedGoldKnowledge} from '../src/generalChat';import {adviceMode,adviceSide} from '../src/tradeAdvice';import {goldQuestionKind} from '../src/macroEventModel';
test('general gold questions and off-topic chat go to the general assistant',()=>{
 for(const q of ['你好','你是誰？','黃金ETF和實體黃金差在哪？','交易心態要怎麼調整？','幫我寫一首詩'])assert.equal(generalQuestion(q),true,q);
});
test('anything about the live market, orders, positions or cases stays with market analysis',()=>{
 for(const q of ['現在盤面怎麼看','現在該做多還是做空？','如果做空，有類似案例嗎？','平倉空單','停損移到3650','買進 0.02 手','RSI 怎麼看','我的持倉要不要減碼',''])assert.equal(generalQuestion(q),false,q);
});
test('a greeting is not captured by the market or gold-event routes first',()=>{
 for(const q of ['嗨','你好','hi'])assert.equal(adviceMode(q,adviceSide(q))===undefined&&goldQuestionKind(q)===null&&generalQuestion(q),true,q);
});
test('gold knowledge without curated facts goes to the agent; macro and order basics keep the curated route',()=>{
 const toAgent=(q:string)=>goldQuestionKind(q)==='knowledge'&&!curatedGoldKnowledge(q);
 for(const q of ['黃金 ETF 和實體黃金有什麼差別？','為什麼央行要買黃金？','黃金是什麼？'])assert.equal(toAgent(q),true,q);
 for(const q of ['CPI 是什麼？','升息為什麼影響黃金？','保證金是什麼意思？','限價單和市價單差別？','美元和黃金有什麼關係？'])assert.equal(toAgent(q),false,q);
});
