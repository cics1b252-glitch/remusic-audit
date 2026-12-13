/* Real-browser acceptance checks. Uses an already installed Edge/Playwright.
   Usage: node this-file panel.html NEW-results-directory [fixture.html] */
const fs = require('node:fs');
const path = require('node:path');
const http = require('node:http');
const assert = require('node:assert/strict');
const {chromium} = require(process.env.IR_PLAYWRIGHT_MODULE || 'playwright');

(async () => {
  const input = fs.readFileSync(process.argv[2]);
  const output = path.resolve(process.argv[3]);
  fs.mkdirSync(output); // Never overwrite evidence from another run.
  const fixture = process.argv[4] ? fs.readFileSync(process.argv[4]) : null;
  const report = {checks: [], screenshots: [], browser: 'installed Microsoft Edge'};
  const check = (name, value) => {assert.ok(value, name); report.checks.push(name);};
  const server = http.createServer((req, res) => {
    res.setHeader('Content-Type', 'text/html; charset=utf-8');
    if (req.url === '/panel.html') res.end(input);
    else if (req.url === '/fixture.html' && fixture) res.end(fixture);
    else {res.statusCode = 404; res.end();}
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  let browser;
  try {
    browser = await chromium.launch({headless: true, channel: 'msedge'});
    const page = await browser.newPage({viewport: {width: 1600, height: 1000}});
    const errors = [], cspErrors = [], remoteRequests = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', message => {if (message.type() === 'error') cspErrors.push(message.text());});
    const origin = `http://127.0.0.1:${server.address().port}`;
    page.on('request', request => {if (!request.url().startsWith(origin)) remoteRequests.push(request.url());});
    await page.goto(origin + '/panel.html');
    await page.waitForSelector('.track-row');
    check('four tracks and expected order', JSON.stringify(await page.locator('.track-row .track-label strong').allTextContents()) === JSON.stringify(['Baixo', 'Bumbo', 'Caixa', 'Chimbal']));
    check('375 original events accessible in catalog', await page.locator('.catalog-event').count() === 375);
    check('initial window 1–4', (await page.locator('#range').textContent()).includes('1–4'));
    const snap = async name => {
      await page.screenshot({path: path.join(output, name), fullPage: true});
      report.screenshots.push(name);
    };
    await snap('compassos_01_04.png');
    const alignment = async () => page.evaluate(() => {
      const timeline = document.querySelector('.timeline');
      const left = Number(timeline.dataset.windowStart), scale = Number(timeline.dataset.scale);
      const canvases = [...document.querySelectorAll('.track-canvas')];
      const origins = canvases.map(canvas => canvas.getBoundingClientRect().left);
      const originOK = origins.every(x => Math.abs(x - origins[0]) < 0.1);
      const events = [...document.querySelectorAll('.musical-event')];
      const errors = events.map(button => Math.abs(parseFloat(button.style.left) - (Math.max(Number(button.dataset.start), left) - left) * scale));
      return {originOK, maxError: Math.max(0, ...errors), tested: events.length};
    });
    const beforeZoom = await alignment();
    check('same temporal origin on all tracks', beforeZoom.originOK);
    check('event x coordinates equal canonical time on all tracks', beforeZoom.maxError < 0.01);
    const scaleBefore = await page.locator('.timeline').getAttribute('data-scale');
    await page.getByRole('button', {name: 'Aumentar zoom', exact: true}).click();
    const scaleAfter = await page.locator('.timeline').getAttribute('data-scale');
    check('shared zoom scales all four tracks', Math.abs(Number(scaleAfter) / Number(scaleBefore) - 1.25) < 0.0001 && (await alignment()).maxError < 0.01);
    await page.getByRole('button', {name: 'Diminuir zoom', exact: true}).click();
    const chosen = page.locator('.musical-event').first();
    const chosenKey = await chosen.getAttribute('data-key');
    await chosen.click();
    check('click selects exact event identity', JSON.stringify(JSON.parse(await page.locator('#event-text').textContent()).event_id) === JSON.stringify(JSON.parse(chosenKey)[2]));
    await page.locator('#event-evidence summary').click();
    await snap('evento_e_evidencias.png');
    await page.locator('#go-bar').fill('19');
    await page.getByRole('button', {name: 'Ir', exact: true}).click();
    check('end window 19–22', (await page.locator('#range').textContent()).includes('19–22'));
    check('last partial bar retained', (await page.locator('.ruler-canvas').textContent()).includes('parcial'));
    const endAlignment = await alignment();
    check('alignment retained on final four bars', endAlignment.originOK && endAlignment.maxError < 0.01);
    await snap('compassos_19_22.png');
    await page.locator('#go-bar').fill('0');
    await page.getByRole('button', {name: 'Ir', exact: true}).click();
    check('invalid navigation rejected without changing window', (await page.locator('#navigation-message').textContent()).includes('entre 1 e 22') && (await page.locator('#range').textContent()).includes('19–22'));
    // Exercise all 375 catalog selections and compare complete source objects.
    const exhaustive = await page.evaluate(() => {
      const data = JSON.parse(document.getElementById('workspace-data').textContent);
      const expected = new Map(data.tracks.flatMap(t => t.events.map(e => [JSON.stringify(e.key), e.source])));
      let checked = 0;
      for (const button of document.querySelectorAll('.catalog-event')) {
        button.click();
        const actual = JSON.parse(document.getElementById('event-text').textContent);
        if (JSON.stringify(actual) !== JSON.stringify(expected.get(button.dataset.key))) return {checked, mismatch: button.dataset.key};
        checked++;
      }
      return {checked, mismatch: null};
    });
    check('all 375 selections preserve exact source fields', exhaustive.checked === 375 && !exhaustive.mismatch);
    await page.locator('.event-browser summary').first().click();
    await page.locator('#catalog-query').fill('BASS-N000');
    check('catalog search finds existing event', await page.locator('.catalog-event').count() === 1);
    await page.locator('.catalog-event').first().click();
    check('catalog selection navigates back to event window', (await page.locator('#range').textContent()).includes('1–4'));
    await page.locator('#event-title').focus();
    await page.locator('#previous').focus();
    await page.locator('#next').focus();
    await page.keyboard.press('Enter');
    check('keyboard navigation works', (await page.locator('#range').textContent()).includes('5–8'));
    await page.setViewportSize({width: 390, height: 844});
    await page.waitForTimeout(180);
    check('mobile page fits viewport', await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await snap('mobile.png');
    check('no audio or editing controls', await page.locator('audio,video,[contenteditable="true"],button[data-action="edit"]').count() === 0);
    if (fixture) {
      await page.setViewportSize({width: 1600, height: 1000});
      await page.goto(origin + '/fixture.html');
      await page.locator('#go-bar').fill('5');
      await page.getByRole('button', {name: 'Ir', exact: true}).click();
      const continuation = page.locator('.musical-event').filter({hasText: 'Lá1'}).first();
      check('sustained note remains visible across window edge', await continuation.count() === 1 && (await continuation.getAttribute('class')).includes('continues-left'));
      await continuation.click();
      check('cross-window event identity preserved', (await page.locator('#event-text').textContent()).includes('FIXTURE-CROSS'));
      check('unknown duration remains point without inferred length', await page.locator('.musical-event[data-unknown-duration="true"]').count() > 0);
      check('hostile source stays text', await page.locator('img').count() === 0 && !(await page.evaluate(() => window.fixtureInjected)));
    }
    check('no browser exceptions', errors.length === 0);
    check('no CSP or console errors', cspErrors.length === 0);
    check('no remote requests', remoteRequests.length === 0);
    report.alignments = {beforeZoom, finalBars: endAlignment};
    report.catalogSelections = exhaustive.checked;
    report.success = true;
    fs.writeFileSync(path.join(output, 'browser_report.json'), JSON.stringify(report, null, 2), {flag: 'wx'});
    console.log(JSON.stringify(report, null, 2));
  } finally {
    if (browser) await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
