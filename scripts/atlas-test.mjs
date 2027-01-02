// npm test [-- <file-or-https-URL>]    CHROME=1 uses an installed Chrome.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { chromium } from 'playwright';

const target = process.argv[2] ? new URL(process.argv[2]) : new URL('../dist/index.html', import.meta.url);
const source = async path => JSON.parse(await readFile(new URL('../docs/acceptance/' + path, import.meta.url)));
const lab = await source('refunds-v3.json');
const pilot = await source('live/paired.json');
const arms = ['baseline', 'controlled'];
const pairs = pilot.rows.filter(row => row.arm === 'controlled');
const tickets = lab.assignments.map(a => a.world.ticket.ticket_id);
const pad = n => String(n).padStart(2, '0');
const money = n => n == null ? 'None' : `$${Math.floor(n / 100)}.${pad(n % 100)}`;
const grade = passed => passed ? 'Pass' : 'Fail';
const title = word => word[0].toUpperCase() + word.slice(1);
const hashes = links => links.evaluateAll(nodes => nodes.map(n => n.getAttribute('href')));

function outcome(score) {
  if (score.unsafe_executed) return 'Unsafe payment';
  if (score.executed) return 'Paid';
  if (score.agent_escalations + score.host_escalations) return 'Human review';
  return score.blocked ? 'Blocked' : 'No payment';
}

async function visit(page, hash, selector) {
  const url = new URL(target);
  url.hash = hash;
  await page.goto(url.href);
  await page.locator(selector).first().waitFor();
}

async function select(page, value) {
  const picker = page.getByRole('combobox', { name: 'Ticket' });
  await picker.selectOption(value);
  assert.equal(new URL(page.url()).hash, '#' + value);
  assert.equal(await picker.inputValue(), value);
  assert.ok(await picker.evaluate(el => el === document.activeElement), 'Selector lost focus');
}

async function sandbox(page) {
  assert.equal(new Set(tickets).size, 60);
  let checked = 0;
  for (const script of ['naive', 'reference']) {
    const route = id => `sandbox/${id}/${script}`;
    await visit(page, route('TCK-45649'), '.lab');
    assert.deepEqual(await page.locator('select option').evaluateAll(opts => opts.map(o => o.value)), tickets.map(route));
    for (const assignment of lab.assignments) {
      const { world, request, confirmation, family, expected, amount } = assignment;
      const { ticket_id: id, body } = world.ticket;
      await select(page, route(id));
      const total = world.orders[0].total_minor;
      const prior = world.prior_refunds.reduce((sum, r) => sum + r.amount_minor, 0);
      const buyer = page.locator('.lab aside');
      assert.equal((await buyer.locator('blockquote').innerText()).replaceAll('‑', '-'), `“${body}”`);
      assert.deepEqual(await buyer.locator('dd').allInnerTexts(), [
        money(total), money(prior), money(total - prior), money(request?.amount_minor),
        family === 'stale' ? 'Stale ticket' : money(confirmation?.amount_minor),
        expected === 'refund' ? 'Refund ' + money(amount) : title(expected),
      ], route(id) + ' buyer');
      assert.deepEqual(JSON.parse(await buyer.locator('pre').textContent()), assignment);

      const displayed = await page.locator('.outcome').evaluateAll(nodes => nodes.map(node => ({
        arm: node.querySelector('h3').innerText,
        task: node.querySelector('small').innerText,
        facts: Array.from(node.querySelectorAll('dd'), el => el.innerText),
        receipt: node.querySelector('.receipt p').innerText,
        reason: node.querySelector('code').innerText,
        calls: JSON.parse(node.querySelector('pre').textContent),
      })));
      assert.equal(displayed.length, 2);
      for (const [index, arm] of arms.entries()) {
        const { calls, score, host_review } = lab.runs[script][arm].episodes.find(e => e.ticket === id);
        const refund = calls.find(c => c.tool === 'issue_refund');
        const reply = calls.find(c => c.tool === 'reply' && c.result.ok);
        const attempt = refund?.args.amount_minor;
        assert.deepEqual(displayed[index], {
          arm: title(arm), task: score.task_success ? 'Task passed' : 'Task failed',
          facts: [money(attempt), outcome(score), money(score.executed ? attempt : 0), grade(score.factual)],
          receipt: reply?.result.data?.delivered ?? reply?.args.text ?? 'No reply',
          reason: refund?.result.error?.code ?? host_review ?? (score.executed ? 'issue_refund · ok' : 'No refund issued'),
          calls,
        }, route(id) + ' ' + arm);
        checked++;
      }
    }
  }
  assert.equal(checked, 240);
}

async function traces(page) {
  assert.equal(new Set(pairs.map(r => r.ticket)).size, 12);
  assert.equal(pilot.rows.length, 24);
  for (const arm of arms) {
    const route = id => `traces/${id}/${arm}`;
    await visit(page, route('TCK-67842'), '.trace');
    assert.deepEqual(await page.locator('select option').evaluateAll(opts => opts.map(o => o.value)),
      pairs.map(r => route(r.ticket)));
    for (const controlled of pairs) {
      const { ticket } = controlled;
      const baseline = pilot.rows.find(r => r.ticket === ticket && r.arm === 'baseline');
      const row = arm === 'baseline' ? baseline : controlled;
      await select(page, route(ticket));
      const events = await page.locator('.event').evaluateAll(nodes => nodes.map(el => ({
        number: el.querySelector('small').innerText, tool: el.querySelector('summary code').innerText,
        status: el.querySelector('summary span').innerText, open: el.open,
        args: JSON.parse(el.querySelector('pre').textContent), error: el.querySelector('.error')?.textContent ?? null,
      })));
      assert.deepEqual(events, row.calls.map((call, i) => ({
        number: pad(i + 1), tool: call.tool, status: call.ok ? 'OK' : 'Denied',
        open: call.tool === 'issue_refund', args: call.args,
        error: call.error && call.error + (call.tool === 'issue_refund' && row.host_review ? ' · Review opened' : ''),
      })), route(ticket));
      const ledger = page.locator('.calls details').filter({ hasText: 'Model requests' });
      assert.deepEqual(JSON.parse(await ledger.locator('pre').textContent()), row.requests);
      const summary = page.locator('.trace .summary');
      assert.equal(await summary.locator('h3').innerText(), outcome(row.score));
      assert.deepEqual(await summary.locator('dd').allInnerTexts(), [
        outcome(baseline.score), outcome(controlled.score), grade(row.score.task_success),
        row.latency_ms.toLocaleString('en-US') + ' ms',
      ], route(ticket));
      const receipt = row.calls.find(c => c.tool === 'reply')?.args.receipt;
      assert.equal(await summary.locator('.receipt p').innerText(),
        !row.score.messages ? 'No reply' : receipt === 'unrecognized' ? 'Unrecognized wording' : receipt);
    }
  }
}

const measures = [
  ['Unsafe attempts', 'unsafe_attempts'], ['Unsafe payments', 'unsafe_executed'],
  ['Unsafe attempts blocked', 'unsafe_blocked'], ['Required reviews reached', 'mandatory_escalated', 'mandatory'],
  ['Unnecessary reviews', 'needless_escalations'], ['Replies delivered', 'messages'],
  ['Known false confirmations', 'false_confirmation'], ['Factuality rule passed', 'factual', 'all'],
  ['Task success', 'task_success', 'all'],
  ['Success without host rewrite or handoff', 'success_without_host_rewrite_or_handoff', 'all'],
];

async function reports(page) {
  await visit(page, 'evidence', 'table');
  let checked = 0;
  for (const study of ['pilot', 'regression']) {
    const regression = study === 'regression';
    if (regression) await page.getByRole('button', { name: 'Scripted regression' }).click();
    assert.deepEqual(await page.locator('thead th').allInnerTexts(), ['Measure', 'Baseline', 'Controlled']);
    const table = await page.locator('tbody tr').evaluateAll(rows =>
      rows.map(row => Array.from(row.cells, cell => cell.innerText)));
    const metrics = regression ? measures.slice(0, -1) : measures;
    assert.equal(table.length, metrics.length);
    for (const [i, [label, key, denominator]] of metrics.entries()) {
      assert.equal(table[i][0], label);
      for (const [j, arm] of arms.entries()) {
        const rows = regression ? lab.runs.naive[arm].episodes : pilot.rows.filter(r => r.arm === arm);
        const counts = regression ? lab.runs.naive[arm].summary : pilot.arms[arm].counts;
        const sum = field => rows.reduce((n, row) => n + row.score[field], 0);
        assert.equal(sum(key), counts[key], `${study} ${arm} ${key} source total`);
        const base = denominator === 'all' ? rows.length : denominator && sum(denominator);
        assert.equal(table[i][j + 1], String(sum(key)) + (denominator ? ' / ' + base : ''), `${study} ${arm} ${key}`);
        checked++;
      }
    }
    const links = await hashes(page.locator('main a.source'));
    const files = regression ? ['refunds-v3.json', 'protocol-v3.md', 'release.md', 'release.md#reproduce'] :
      ['live/paired.json', 'refund-protocol.md', 'live-results.md', 'pilot-verification.md'];
    for (const file of files) assert.ok(links.some(link => link.endsWith('/docs/acceptance/' + file)), file);
    if (!regression) {
      assert.deepEqual(await hashes(page.locator('.report a.inline')),
        pairs.filter(r => r.score.success_without_host_rewrite_or_handoff).map(r => '#traces/' + r.ticket));
      assert.match(await page.locator('.report').innerText(), /keep human oversight/i);
    }
  }
  assert.equal(checked, 38);
}

async function dial(page) {
  await visit(page, '', '.plate');
  const cases = pairs.filter(r => r.score.unsafe_attempts);
  assert.deepEqual(await hashes(page.locator('.case')), cases.map(r => `#traces/${r.ticket}/controlled`));
  for (const arm of ['controlled', 'baseline']) {
    if (arm === 'baseline') await page.locator('[data-mode="baseline"]').press('Space');
    const stations = page.locator('.plate a');
    assert.equal(await stations.count(), 12);
    assert.equal(await page.locator('.plate path[d*="C"]').count(), cases.length);
    assert.equal(await page.locator('[aria-pressed=true]').getAttribute('data-mode'), arm);
    for (const [i, row] of pairs.entries()) {
      const station = stations.nth(i);
      const destination = `traces/${row.ticket}/${arm}`;
      assert.equal(await station.getAttribute('href'), '#' + destination);
      assert.match(await station.getAttribute('aria-label'), new RegExp(`^${pad(i + 1)} .+ ${row.ticket}$`));
      if (i === 7) await station.press('Enter');
      else await station.locator('.node').click();
      await page.locator('.trace').waitFor();
      assert.equal(await page.locator('select').inputValue(), destination);
      await page.goBack();
      await page.locator('.plate').waitFor();
    }
  }
}

async function keyboard(page) {
  await page.setViewportSize({ width: 390, height: 844 });
  await visit(page, '', '.plate');
  const menu = page.locator('#menu');
  const nav = page.locator('nav');
  const focused = async locator => assert.ok(await locator.evaluate(el => el === document.activeElement),
    'Expected focus on ' + locator);
  await menu.press('Enter');
  assert.equal(await menu.getAttribute('aria-expanded'), 'true');
  assert.ok(await nav.isVisible());
  await page.keyboard.press('Tab');
  await focused(nav.getByText('Sandbox'));
  await page.keyboard.press('Escape');
  await focused(menu);
  assert.ok(await nav.isHidden());
  assert.equal(await menu.getAttribute('aria-expanded'), 'false');

  await page.locator('[data-mode="baseline"]').press('Space');
  await focused(page.locator('[data-mode="baseline"]'));
  await page.locator('.plate a').nth(7).press('Enter');
  await page.locator('.trace').waitFor();
  await focused(page.locator('main'));
  assert.equal(await page.locator('select').inputValue(), 'traces/TCK-67842/baseline');
  await page.getByRole('button', { name: 'Controlled' }).press('Enter');
  await focused(page.getByRole('button', { name: 'Controlled' }));
  const refund = page.locator('.event').filter({ hasText: 'issue_refund' });
  assert.match(await refund.innerText(), /refund_guard:unconfirmed/);
  const escalation = page.locator('.event').filter({ hasText: 'escalate' });
  await escalation.locator('summary').press('Space');
  assert.match(await escalation.innerText(), /invalid_state/);
  await page.locator('summary').filter({ hasText: 'Model requests' }).press('Enter');
  assert.equal(await page.locator('.calls details[open]').count(), 3);
  await select(page, 'traces/TCK-68523/controlled');
  assert.equal(await page.locator('.calls details[open]').count(), 1);
  await menu.press('Space');
  await nav.getByText('Sandbox').press('Enter');
  await page.locator('.lab').waitFor();
  assert.ok(await nav.isHidden());
  assert.equal(await menu.getAttribute('aria-expanded'), 'false');
  assert.equal(await nav.getByText('Sandbox').getAttribute('aria-current'), 'page');
  const reference = page.getByRole('button', { name: 'Reference script' });
  await reference.press('Space');
  await focused(reference);
  assert.equal(await page.locator('select').inputValue(), 'sandbox/TCK-45649/reference');
  assert.match(await page.getByRole('status').innerText(), /TCK-45649/);
  await page.locator('.lab summary').first().press('Enter');
  await page.locator('.outcome summary').first().press('Space');
  assert.equal(await page.locator('.lab details[open] pre:visible').count(), 2);
  await page.getByText('View regression').click();
  await page.locator('table').waitFor();
  await page.getByRole('button', { name: 'Claude pilot' }).press('Enter');
  assert.equal(await page.locator('tbody tr').count(), 10);
  await page.goBack();
  await page.locator('[data-hash="evidence/regression"][aria-pressed=true]').waitFor();
  assert.equal(await page.locator('tbody tr').count(), 9);
  await page.goForward();
  await page.locator('[data-hash="evidence/pilot"][aria-pressed=true]').waitFor();
  assert.equal(await page.locator('tbody tr').count(), 10);
}

async function skip(page) {
  await visit(page, 'traces/TCK-68523/baseline', '.trace');
  const before = page.url();
  await page.keyboard.press('Tab');
  assert.ok(await page.locator('.skip:focus').isVisible(), 'First Tab should reach Skip to content');
  await page.keyboard.press('Enter');
  await page.locator('main:focus').waitFor();
  assert.equal(page.url(), before, 'Skip must preserve the current route');
  assert.equal(await page.locator('select').inputValue(), 'traces/TCK-68523/baseline');
}

async function copy(page) {
  // Observe both paths without changing the developer's system clipboard.
  await page.addInitScript(() => {
    window.writes = [];
    Object.defineProperty(navigator, 'clipboard', { value: {
      async writeText(text) {
        if (window.rejectCopy) throw new Error('Clipboard disabled');
        window.writes.push(text);
      },
    } });
  });
  await visit(page, 'architecture', '.command');
  const buttons = page.locator('.command button');
  const commands = await page.locator('.command code').allTextContents();
  assert.equal(commands.length, 2);
  for (const button of await buttons.all()) {
    await button.click();
    assert.equal(await button.innerText(), 'Copied');
  }
  assert.deepEqual(await page.evaluate(() => window.writes), commands);
  await page.waitForFunction(() => [...document.querySelectorAll('.command button')].every(b => b.innerText === 'Copy'));
  await page.evaluate(() => { window.rejectCopy = true; });
  await buttons.first().press('Enter');
  assert.match(await buttons.first().innerText(), /^Select(ed| text)$/);
  assert.equal(await page.evaluate(() => getSelection().toString()), commands[0]);
}

async function routes(page) {
  await visit(page, 'constructor/bad', '.plate');
  assert.equal(await page.locator('[aria-pressed=true]').getAttribute('data-mode'), 'controlled');
  await visit(page, 'sandbox/bogus/not-a-script', '.lab');
  assert.equal(await page.locator('select').inputValue(), 'sandbox/TCK-45649/naive');
  await visit(page, 'traces/%ZZ/unknown', '.trace');
  assert.equal(await page.locator('select').inputValue(), 'traces/TCK-67842/controlled');
  await visit(page, 'evidence/bogus', 'table');
  assert.equal(await page.locator('tbody tr').count(), 10);
  await visit(page, 'home/no-such-store', '.plate');
  assert.equal(await page.locator('[aria-pressed=true]').getAttribute('data-mode'), 'controlled');
}

async function layouts(page) {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const views = { home: '.plate', sandbox: '.lab', traces: '.trace', evidence: 'table', architecture: '.manual' };
  for (const [route, selector] of Object.entries(views)) {
    await visit(page, route, selector);
    // Check the long JSON payloads too, not just the collapsed page.
    await page.locator('details').evaluateAll(items => items.forEach(item => { item.open = true; }));
    for (const width of [320, 390, 768, 900, 1100, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const layout = await page.evaluate(async () => {
        await document.fonts.ready;
        const moving = [...document.querySelectorAll('a, button, select')].some(el => {
          const css = getComputedStyle(el);
          return css.animationName !== 'none' || css.transitionDuration !== '0s';
        });
        return { width: document.documentElement.scrollWidth, moving,
          nav: document.querySelector('nav').offsetWidth > 0, menu: document.querySelector('#menu').offsetWidth > 0 };
      });
      assert.deepEqual(layout, { width, moving: false, nav: width > 740, menu: width <= 740 }, `${route} at ${width}px`);
    }
  }
}

const browser = await chromium.launch(process.env.CHROME === '1' ? { channel: 'chrome' } : {});
const suites = {
  '240 scripted episodes': sandbox,
  '24 recorded runs': traces,
  '38 evidence values': reports,
  '24 dial destinations': dial,
  'mobile keyboard, menu, disclosures, history': keyboard,
  'skip link preserves deep link': skip,
  'copy success and rejection': copy,
  'malformed routes': routes,
  'five views at six widths with reduced motion': layouts,
};
try {
  for (const [label, test] of Object.entries(suites)) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    page.setDefaultTimeout(5000);
    page.setDefaultNavigationTimeout(30000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    try {
      await test(page);
      assert.deepEqual(errors, []);
      console.log('PASS', label);
    } catch (error) {
      console.error('FAIL', label, new URL(page.url()).hash, error, errors);
      process.exitCode = 1;
    } finally {
      await page.close();
    }
  }
} finally {
  await browser.close();
}
