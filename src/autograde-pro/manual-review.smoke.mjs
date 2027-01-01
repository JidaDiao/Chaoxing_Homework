// Run after npm run build with system Chrome and an existing Playwright installation:
// NODE_PATH=<directory containing playwright-core> node --test manual-review.smoke.mjs
import test from 'node:test';
import { createRequire } from 'node:module';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';

async function offlinePanel(t, respond) {
  const { chromium } = createRequire(import.meta.url)('playwright-core');
  const browser = await chromium.launch({ channel: 'chrome', timeout: 120000 });
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 1440, height: 980 } });
  page.setDefaultTimeout(30000);
  const origin = 'http://127.0.0.1:31890';
  const dist = new URL('../static/autograde-pro/', import.meta.url);
  await page.route('**/*', route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.origin !== origin) return route.abort();
    const path = decodeURIComponent(url.pathname);
    if (path === '/' || /^\/static\/autograde-pro\/assets\/[\w.-]+$/.test(path)) {
      const asset = path === '/' ? 'index.html' : 'assets/' + path.split('/').pop();
      return route.fulfill({ path: fileURLToPath(new URL(asset, dist)) });
    }
    return respond(route, request, path, url);
  });
  return { page, origin };
}

test('manual review badges on the built panel (offline)', async t => {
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
    { id: 'a', title: '附件作业', pending_count: null, manual_review_count: 1, has_attachment_manual_review: true },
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
  const { page, origin } = await offlinePanel(t, (route, request, path) => {
    if (path === '/dashboard/metrics') return route.fulfill({ json: { days: 7, summary: {}, daily_trends: [] } });
    if (path === '/data/assignments/a/payload') {
      if (request.method() === 'PUT') {
        assignments[0].manual_review_count = 1;
        assignments[0].has_attachment_manual_review = true;
      }
      return route.fulfill({ json: { payload: { students: {} } } });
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
    if (request.method() === 'DELETE') {
      assignments[0].manual_review_count = 0;
      assignments[0].has_attachment_manual_review = false;
      byAssignment.a = byAssignment.a.filter(key => key !== name);
      return route.fulfill({ json: { ok: true } });
    }
    if (request.method() === 'PUT' && name === '明确免核验') return route.fulfill({ status: 401, json: {} });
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
  await page.goto(origin, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await click('数据管理');
  await click('离线课程');
  await click('离线班级');
  await click('附件作业');
  assert.doesNotMatch(await row('附件作业').innerText(), /未批阅 null/);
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

  await click('缺分作业');
  await click('附件作业');
  await click('加载作业数据');
  await click('保存作业数据');
  await label(badge + ' (1)').waitFor();
  await click('旧附件');
  await label('学生作业详情').waitFor();
  page.once('dialog', dialog => dialog.accept());
  await click('删除学生');
  await label(badge + ' (1)').waitFor({ state: 'hidden' });
  await click('明确免核验');
  await label('学生作业详情').waitFor();
  const dialogs = [];
  page.on('dialog', dialog => { dialogs.push(dialog.message()); return dialog.dismiss(); });
  await click('保存修改');
  await label('登录已失效，请重新登录').waitFor();
  assert.deepEqual(dialogs, []);
  console.log('PASS JSON and delete counts, null pending count, silent 401 redirect');
});

test('dashboard, overrides, upload, storage and secrets (offline)', async t => {
  const assignment = { id: 'a', title: '期末作业', status: 'graded', manual_review_count: 1, has_attachment_manual_review: true };
  const students = [
    { name: '小林', student_id: '6101', original_score: 0, final_score: 0, has_attachment: true,
      needs_manual_review: true, anomalies: ['zero_score', 'needs_manual_review'] },
    { name: '小夏', student_id: '6102', original_score: 93, normalized_score: 95, final_score: 95, anomalies: [] },
  ];
  const stats = { tasks_total_dirs: 4, tasks_total_bytes: 0, empty_upload_dirs: 1, redundant_history_dirs: 1,
    protected_dirs: 2, image_cache_files: 1, image_cache_bytes: 1024, image_cache_max_bytes: 2048,
    image_cache_max_files: 100, total_bytes: 1024 };
  const secrets = ['api_key', 'service_token', 'password'].map(key => ({
    key, group: key === 'password' ? 'Crawler' : 'LLM', type: 'str', description: key + ' 字段',
    is_secret: key === 'service_token', configured: true, value: '********',
  }));
  const routes = {
    '/auth/me': { username: 'admin' }, '/tasks': [], '/configs/': { settings: secrets },
    '/data/courses': [{ id: 'c', name: '离线课程' }],
    '/data/courses/c/classes': [{ id: 'cl', name: '离线班级' }],
    '/data/classes/cl/assignments': [assignment], '/storage/stats': stats,
    '/assignments/plagiarism-review': { assignments: [] },
  };
  const puts = [], cleanups = [], uploads = [], ranges = [];
  let savedConfigs, denied = true;
  const { page, origin } = await offlinePanel(t, (route, request, path, url) => {
    if (path === '/dashboard/metrics') {
      const days = Number(url.searchParams.get('days'));
      ranges.push(days);
      const daily_trends = Array.from({ length: days }, (_, i) => ({
        date: '2026-12-' + String(i + 1).padStart(2, '0'),
        crawl_success: 1, crawl_failed: 0, grade_success: i, grade_failed: 1,
        upload_success: 2, upload_failed: 1, total_success: i + 3, total_failed: 2,
      }));
      return route.fulfill({ json: { days, daily_trends: days === 14 ? [] : daily_trends, summary: {
        total_tasks: 45, running_tasks: 3, pending_tasks: 4, success_tasks: 32, failed_tasks: 6,
        crawled_assignments: 31, graded_assignments: 17, uploaded_assignments: 12, manual_review_assignments: 5,
      } } });
    }
    if (path === '/assignments/a/scores') {
      if (request.method() === 'PUT') {
        if (denied) {
          denied = false;
          return route.fulfill({ status: 403, json: {} });
        }
        const { overrides } = request.postDataJSON();
        puts.push(overrides);
        for (const item of overrides) {
          const s = students.find(row => row.name === item.name);
          Object.assign(s, { manual_score: item.score, final_score: item.score, scoring_criteria: item.scoring_criteria,
            is_manual_override: true, anomalies: [] });
          if (item.clear_manual_review) {
            s.needs_manual_review = false;
            assignment.manual_review_count = 0;
            assignment.has_attachment_manual_review = false;
          }
        }
      }
      const [min, max] = students.map(s => s.final_score);
      const histogram = ['0-59','60-69','70-79','80-89','90-100'].map(bucket => {
        const [start, end] = bucket.split('-').map(Number);
        return { bucket, count: students.filter(s => s.final_score >= start && s.final_score < end + 1).length };
      });
      return route.fulfill({ json: { assignment_id: 'a', assignment_title: assignment.title, students, has_scores: true,
        summary: { scored_count: 2, total_students: 2, mean: (min + max) / 2, median: (min + max) / 2,
          max_score: max, min_score: min, manual_review_count: assignment.manual_review_count,
          manual_override_count: students.filter(s => s.is_manual_override).length, histogram } } });
    }
    if (path === '/assignments/upload-templates') {
      uploads.push(request.postDataJSON());
      return route.fulfill({ json: {} });
    }
    if (path === '/storage/cleanup') {
      const body = request.postDataJSON();
      cleanups.push(body);
      return route.fulfill({ json: { dry_run: body.dry_run, reclaimed_bytes: 1024, protected_skipped_dirs: 2,
        items: [{ category: 'image_cache', path: '_image_cache/old.jpg', bytes: 1024 }],
        stats_after: body.dry_run ? stats : { ...stats, total_bytes: 0, image_cache_bytes: 0, image_cache_files: 0 } } });
    }
    if (path === '/configs/' && request.method() === 'PUT') {
      savedConfigs = request.postDataJSON();
      secrets[0].configured = false;
      secrets[0].value = '';
      return route.fulfill({ json: {} });
    }
    return path in routes ? route.fulfill({ json: routes[path] }) : route.abort();
  });
  const button = name => page.getByRole('button', { name, exact: true }).first();
  const click = name => button(name).click();
  const label = name => page.getByText(name, { exact: true }).first();
  const field = name => page.getByLabel(name, { exact: true });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(origin, { waitUntil: 'domcontentloaded', timeout: 60000 });
  await label('已批改作业').waitFor();
  await page.getByRole('button', { name: /^2026-12-02/ }).hover();
  assert.match(await page.getByRole('tooltip').innerText(), /批改\s+成功 1.*失败 1/);
  await click('14 天');
  await label('所选时段暂无成功或失败记录').waitFor();
  await click('30 天');
  await page.getByRole('button', { name: /^2026-12-30/ }).waitFor();
  assert.deepEqual([...new Set(ranges)], [7, 14, 30]);
  console.log('PASS dashboard ranges, empty state and daily tooltip');

  await click('作业批改');
  await click('离线课程');
  await click('离线班级');
  await label('期末作业').click();
  await click('成绩分布与微调');
  await label('零分').waitFor();
  const bars = page.getByRole('list', { name: '分数段人数' }).getByRole('listitem');
  assert.equal(await bars.count(), 5);
  assert.match(await bars.first().innerText(), /1 人/);
  await click('低分<60');
  assert.equal(await label('小夏').count(), 0);
  await click('高分≥90');
  assert.equal(await label('小林').count(), 0);
  await field('小夏 调整分数').fill('97');
  await click('待人工核验');
  await field('小林 调整分数').fill('101');
  assert.ok(await button('保存 小林').isDisabled());
  await field('小林 调整分数').fill('85.5');
  await field('小林 批语').fill('已核验附件');
  await field('已人工核验').check();
  await click('保存 小林');
  await page.getByText(/权限不足/).waitFor();
  assert.equal(await field('小林 调整分数').inputValue(), '85.5');
  await click('保存 小林');
  await label('没有符合条件的学生。').waitFor();
  assert.deepEqual(puts[0], [{ name: '小林', score: 85.5, scoring_criteria: '已核验附件', clear_manual_review: true }]);
  assert.match(await bars.first().innerText(), /0 人/);
  await click('已微调');
  await label('最终生效分 85.5').waitFor();
  await click('全部');
  assert.equal(await field('小夏 调整分数').inputValue(), '97');
  await field('小林 调整分数').fill('87');
  await field('搜索姓名或学号').fill('6102');
  assert.equal(await label('小林').count(), 0);
  await click('保存全部修改（2）');
  await page.getByText(/已保存 2 人/).waitFor();
  assert.deepEqual(puts[1].map(s => s.score), [97, 87]);
  await click('返回作业列表');
  assert.equal(await page.getByText(/含附件需人工核验/).count(), 0);
  page.once('dialog', dialog => dialog.accept());
  const uploaded = page.waitForResponse(r => r.url().endsWith('/assignments/upload-templates'));
  await click('上传成绩');
  await uploaded;
  assert.deepEqual(uploads[0].assignment_ids, ['a']);
  console.log('PASS score filters, validation, 403 retry, single/batch save, histogram, selection and upload request');

  await click('系统配置');
  await click('清空密钥');
  await click('撤销');
  assert.equal(await field('api_key 字段').getAttribute('placeholder'), '********');
  await click('清空密钥');
  page.once('dialog', dialog => dialog.accept());
  await click('保存所有更改');
  await label('未配置').waitFor();
  assert.deepEqual(savedConfigs.map(c => c.value), ['', '********', '********']);
  console.log('PASS explicit clear, undo, mask retention and configured refresh');

  await page.setViewportSize({ width: 390, height: 844 });
  await field('页面导航').selectOption('data');
  await click('存储概览与安全清理 展开');
  await click('预览清理');
  await label('_image_cache/old.jpg').waitFor();
  assert.equal(cleanups[0].retention_days, 7);
  await page.getByLabel('保留天数').fill('0');
  assert.ok(await button('一键安全清理').isDisabled());
  await field('空上传目录').uncheck();
  await click('预览清理');
  page.once('dialog', dialog => dialog.dismiss());
  await click('一键安全清理');
  assert.equal(cleanups.length, 2);
  page.once('dialog', dialog => dialog.accept());
  await click('一键安全清理');
  await label('0 B（0 字节）').waitFor();
  assert.deepEqual(cleanups.map(c => c.dry_run), [true, true, false]);
  assert.deepEqual(cleanups[2], { retention_days: 0, clean_empty_upload_dirs: false, clean_image_cache: true,
    clean_redundant_task_dirs: true, dry_run: false });
  assert.ok(await button('一键安全清理').isDisabled());
  assert.deepEqual(errors, []);
  console.log('PASS mobile navigation, cleanup preview invalidation, cancel, confirm and stats refresh');
});
