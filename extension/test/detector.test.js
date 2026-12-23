'use strict';

const assert = require('node:assert/strict');
const test = require('node:test');
const { detect, RULES, THRESHOLD } = require('../detector.js');

const ids = (title) => detect(title).reasons.map((reason) => reason.split(': ')[1]);

test('flags both examples from issue #42', () => {
  for (const title of [
    'this hotshot _ professor predicts ... (about the market) in 20NN',
    'This hotshot Harvard professor predicts a market crash in 2027',
    "here's why us drivers drive on the right and uk drivers drive on the left",
    'Here\u2019s why US drivers drive on the right and UK drivers drive on the left',
  ]) assert.equal(detect(title).flag, true, title);
});

test('leaves plain news headlines alone', () => {
  for (const title of [
    'Senate passes farm bill in 61-38 vote',
    'Supreme Court agrees to hear tariff case',
    'This week in Congress: spending bill, two nominations',
    'These are the House races on the ballot in November',
    'What the committee published on Tuesday',
    'Trump predicts lower prices in 2027',
    'Inflation rose to 3.7 percent in September: BLS',
    'Far left wins Berlin state election, far-right AfD in Germany\u2019s northeast',
    'Meet the candidates for state Senate, sheriff',
  ]) assert.deepEqual([title, detect(title).flag], [title, false]);
});

test('separates clickbait from opinion in the reasons', () => {
  assert.deepEqual(detect('5 takeaways from the Senate debate').reasons, ['clickbait: numbered-list']);
  assert.deepEqual(detect('Opinion | The Senate at work').reasons, ['subjective: opinion-label']);
  assert.deepEqual(ids('Congress must protect the research behind cures'), ['prescription']);
  assert.deepEqual(ids('Trump\u2019s UN speech in review | Kenneth Roth'), ['columnist-byline']);
  assert.deepEqual(ids('Voters head to the polls | World News'), []);
});

test('does not blame the outlet for the words of the person quoted', () => {
  assert.equal(detect('Senator calls ruling \u2018a brutal, shameful hoax\u2019').flag, false);
  assert.equal(detect('Senator calls ruling "a brutal, shameful hoax"').flag, false);
  assert.equal(detect('A brutal, shameful ruling').flag, true);
  assert.equal(detect("Trump's lawyers' brutal day in court").flag, true, 'apostrophes are not quotation marks');
  assert.equal(detect('Congress must act, governor says').flag, false);
});

test('reads "US" as the country and "us" as the reader', () => {
  assert.deepEqual(ids('US and China resume talks'), []);
  assert.deepEqual(ids('What the talks mean for us'), ['explainer-opening', 'first-person']);
});

test('one weak cue is not enough, two are', () => {
  assert.deepEqual([detect('Will the Senate vote on Friday?').score, detect('Will the Senate vote on Friday?').flag], [1, false]);
  assert.deepEqual([detect('Why did the Senate vote on Friday?').score, detect('Why did the Senate vote on Friday?').flag], [2, true]);
});

test('score is the sum of the weights and decides the flag', () => {
  const weights = Object.fromEntries(RULES.map((rule) => [rule.id, rule.weight]));
  for (const title of ['Why your vote is a joke!', 'Here are 5 things you need to know', 'Vote on Friday']) {
    const { flag, score } = detect(title);
    assert.equal(score, ids(title).reduce((sum, id) => sum + weights[id], 0));
    assert.equal(flag, score >= THRESHOLD);
  }
});

test('ignores invisible characters and accepts any input', () => {
  assert.equal(detect('Con\u00ADgress must act\u200B now').flag, true);
  for (const value of [undefined, null, '', 42, {}]) assert.equal(detect(value).flag, false);
});

test('gives the same answer every time', () => {
  const title = 'Here\u2019s why the Senate melted down';
  assert.deepEqual(detect(title), detect(title));
});

test('stays fast on hostile input', () => {
  const start = performance.now();
  for (const part of ["'", 'the ', '| Aa ', 'hits ', 'here are ', '"']) detect(part.repeat(100000));
  assert.ok(performance.now() - start < 1000);
});
