'use strict';

const ONCE_TEXT = '仅请求一次，不自动修复';
const isPlainObject = value => !!value && typeof value === 'object' && !Array.isArray(value);

async function clickOnce(page) {
  if (!page || typeof page.getByRole !== 'function') throw Error('缺少可用的页面对象，未点击。');
  const buttons = page.getByRole('button', { name: ONCE_TEXT, exact: true });
  const count = await buttons.count();
  if (count !== 1) throw Error(`“${ONCE_TEXT}”按钮不唯一（匹配 ${count} 个），未点击。`);
  const usable = await buttons.evaluate(el => {
    if (!el || el.tagName !== 'BUTTON') return false;
    if (el.disabled === true) return false;
    if (typeof el.getAttribute === 'function' && el.getAttribute('aria-disabled') === 'true') return false;
    return true;
  });
  if (usable !== true) throw Error(`“${ONCE_TEXT}”不是唯一可用的普通按钮，未点击。`);
  if (await buttons.isEnabled() !== true) throw Error(`“${ONCE_TEXT}”当前不可用，未点击。`);
  if (await buttons.isVisible() !== true) throw Error(`“${ONCE_TEXT}”当前不可见，未点击。`);
  return buttons.click();
}

function exactRequest(method, path, json, id, revision) {
  try {
    if (typeof method !== 'string' || method !== 'POST') return false;
    if (typeof id !== 'string' || id === '' || /[/?#]/.test(id)) return false;
    if (typeof path !== 'string' || path !== `/api/tasks/${id}/plan/generate-once`) return false;
    if (typeof revision !== 'number' || !Number.isInteger(revision) || revision < 1) return false;
    if (!json || typeof json !== 'object' || Array.isArray(json)) return false;
    const keys = Object.keys(json);
    if (keys.length !== 1 || keys[0] !== 'revision') return false;
    return json.revision === revision;
  } catch {
    return false;
  }
}

function knownUsage(usage) {
  if (!usage || typeof usage !== 'object' || Array.isArray(usage)) return false;
  if (!Object.keys(usage).length) return false;
  const input = Object.prototype.hasOwnProperty.call(usage, 'prompt_tokens') ? usage.prompt_tokens : usage.input_tokens;
  const output = Object.prototype.hasOwnProperty.call(usage, 'completion_tokens') ? usage.completion_tokens : usage.output_tokens;
  if (!Number.isInteger(input) || input < 0 || !Number.isInteger(output) || output < 0) return false;
  if (Object.prototype.hasOwnProperty.call(usage, 'cache_read_input_tokens')) {
    const read = usage.cache_read_input_tokens;
    if (!Number.isInteger(read) || read < 0) return false;
  }
  if (usage.cache_creation_input_tokens) return false;
  return true;
}

function verifyAttempt(run) {
  try {
    if (!run || typeof run !== 'object' || Array.isArray(run)) return false;
    if (run.single_attempt !== true) return false;
    if (!run.settings || typeof run.settings !== 'object' || Array.isArray(run.settings)) return false;
    if (run.settings.max_retries !== 0) return false;
    if (run.planning_tools != null) return false;
    if (run.tool_receipts != null && (!Array.isArray(run.tool_receipts) || run.tool_receipts.length > 0)) return false;
    if (!Array.isArray(run.attempts) || run.attempts.length !== 1) return false;
    const attempt = run.attempts[0];
    if (!attempt || typeof attempt !== 'object' || Array.isArray(attempt)) return false;
    if (attempt.number !== 1) return false;
    if (run.response_truncated !== false || attempt.response_truncated !== false) return false;
    if (attempt.cost_basis !== 'reported_usage') return false;
    if (!knownUsage(attempt.usage)) return false;
    const candidate = run.last_candidate;
    if (run.status === 'succeeded') {
      return run.stop_reason == null && attempt.status === 'valid';
    }
    if (run.status === 'paused' && run.stop_reason === 'needs_decision') {
      return attempt.status === 'invalid' && isPlainObject(candidate) && Object.keys(candidate).length > 0;
    }
    if (run.status === 'paused' && run.stop_reason === 'replanning_review') {
      return attempt.status === 'valid' && isPlainObject(candidate) && Object.keys(candidate).length > 0;
    }
    return false;
  } catch {
    return false;
  }
}

module.exports = { clickOnce, exactRequest, verifyAttempt };

if (require.main === module) {
  const assert = require('node:assert/strict');
  let passed = 0;
  const check = async fn => { await fn(); passed++; };

  const makePage = (options = {}) => {
    const state = {
      count: options.count ?? 1,
      tag: options.tag || 'BUTTON',
      disabled: options.disabled === true,
      ariaDisabled: options.ariaDisabled === true,
      enabled: options.enabled !== false,
      visible: options.visible !== false,
    };
    let clicks = 0;
    let clickArgs = null;
    const locator = {
      async count() { return state.count; },
      async evaluate(fn) {
        return fn({
          tagName: state.tag,
          disabled: state.disabled,
          getAttribute: name => (name === 'aria-disabled' && state.ariaDisabled ? 'true' : null),
        });
      },
      async isEnabled() { return state.enabled; },
      async isVisible() { return state.visible; },
      async click(...args) { clicks += 1; clickArgs = args; },
    };
    return {
      page: { getByRole: (role, query) => { state.role = role; state.query = query; return locator; } },
      stats: () => ({ clicks, clickArgs, state }),
    };
  };

  const okRun = (patch = {}) => ({
    single_attempt: true,
    global_max_retries: 3,
    status: 'succeeded',
    settings: { max_retries: 0, max_minutes: 10, max_cost_usd: 1 },
    response_truncated: false,
    attempts: [{
      number: 1, status: 'valid', usage: { prompt_tokens: 10, completion_tokens: 5 },
      cost_basis: 'reported_usage', response_truncated: false,
    }],
    ...patch,
  });
  const okCandidate = { schema_version: '1', nodes: [], edges: [] };
  const okNeedsDecision = (patch = {}) => ({
    single_attempt: true,
    global_max_retries: 3,
    status: 'paused',
    stop_reason: 'needs_decision',
    last_candidate: okCandidate,
    settings: { max_retries: 0, max_minutes: 10, max_cost_usd: 1 },
    response_truncated: false,
    attempts: [{
      number: 1, status: 'invalid', usage: { prompt_tokens: 10, completion_tokens: 5 },
      cost_basis: 'reported_usage', response_truncated: false,
    }],
    ...patch,
  });
  const okReplan = (patch = {}) => okNeedsDecision({
    stop_reason: 'replanning_review',
    attempts: [{ ...okNeedsDecision().attempts[0], status: 'valid' }],
    ...patch,
  });

  (async () => {
    await check(async () => {
      const { page, stats } = makePage();
      await clickOnce(page);
      assert.equal(stats().clicks, 1);
      assert.equal(stats().clickArgs.length, 0);
      assert.equal(stats().state.role, 'button');
      assert.deepEqual(stats().state.query, { name: ONCE_TEXT, exact: true });
    });
    for (const bad of [
      { count: 0 }, { count: 2 }, { disabled: true }, { ariaDisabled: true }, { tag: 'DIV' },
      { enabled: false }, { visible: false }, { tag: 'INPUT', ariaDisabled: true },
    ]) {
      await check(async () => {
        const { page, stats } = makePage(bad);
        await assert.rejects(() => clickOnce(page));
        assert.equal(stats().clicks, 0);
      });
    }
    await check(() => { assert.equal(exactRequest('POST', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 't1', 3), true); });
    for (const bad of [
      ['GET', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 't1', 3],
      ['post', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate', { revision: 3 }, 't1', 3],
      ['POST', '/api/tasks/t2/plan/generate-once', { revision: 3 }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once?retry=1', { revision: 3 }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: 3, force: true }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: 4 }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: '3' }, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', {}, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', null, 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', [], 't1', 3],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 1, 3],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 't1', 0],
      ['POST', '/api/tasks/t1/plan/generate-once', { revision: 3 }, 't1', 3.5],
      [null, null, null, null, null],
    ]) assert.equal(exactRequest(...bad), false);
    await check(() => {
      const hostile = {};
      Object.defineProperty(hostile, 'revision', { enumerable: true, get() { throw Error('boom'); } });
      assert.equal(exactRequest('POST', '/api/tasks/t1/plan/generate-once', hostile, 't1', 3), false);
    });
    await check(() => { assert.equal(verifyAttempt(okRun()), true); });
    await check(() => { assert.equal(verifyAttempt(okNeedsDecision()), true); });
    await check(() => { assert.equal(verifyAttempt(okReplan()), true); });
    for (const bad of [
      null, [], 'run', {},
      okRun({ single_attempt: false }), okRun({ single_attempt: 'true' }),
      okRun({ settings: { max_retries: 1, max_minutes: 10, max_cost_usd: 1 } }),
      okRun({ settings: { max_retries: '0', max_minutes: 10, max_cost_usd: 1 } }),
      okRun({ settings: null }),
      okRun({ planning_tools: { tool_name: 'x' } }),
      okRun({ tool_receipts: [{ name: 'x' }] }),
      okRun({ attempts: [] }),
      okRun({ attempts: [okRun().attempts[0], okRun().attempts[0]] }),
      okRun({ attempts: [{ ...okRun().attempts[0], number: 2 }] }),
      okRun({ status: 'running' }), okRun({ status: 'ready_to_confirm' }),
      okRun({ stop_reason: 'needs_decision' }),
      okRun({ stop_reason: 'replanning_review' }),
      okRun({ status: 'interrupted', stop_reason: 'operation_error' }),
      okRun({ attempts: [{ ...okRun().attempts[0], status: 'invalid' }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], status: 'provider_failed' }] }),
      okRun({ response_truncated: true }), okRun({ response_truncated: undefined }),
      okRun({ attempts: [{ ...okRun().attempts[0], response_truncated: true }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], status: 'returned' }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], cost_basis: 'reserved_unknown_usage' }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], usage: null }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], usage: {} }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], usage: { prompt_tokens: '10', completion_tokens: 5 } }] }),
      okRun({ attempts: [{ ...okRun().attempts[0], usage: { prompt_tokens: 10 } }] }),
      okNeedsDecision({ attempts: [{ ...okNeedsDecision().attempts[0], status: 'valid' }] }),
      okNeedsDecision({ attempts: [{ ...okNeedsDecision().attempts[0], status: 'needs_decision' }] }),
      okNeedsDecision({ attempts: [{ ...okNeedsDecision().attempts[0], status: 'provider_failed' }] }),
      okNeedsDecision({ attempts: [{ ...okNeedsDecision().attempts[0], status: 'pending' }] }),
      okNeedsDecision({ attempts: [{ ...okNeedsDecision().attempts[0], status: 'unknown_usage' }] }),
      okNeedsDecision({ last_candidate: undefined }),
      okNeedsDecision({ last_candidate: null }),
      okNeedsDecision({ last_candidate: [] }),
      okNeedsDecision({ last_candidate: '{}' }),
      okNeedsDecision({ last_candidate: {} }),
      okNeedsDecision({ stop_reason: undefined }),
      okReplan({ attempts: [{ ...okReplan().attempts[0], status: 'invalid' }] }),
      okReplan({ attempts: [{ ...okReplan().attempts[0], status: 'needs_decision' }] }),
      okReplan({ attempts: [{ ...okReplan().attempts[0], status: 'provider_failed' }] }),
      okReplan({ last_candidate: undefined }),
      okReplan({ last_candidate: null }),
      okReplan({ last_candidate: [] }),
      okReplan({ last_candidate: {} }),
      okNeedsDecision({ stop_reason: 'provider_error' }),
      okNeedsDecision({ stop_reason: 'time_limit' }),
      okNeedsDecision({ stop_reason: 'retry_limit' }),
      okNeedsDecision({ stop_reason: 'scope_change' }),
      okReplan({ stop_reason: 'provider_error' }),
      okReplan({ stop_reason: 'time_limit' }),
      okReplan({ stop_reason: 'retry_limit' }),
      okRun({ attempts: [{ ...okRun().attempts[0], status: 'provider_failed' }] }),
      okRun({ planning_tools: {} }),
    ]) assert.equal(verifyAttempt(bad), false);
    console.log(passed);
  })().catch(error => { process.exitCode = 1; throw error; });
}
