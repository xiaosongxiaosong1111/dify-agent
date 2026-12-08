#!/usr/bin/env node
/* 423 isolated real-IntakePanel UI/POST-payload check.
 *
 * Usage:
 *   node tools/check_intake_actor423.cjs <absolute-playwright-module> <new-output-dir-under-work> [absolute-IntakePanel.tsx]
 *
 * The optional component path is for Root's private baseline copy. Baseline is
 * expected to fail because it has no "复核身份" control. This script never reads
 * baseline content, production data, candidates, credentials or work receipts.
 */
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');

const PROJECT = path.resolve(__dirname, '..');
const FRONTEND = path.join(PROJECT, 'frontend');
const WORK = path.join(PROJECT, 'work');
const REAL_COMPONENT = path.join(FRONTEND, 'src', 'IntakePanel.tsx');
const A = 'synthetic-task-423-a';
const B = 'synthetic-task-423-b';
const TOPICS = [
  ['goal', '目标与范围'],
  ['audience', '目标用户'],
  ['input', '输入说明'],
  ['output', '输出说明'],
  ['rules', '业务规则'],
  ['knowledge', '资料与依赖'],
  ['exceptions', '异常处理'],
  ['tests', '验收场景'],
];

function parseArgs() {
  if (process.argv.length < 4) {
    throw new Error('用法: node tools/check_intake_actor423.cjs <playwright绝对路径> <项目work下新输出目录> [被测IntakePanel绝对路径]');
  }
  if (!path.isAbsolute(process.argv[2])) throw new Error('argv2 必须是绝对路径的 Playwright 模块');
  const out = path.resolve(process.argv[3]);
  const rel = path.relative(WORK, out);
  if (!rel || rel.startsWith('..') || path.isAbsolute(rel)) throw new Error('argv3 输出目录必须在项目 work 下');
  const component = process.argv[4] ? path.resolve(process.argv[4]) : REAL_COMPONENT;
  if (!path.isAbsolute(component)) throw new Error('argv4 必须是绝对路径');
  if (component !== REAL_COMPONENT) {
    const componentRel = path.relative(WORK, component);
    if (!componentRel || componentRel.startsWith('..') || path.isAbsolute(componentRel)) {
      throw new Error('显式替身组件只允许项目 work 下的文件');
    }
  }
  if (!fs.existsSync(component)) throw new Error('被测组件不存在');
  return {playwrightPath: process.argv[2], out, component};
}

const {playwrightPath, out, component} = (() => {
  try {
    return parseArgs();
  } catch (error) {
    console.error(error.message);
    process.exit(1);
  }
})();

fs.mkdirSync(path.dirname(out), {recursive: true});
fs.mkdirSync(out, {recursive: false});

const proof = {
  schema_version: 1,
  state: 'failed',
  component,
  output: out,
  scenario: null,
  scenarios: [],
  posts: [],
  gets: [],
  external_blocked: 0,
  blocked_api: 0,
  page_errors: [],
};

const playwright = require(playwrightPath);
let browser;
let server;
let page;

function requirements() {
  return Object.fromEntries(TOPICS.map(([id]) => [id, `公开合成需求-${id}`]));
}

function makeTask(id) {
  return {
    id,
    revision: 1,
    message_count: 1,
    messages: [{role: 'user', content: '公开合成需求'}],
    requirements: requirements(),
    requirements_confirmed: false,
  };
}

const fake = {
  [A]: {id: A, revision: 1, message_count: 1, context_token: `token-${A}-1`, record: null, mode: 'ok'},
  [B]: {id: B, revision: 1, message_count: 1, context_token: `token-${B}-1`, record: null, mode: 'ok'},
};

function stateFor(id) {
  const value = fake[id];
  return {
    revision: value.revision,
    standard: TOPICS.map(([topic, label]) => ({id: topic, label, question: `公开合成问题：${label}`, special: false})),
    state: value.record ? 'ready_for_confirmation' : 'needs_input',
    required: true,
    can_confirm: !!value.record,
    context_token: value.context_token,
    stale: false,
    reviewed: !!value.record,
    record: value.record || undefined,
    gaps: value.record ? [] : [{topic: 'exceptions', detail: '公开合成缺口'}],
    questions: [],
    blockers: value.record ? [] : ['公开合成缺口'],
    note: '公开合成 UI 检查；不读取真实后端。',
  };
}

function manualResult(id, body) {
  const value = fake[id];
  if (value.mode === '422') return {status: 422, json: {detail: '代理复核须说明委托及复核依据，不能当作用户声明。'}};
  if (value.mode === '409') return {status: 409, json: {detail: '对话、资料或需求已变化，请重新读取标准，不应用旧复核。'}};
  if (!body || body.actor === 'agent_delegated' && !String(body.actor_note || '').trim()) {
    return {status: 422, json: {detail: '代理复核须说明委托及复核依据，不能当作用户声明。'}};
  }
  value.record = {
    source: body.actor === 'agent_delegated' ? 'agent_declared' : 'user_declared',
    review_actor: body.actor,
    actor_note: body.actor_note || '',
    answers: body.answers,
  };
  value.revision += 1;
  value.message_count += 1;
  value.context_token = `token-${id}-${value.revision}-${value.message_count}`;
  return {
    status: 200,
    json: {
      id,
      revision: value.revision,
      message_count: value.message_count,
      requirements: requirements(),
      requirements_confirmed: false,
      intake_review: value.record,
    },
  };
}

function fixtureSource() {
  return `import {useCallback, useState} from 'react';
import {createRoot} from 'react-dom/client';
import IntakePanel from '@component';

const TOPICS = ${JSON.stringify(TOPICS)};
const REQ = Object.fromEntries(TOPICS.map(([id]) => [id, '公开合成需求-' + id]));
const makeTask = (id) => ({
  id,
  revision: 1,
  message_count: 1,
  messages: [{role: 'user', content: '公开合成需求'}],
  requirements: REQ,
  requirements_confirmed: false,
});

function App() {
  const [tasks, setTasks] = useState(() => ({['${A}']: makeTask('${A}'), ['${B}']: makeTask('${B}')}));
  const [active, setActive] = useState('${A}');
  const task = tasks[active];
  const noop = useCallback(() => {}, []);
  const update = useCallback((fn) => setTasks((all) => ({...all, [active]: fn(all[active])})), [active]);
  const onUpdated = useCallback((value) => {
    if (!value || typeof value !== 'object' || !value.id) return;
    update((current) => ({
      ...current,
      revision: Number.isSafeInteger(value.revision) ? value.revision : current.revision,
      message_count: Number.isSafeInteger(value.message_count) ? value.message_count : current.message_count,
      requirements: {...current.requirements, ...(value.requirements || {})},
      requirements_confirmed: value.requirements_confirmed === true,
    }));
  }, [update]);
  return <div>
    <div className="fixture-actions">
      <button onClick={() => setActive('${A}')}>切换到任务A</button>
      <button onClick={() => setActive('${B}')}>切换到任务B</button>
      <button onClick={() => update((current) => ({...current, revision: current.revision + 1}))}>提升修订</button>
      <button onClick={() => update((current) => ({
        ...current,
        message_count: (Number.isSafeInteger(current.message_count) ? current.message_count : current.messages.length) + 1,
        messages: [...current.messages, {role: 'user', content: '公开合成追加消息'}],
      }))}>追加消息</button>
    </div>
    <div id="fixture-task" data-id={task.id} data-revision={task.revision}
         data-message-count={task.message_count} data-confirmed={task.requirements_confirmed ? 'true' : 'false'} />
    <IntakePanel task={task} blocked={false} onDirty={noop} onActivity={noop} onUpdated={onUpdated}
                 onInterview={noop} onQuestion={noop} onReady={noop} />
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
`;
}

async function startFixture() {
  const viteEntry = require.resolve('vite', {paths: [FRONTEND]});
  const reactEntry = require.resolve('@vitejs/plugin-react', {paths: [FRONTEND]});
  const vite = await import(pathToFileURL(viteEntry).href);
  const reactModule = await import(pathToFileURL(reactEntry).href);
  const react = reactModule.default || reactModule;
  const fixtureDir = path.join(out, 'fixture');
  fs.mkdirSync(fixtureDir);
  fs.writeFileSync(path.join(fixtureDir, 'index.html'),
    '<!doctype html><html><body><div id="root"></div><script type="module" src="/main.tsx"></script></body></html>\n');
  fs.writeFileSync(path.join(fixtureDir, 'main.tsx'), fixtureSource());
  const posix = (value) => value.replace(/\\/g, '/');
  const server = await vite.createServer({
    root: fixtureDir,
    configFile: false,
    logLevel: 'silent',
    appType: 'spa',
    plugins: [react()],
    cacheDir: path.join(fixtureDir, '.vite'),
    optimizeDeps: {entries: [path.join(fixtureDir, 'main.tsx')]},
    server: {
      host: '127.0.0.1',
      port: 0,
      strictPort: false,
      proxy: {},
      hmr: false,
      fs: {strict: true, allow: [PROJECT, FRONTEND, fixtureDir, path.dirname(component)]},
    },
    resolve: {
      alias: [
        {find: /^react$/, replacement: posix(path.join(FRONTEND, 'node_modules', 'react', 'index.js'))},
        {find: /^react-dom\/client$/, replacement: posix(path.join(FRONTEND, 'node_modules', 'react-dom', 'client.js'))},
        {find: /^react-dom$/, replacement: posix(path.join(FRONTEND, 'node_modules', 'react-dom', 'index.js'))},
        {find: /^react\/jsx-runtime$/, replacement: posix(path.join(FRONTEND, 'node_modules', 'react', 'jsx-runtime.js'))},
        {find: /^react\/jsx-dev-runtime$/, replacement: posix(path.join(FRONTEND, 'node_modules', 'react', 'jsx-dev-runtime.js'))},
        {find: /^@component$/, replacement: posix(component)},
      ],
    },
  });
  await server.listen();
  const address = server.httpServer && server.httpServer.address();
  if (!address || typeof address === 'string') throw new Error('无法取得 fixture 随机端口');
  return {server, base: `http://127.0.0.1:${address.port}`};
}

function expectedAnswers() {
  return Object.fromEntries(TOPICS.map(([id]) => [id, `合成答案-${id}`]));
}

function lastToken(id) {
  for (let index = proof.gets.length - 1; index >= 0; index -= 1) {
    if (proof.gets[index].id === id) return proof.gets[index].token;
  }
  return null;
}

(async () => {
  const started = await startFixture();
  server = started.server;
  const base = started.base;
  const origin = new URL(base).origin;

  browser = await playwright.chromium.launch({channel: 'msedge', headless: true});
  page = await browser.newPage({viewport: {width: 1280, height: 1000}});
  page.setDefaultTimeout(10000);
  page.on('pageerror', (error) => proof.page_errors.push(String(error && error.message || error)));

  await page.route('**/*', async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) {
      proof.external_blocked += 1;
      return route.abort();
    }
    if (!url.pathname.startsWith('/api/')) {
      if (request.method() !== 'GET') {
        proof.blocked_api += 1;
        return route.abort();
      }
      return route.continue();
    }
    const getMatch = url.pathname.match(/^\/api\/tasks\/([^/]+)\/intake$/);
    if (getMatch && request.method() === 'GET' && fake[getMatch[1]]) {
      const id = getMatch[1];
      proof.gets.push({id, token: fake[id].context_token});
      return route.fulfill({status: 200, contentType: 'application/json', body: JSON.stringify(stateFor(id))});
    }
    const postMatch = url.pathname.match(/^\/api\/tasks\/([^/]+)\/intake\/manual$/);
    if (postMatch && request.method() === 'POST' && fake[postMatch[1]]) {
      let body = null;
      try {
        body = request.postDataJSON();
      } catch {}
      proof.posts.push({taskId: postMatch[1], body});
      const result = manualResult(postMatch[1], body);
      return route.fulfill({status: result.status, contentType: 'application/json', body: JSON.stringify(result.json)});
    }
    proof.blocked_api += 1;
    return route.abort();
  });

  await page.goto(base, {waitUntil: 'load'});
  await page.getByRole('button', {name: '逐项人工复核', exact: true}).click();
  try {
    await page.getByText('复核身份', {exact: true}).waitFor();
  } catch {
    throw new Error('缺“复核身份”UI控件（baseline 应失败）');
  }

  const openForm = async () => {
    await page.getByRole('button', {name: '逐项人工复核', exact: true}).click();
    await page.getByLabel('复核身份').waitFor();
  };
  const begin = async () => {
    const revoke = page.getByRole('button', {name: '撤销复核草稿', exact: true});
    if (await revoke.count()) await revoke.click();
    await openForm();
  };
  const fillAnswers = async () => {
    for (const [id, label] of TOPICS) {
      await page.getByLabel(`复核 · ${label}`).fill(`合成答案-${id}`);
    }
  };
  const ackBox = () => page.locator('.intake-ack input[type=checkbox]');
  const saveBtn = () => page.getByRole('button', {name: '保存人工复核与需求', exact: true});
  const waitPost = () => page.waitForResponse((response) =>
    response.request().method() === 'POST' && response.url().endsWith('/intake/manual'));
  const waitGet = (id) => page.waitForResponse((response) =>
    response.request().method() === 'GET' && response.url().endsWith(`/api/tasks/${id}/intake`));
  const lastPost = () => proof.posts[proof.posts.length - 1];
  const taskInfo = async () => {
    const info = await page.locator('#fixture-task').evaluate((node) => ({
      id: node.getAttribute('data-id'),
      revision: Number(node.getAttribute('data-revision')),
      messageCount: Number(node.getAttribute('data-message-count')),
      confirmed: node.getAttribute('data-confirmed') === 'true',
    }));
    return {...info, sourceToken: lastToken(info.id)};
  };
  const assertPayload = (body, task, actor, note) => {
    assert.deepEqual(Object.keys(body).sort(),
      ['acknowledge_review', 'actor', 'actor_note', 'answers', 'context_token', 'revision']);
    assert.equal(body.revision, task.revision);
    assert.ok(task.sourceToken, '提交前未捕获已 GET 的 context_token');
    assert.equal(body.context_token, task.sourceToken);
    assert.deepEqual(body.answers, expectedAnswers());
    assert.equal(body.acknowledge_review, true);
    assert.equal(body.actor, actor);
    assert.equal(body.actor_note, note);
  };

  async function scenario(name, fn) {
    proof.scenario = name;
    try {
      await fn();
      proof.scenarios.push({name, status: 'passed'});
    } catch (error) {
      proof.scenarios.push({name, status: 'failed', error: error.message});
      throw error;
    } finally {
      proof.scenario = null;
    }
  }

  await scenario('default-local-operator-payload', async () => {
    await begin();
    assert.equal(await page.getByLabel('复核身份').inputValue(), 'local_operator');
    assert.equal(await page.getByLabel('委托与逐项复核依据').count(), 0);
    await fillAnswers();
    await ackBox().check();
    assert.equal(await saveBtn().isEnabled(), true);
    const before = await taskInfo();
    const postWait = waitPost();
    const getWait = waitGet(before.id);
    await saveBtn().click();
    assert.equal((await postWait).status(), 200);
    await getWait;
    assertPayload(lastPost().body, before, 'local_operator', '');
    await page.getByText(/逐项人工声明/).first().waitFor();
    assert.equal((await taskInfo()).confirmed, false);
  });

  await scenario('agent-empty-note-disabled-no-post', async () => {
    await begin();
    await page.getByLabel('复核身份').selectOption('agent_delegated');
    assert.equal(await ackBox().isChecked(), false);
    await fillAnswers();
    await ackBox().check();
    assert.equal(await saveBtn().isDisabled(), true);
    await page.getByLabel('委托与逐项复核依据').fill('   ');
    assert.equal(await ackBox().isChecked(), false);
    await ackBox().check();
    assert.equal(await saveBtn().isDisabled(), true);
    const count = proof.posts.length;
    await page.waitForTimeout(400);
    assert.equal(proof.posts.length, count);
  });

  await scenario('valid-agent-trimmed-note-payload', async () => {
    await page.getByLabel('委托与逐项复核依据').fill('  合成代理委托与逐项依据  ');
    assert.equal(await ackBox().isChecked(), false);
    await ackBox().check();
    assert.equal(await saveBtn().isEnabled(), true);
    const before = await taskInfo();
    const postWait = waitPost();
    const getWait = waitGet(before.id);
    await saveBtn().click();
    assert.equal((await postWait).status(), 200);
    await getWait;
    assert.equal(lastPost().taskId, before.id);
    assertPayload(lastPost().body, before, 'agent_delegated', '合成代理委托与逐项依据');
    await page.getByText(/代理受托逐项复核/).first().waitFor();
    assert.equal((await taskInfo()).confirmed, false);
  });

  await scenario('ack-cleared-by-answer-identity-and-note', async () => {
    await begin();
    await ackBox().check();
    await page.getByLabel('复核 · 目标与范围').fill('合成答案-goal-改动');
    assert.equal(await ackBox().isChecked(), false);
    assert.equal(await saveBtn().isDisabled(), true);

    await ackBox().check();
    await page.getByLabel('复核身份').selectOption('agent_delegated');
    assert.equal(await ackBox().isChecked(), false);

    await ackBox().check();
    await page.getByLabel('委托与逐项复核依据').fill('依据A');
    assert.equal(await ackBox().isChecked(), false);

    await ackBox().check();
    await page.getByLabel('委托与逐项复核依据').fill('依据B');
    assert.equal(await ackBox().isChecked(), false);

    await ackBox().check();
    await page.getByLabel('复核身份').selectOption('local_operator');
    assert.equal(await ackBox().isChecked(), false);
  });

  await scenario('fake-422-preserves-text-actor-note-no-retry', async () => {
    await begin();
    await page.getByLabel('复核身份').selectOption('agent_delegated');
    await fillAnswers();
    await page.getByLabel('委托与逐项复核依据').fill('合成依据422');
    await ackBox().check();
    fake[A].mode = '422';
    const count = proof.posts.length;
    const postWait = waitPost();
    await saveBtn().click();
    assert.equal((await postWait).status(), 422);
    assert.match(await page.locator('.alert.error').innerText(), /代理复核须说明委托及复核依据/);
    assert.equal(await page.getByLabel('复核身份').inputValue(), 'agent_delegated');
    assert.equal(await page.getByLabel('委托与逐项复核依据').inputValue(), '合成依据422');
    assert.equal(await page.getByLabel('复核 · 目标与范围').inputValue(), '合成答案-goal');
    await page.waitForTimeout(400);
    assert.equal(proof.posts.length, count + 1);
    fake[A].mode = 'ok';
  });

  await scenario('fake-409-preserves-text-actor-note-no-retry', async () => {
    await begin();
    await page.getByLabel('复核身份').selectOption('agent_delegated');
    await fillAnswers();
    await page.getByLabel('委托与逐项复核依据').fill('合成依据409');
    await ackBox().check();
    fake[A].mode = '409';
    const count = proof.posts.length;
    const postWait = waitPost();
    await saveBtn().click();
    assert.equal((await postWait).status(), 409);
    assert.match(await page.locator('.alert.error').innerText(), /对话、资料或需求已变化/);
    assert.equal(await page.getByLabel('复核身份').inputValue(), 'agent_delegated');
    assert.equal(await page.getByLabel('委托与逐项复核依据').inputValue(), '合成依据409');
    await page.waitForTimeout(400);
    assert.equal(proof.posts.length, count + 1);
    fake[A].mode = 'ok';
  });

  await scenario('revoke-reopen-resets-identity-note-ack', async () => {
    await begin();
    await page.getByLabel('复核身份').selectOption('agent_delegated');
    await page.getByLabel('委托与逐项复核依据').fill('待撤销依据');
    await ackBox().check();
    await page.getByRole('button', {name: '撤销复核草稿', exact: true}).click();
    assert.equal(await saveBtn().count(), 0);
    await openForm();
    assert.equal(await page.getByLabel('复核身份').inputValue(), 'local_operator');
    assert.equal(await page.getByLabel('委托与逐项复核依据').count(), 0);
    assert.equal(await ackBox().isChecked(), false);
  });

  await scenario('task-revision-message-reset-isolation', async () => {
    const arm = async () => {
      await page.getByLabel('复核身份').selectOption('agent_delegated');
      await page.getByLabel('委托与逐项复核依据').fill('不应继承的依据');
      await ackBox().check();
    };
    const assertReset = async (label) => {
      await page.getByRole('button', {name: '保存人工复核与需求', exact: true}).waitFor({state: 'detached'});
      await openForm();
      assert.equal(await page.getByLabel('复核身份').inputValue(), 'local_operator', `${label} 身份未重置`);
      assert.equal(await page.getByLabel('委托与逐项复核依据').count(), 0, `${label} 依据未重置`);
      assert.equal(await ackBox().isChecked(), false, `${label} ack未重置`);
    };
    await begin();
    await arm();
    const getB = waitGet(B);
    await page.getByRole('button', {name: '切换到任务B', exact: true}).click();
    await getB;
    await assertReset('任务B');
    await arm();
    const getA = waitGet(A);
    await page.getByRole('button', {name: '切换到任务A', exact: true}).click();
    await getA;
    await assertReset('任务A');
    await arm();
    const getRevision = waitGet(A);
    await page.getByRole('button', {name: '提升修订', exact: true}).click();
    await getRevision;
    await assertReset('修订变化');
    await arm();
    const getMessage = waitGet(A);
    await page.getByRole('button', {name: '追加消息', exact: true}).click();
    await getMessage;
    await assertReset('消息变化');
  });

  assert.deepEqual(proof.page_errors, []);
  assert.equal(proof.external_blocked, 0);
  assert.equal(proof.blocked_api, 0);
  assert.equal(proof.posts.length, 4);
  proof.state = 'passed';
})().catch((error) => {
  proof.state = 'failed';
  proof.error = error && error.message || String(error);
  if (page) {
    page.screenshot({path: path.join(out, 'failure.png')}).catch(() => {});
  }
  process.exitCode = 1;
}).finally(async () => {
  try {
    if (browser) await browser.close();
  } catch {}
  try {
    if (server) await server.close();
  } catch {}
  fs.writeFileSync(path.join(out, 'proof.json'), JSON.stringify(proof, null, 2));
});
