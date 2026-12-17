import test from 'node:test';import assert from 'node:assert/strict';
import {createElement} from 'react';import {renderToStaticMarkup} from 'react-dom/server';
import {HiddenNotice} from '../src/BrokerAccountPanel';

test('broker rows hidden by the owner reset point are said plainly, and nothing is said otherwise',()=>{
 const hidden=renderToStaticMarkup(createElement(HiddenNotice,{history:{status:'CURRENT',items:[],has_more:false,hidden_before_utc:'2026-11-23T03:30:00+00:00',hidden_count:8}}));
 assert.match(hidden,/重新開始前的 8 筆已移到本機封存檔/);assert.match(hidden,/券商端仍保留完整歷史/);
 assert.equal(renderToStaticMarkup(createElement(HiddenNotice,{history:{status:'CURRENT',items:[],has_more:false}})),'');
 assert.equal(renderToStaticMarkup(createElement(HiddenNotice,{history:{status:'CURRENT',items:[],has_more:false,hidden_count:0}})),'');
});
