import test from 'node:test';import assert from 'node:assert/strict';
import {brokerErrorText} from '../src/brokerErrors';

test('margin rejection is explained in plain language and keeps the broker code', () => {
  const text=brokerErrorText('NOT_ENOUGH_MONEY')??'';
  assert.match(text,/可用保證金不足/);
  assert.match(text,/NOT_ENOUGH_MONEY/);
});

test('unknown or missing codes are not hidden or invented', () => {
  assert.equal(brokerErrorText('SOMETHING_NEW'),'券商錯誤碼 SOMETHING_NEW');
  assert.equal(brokerErrorText(null),null);
});
