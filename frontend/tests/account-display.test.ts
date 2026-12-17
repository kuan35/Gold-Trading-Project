import test from 'node:test';import assert from 'node:assert/strict';
import {ACCOUNT_GRACE_MS,steadyAccount} from '../src/accountDisplay';

const current={status:'CURRENT',pnl_status:'CURRENT',equity:'84.10',xau_net_unrealized_pnl:'-10.16',positions:[{}]};

test('a brief PnL refresh after an order keeps the last confirmed figures, marked updating', () => {
  const first=steadyAccount(current,null,1000);
  assert.deepEqual(first.figures,{equity:'84.10',pnl:'-10.16',positions:1,updating:false});
  const loading=steadyAccount({...current,pnl_status:'LOADING',equity:null},first.last,6000);
  assert.deepEqual(loading.figures,{equity:'84.10',pnl:'-10.16',positions:1,updating:true});
});

test('after the grace period the header shows missing data instead of old numbers', () => {
  const first=steadyAccount(current,null,1000);
  const late=steadyAccount({...current,pnl_status:'STALE'},first.last,1000+ACCOUNT_GRACE_MS+1);
  assert.deepEqual(late.figures,{equity:null,pnl:null,positions:null,updating:false});
  assert.equal(steadyAccount(null,null,5).figures.equity,null);
});
