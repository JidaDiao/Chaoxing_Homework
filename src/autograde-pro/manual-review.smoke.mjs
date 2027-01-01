// Run after npm run build with system Chrome and an existing Playwright installation:
// NODE_PATH=<directory containing playwright-core> node --test manual-review.smoke.mjs
import test from 'node:test';
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

test('manual review badges on the built panel (offline)', async t => {
  const { chromium } = createRequire(import.meta.url)('playwright-core');
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 } });
  page.setDefaultTimeout(8000);
  const origin = 'http://127.0.0.1:31890';
  const dist = new URL('../static/autograde-pro/', import.meta.url);
  const file = { name: '答卷.pdf' };
  const attached = { has_attachment: true, attachments: [file] };
  const students = {
    已批改: { ...attached, needs_manual_review: false, answers: { q: { ...attached, text: ['正文'] } } },
    仅附件: { ...attached, needs_manual_review: true, answers: { q: { ...attached, text: [] } } },
    旧截图: { answers: { q: { ...attached, images: ['截图'] } } },
    旧附件: { answers: { q: { ...attached, text: [' '] }, other: { text: ['另一题'] } } },
    明确免核验: { ...attached, needs_manual_review: false, answers: { q: { ...attached, needs_manual_review: true } } },
    缺分: { has_attachment: false, needs_manual_review: true, answers: {} },
  };
  const assignments = [
    { id: 'a', title: '附件作业', manual_review_count: 1, has_attachment_manual_review: true },
    { id: 'b', title: '缺分作业', manual_review_count: 1, has_attachment_manual_review: false },
  ];
  const byAssignment = { a: ['已批改', '仅附件'], b: ['缺分'] };
  const routes = {
    '/auth/me': { username: 'reviewer', auth_disabled: false },
    '/configs/': {},
    '/tasks': [],
    '/data/courses': [{ id: 'c', name: '离线课程' }],
    '/data/courses/c/classes': [{ id: 'cl', name: '离线班级' }],
    '/data/classes/cl/assignments': assignments,
  };
  await page.route('**/*', route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort();
    const path = decodeURIComponent(url.pathname);
    if (path === '/' || /^\/static\/autograde-pro\/assets\/[\w.-]+$/.test(path)) {
      const asset = path === '/' ? 'index.html' : 'assets/' + path.split('/').pop();
      return route.fulfill({ path: fileURLToPath(new URL(asset, dist)) });
    }
    if (path in routes) return route.fulfill({ json: routes[path] });
    const match = path.match(/^\/data\/assignments\/(\w+)\/students(?:\/(.+))?$/);
    if (!match) return route.abort();
    const [, id, name] = match;
    if (!name) {
      return route.fulfill({ json: byAssignment[id].map(key => ({
        name: key, answer_count: 1, has_attachment: students[key].has_attachment,
        needs_manual_review: students[key].needs_manual_review,
      })) });
    }
    if (request.method() === 'PUT') {
      const { answers } = request.postDataJSON();
      if (answers.q.text[0] !== '补充正文') return route.abort();
      students[name] = { ...attached, answers, needs_manual_review: false };
      assignments[0] = { ...assignments[0], manual_review_count: 0, has_attachment_manual_review: false };
    }
    return route.fulfill({ json: { name, ...students[name] } });
  });

  const label = name => page.getByText(name, { exact: true }).first();
  const click = name => label(name).click();
  const row = name => page.getByRole('button', { name: new RegExp(name) });
  const badge = '含附件需人工核验';
  const plain = '需人工核验';
  const count = async name => page.getByText(name, { exact: true }).count();
  await page.goto(origin);
  await click('数据管理');
  await click('离线课程');
  await click('离线班级');
  await click('附件作业');
  await click('已批改');
  await label('附件列表 · 答卷.pdf').waitFor();
  assert.doesNotMatch(await row('已批改').innerText(), /需人工核验/);
  assert.equal(await count(badge), 1); // Only the other student's row.
  await click('仅附件');
  const editor = page.locator('textarea');
  await page.waitForFunction(() => document.querySelector('textarea')?.value.includes('"text": []'));
  assert.equal(await count(badge), 2);
  await editor.fill(JSON.stringify({ q: { ...attached, text: ['补充正文'] } }));
  await click('保存修改');
  await label(badge).waitFor({ state: 'hidden' });
  await label(badge + ' (1)').waitFor({ state: 'hidden' });
  await label('附件列表 · 答卷.pdf').waitFor();
  assert.equal(await count(badge), 0);
  console.log('PASS mixed submission and attachment-only correction, including assignment count');

  await click('缺分作业');
  await click('缺分');
  await label('学生作业详情').waitFor();
  assert.equal(await count(plain), 2);
  assert.equal(await count(plain + ' (1)'), 1);
  assert.equal(await count(badge), 0);
  console.log('PASS non-attachment assignment, student row and detail');

  assignments.push({ id: 'c', title: '另一份作业', manual_review_count: 2, has_attachment_manual_review: true });
  await click('作业批改');
  await click('离线课程');
  await click('离线班级');
  await click('缺分作业');
  assert.equal(await count(plain + ' (1)'), 2);
  assert.equal(await count(badge + ' (1)'), 0);
  await click('另一份作业');
  await label(badge + ' (3)').waitFor();
  assert.equal(await count(badge + ' (2)'), 1);
  console.log('PASS grading cards and single / mixed selection summaries');

  byAssignment.a = ['旧截图', '旧附件', '明确免核验'];
  await click('数据管理');
  await click('离线课程');
  await click('离线班级');
  await click('附件作业');
  await click('旧截图');
  await label('附件列表 · 答卷.pdf').waitFor();
  assert.equal(await count(badge), 0);
  await click('旧附件');
  await label(badge).waitFor();
  assert.equal(await count(badge), 2);
  await click('明确免核验');
  await page.waitForFunction(() => document.querySelector('textarea')?.value.includes('"needs_manual_review": true'));
  assert.equal(await count(badge), 1); // Only the legacy attachment-only row remains.
  assert.doesNotMatch(await row('明确免核验').innerText(), /需人工核验/);
  console.log('PASS legacy fallback and explicit false overriding stale answer flags');
});
