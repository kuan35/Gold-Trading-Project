import test from 'node:test';import assert from 'node:assert/strict';
import {isModelAnalysis,analysisLabel,setupHint} from '../src/assistantProvider';
import {compactReplySections} from '../src/ConversationReply';
import type {MarketReply} from '../src/LiveAssistant';
test('Claude replies use model sections instead of being mistaken for program fallback',()=>{
 const reply={provider:'claude_market_analysis',sections:[{title:'重點',text:'模型白話解讀',fact_ids:['f5.trend']},{title:'限制',text:'限',fact_ids:['limits']}]} as MarketReply;
 assert.equal(isModelAnalysis(reply.provider),true);assert.equal(analysisLabel(reply.provider),'Claude Code');
 assert.deepEqual(compactReplySections(reply).map(s=>s.text),['模型白話解讀']);
 assert.equal(analysisLabel('groq_market_analysis'),'Groq');assert.equal(analysisLabel('local_market_rules'),'程式解讀');
});
test('missing Claude login explains official login and never asks for tokens',()=>{
 const hint=setupHint({configured:false,enabled:false,provider:'claude_code',provider_label:'Claude Code',reason:'authentication_required',model:'sonnet',supports_vision:false});
 assert.match(hint,/claude auth login/);assert.doesNotMatch(hint,/token|API key/);
});

test('fallback notices say in plain words why a program summary replaced the AI answer',async()=>{
 const {fallbackNotice}=await import('../src/assistantProvider.ts');
 const program=(llm_status:string)=>fallbackNotice({provider:'local_market_rules',llm_status});
 assert.match(program('invalid_response')!,/格式不對/);
 assert.match(program('busy')!,/另一個分析/);
 assert.match(program('invalid_grounding')!,/沒有通過資料核對.*再問一次/);
 const rejected=(grounding_failure_code:string)=>fallbackNotice({provider:'local_market_rules',llm_status:'invalid_grounding',grounding_failure_code})!;
 assert.match(rejected('invented number'),/程式沒有提供的數字/);
 assert.match(rejected('too long'),/太長/);
 assert.match(rejected('invalid model sections'),/段落格式/);
 assert.match(rejected('unverified claim'),/勝率/);
 assert.match(program('timeout')!,/太久沒有回應/);
 assert.match(program('a_new_status')!,/再問一次/);
 for(const status of ['ok','partial_grounding','not_requested','disabled','market_unavailable','read_only'])assert.equal(program(status),null);
 assert.equal(fallbackNotice({provider:'claude_market_analysis',llm_status:'partial_grounding'}),null);
 const {readFileSync}=await import('node:fs');
 assert.match(readFileSync(new URL('../src/experience/AgentAnswer.tsx',import.meta.url),'utf8'),/fallbackNotice\(r\)/);
 assert.match(readFileSync(new URL('../src/ConversationWorkspace.tsx',import.meta.url),'utf8'),/fallbackNotice\(result\.reply\)/);
});

test('every chat question asks for cases and advice; which-side questions compare both sides',async()=>{
 const {readFileSync}=await import('node:fs');
 const source=readFileSync(new URL('../src/ConversationWorkspace.tsx',import.meta.url),'utf8');
 assert.match(source,/include_cases:true/);
 assert.doesNotMatch(source,/include_cases:Boolean\(side\)/);
 assert.match(source,/interpretation\.focus==='COMPARE'\)\{await requestAnalysis\(question,null,'COMPARE'\)/);
});
