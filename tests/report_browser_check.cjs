// Standalone report regression check. Usage: node tests/report_browser_check.cjs REPORT_HTML [ARTIFACT_DIRECTORY]
const assert = require('node:assert/strict');
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const { chromium } = require('../frontend/node_modules/playwright');

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 720 }, offline: true });
    const page = await context.newPage();
    const errors = [];
    const requests = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => { if (/^https?:/.test(request.url())) requests.push(request.url()); });
    await page.goto(pathToFileURL(path.resolve(process.argv[2])).href);
    await page.waitForFunction(() => [...document.querySelectorAll('.report-echart')].every(node => echarts.getInstanceByDom(node)));
    const state = () => page.evaluate(() => [...document.querySelectorAll('.report-echart')].map(node => {
      const chart = echarts.getInstanceByDom(node);
      const option = chart.getOption();
      return { id: chart.id, data: option.series[0].data, max: option.xAxis[0].max, color: option.series[0].lineStyle.color, zoom: option.dataZoom.map(item => [item.start, item.end]) };
    }));
    const initial = await state();
    assert(initial.length >= 2, 'Fixture needs two metric tracks');
    const emptyTracks = page.locator('.track .empty-chart');
    const emptyTrackCount = await emptyTracks.count();
    assert(emptyTrackCount > 0, 'Fixture must also cover metrics without samples');
    for (const empty of await emptyTracks.all()) {
      assert(await empty.isVisible(), 'Missing-data message must remain visible on screen');
      assert.equal((await empty.textContent()).trim(), '本次采集没有可用数据');
    }
    assert(initial.every(chart => chart.max === 190), 'Ended session must stop at 190 seconds, even with a late sample');
    const first = page.locator('.report-echart').first();
    const bounds = await first.boundingBox();
    await page.mouse.move(bounds.x + bounds.width / 2, bounds.y + 80);
    const scrollBefore = await page.evaluate(() => window.scrollY);
    await page.mouse.wheel(0, 200);
    await page.waitForFunction(before => window.scrollY > before, scrollBefore);
    assert.deepEqual(await state(), initial, 'Ordinary wheel must scroll the page without changing charts');
    await first.hover();
    await page.keyboard.down('Alt');
    await page.mouse.wheel(0, -200);
    await page.keyboard.up('Alt');
    await page.waitForFunction(() => echarts.getInstanceByDom(document.querySelector('.report-echart')).getOption().dataZoom[0].start > 0);
    await page.waitForTimeout(160); // datazoom label debounce
    const zoomed = await state();
    assert(zoomed[0].zoom[0][0] > 0 && zoomed[0].zoom[0][1] < 100, 'Hovered chart must zoom');
    assert.deepEqual(zoomed.slice(1), initial.slice(1), 'Wheel must not change other charts');
    for (const [palette, color] of [['white', '#7861a8'], ['ivory', '#826299'], ['sage', '#7e66a4'], ['mist', '#7a61a4'], ['graphite', '#c6b6eb']]) {
      await page.getByLabel('外观').selectOption(palette);
      const next = await state();
      assert.equal(next[0].color, color);
      assert.deepEqual(next.map(item => [item.id, item.data, item.zoom]), zoomed.map(item => [item.id, item.data, item.zoom]));
    }
    await page.reload();
    assert.equal(await page.getByLabel('外观').inputValue(), 'graphite');
    await page.getByLabel('外观').selectOption('system');
    for (const [colorScheme, palette] of [['dark', 'graphite'], ['light', 'ivory']]) {
      await page.emulateMedia({ colorScheme });
      await page.waitForFunction(value => document.documentElement.dataset.palette === value, palette);
    }
    await page.getByLabel('外观').selectOption('graphite');
    for (const width of [1280, 1024, 768, 390, 320]) {
      await page.setViewportSize({ width, height: 1000 });
      await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), `Screen report must fit ${width}px viewport`);
    }
    if (process.argv[3]) await page.screenshot({ path: path.join(process.argv[3], 'mobile.png'), fullPage: true });
    await page.setViewportSize({ width: 1280, height: 1000 });
    if (process.argv[3]) await page.screenshot({ path: path.join(process.argv[3], 'graphite.png'), fullPage: true });
    await page.locator('#report-events').evaluate(node => { node.open = false; });
    const beforePrintState = await state();
    // page.pdf invokes native beforeprint/afterprint without first resizing the screen viewport.
    for (const format of ['A4', 'Letter']) {
      await page.pdf({ ...(process.argv[3] ? { path: path.join(process.argv[3], `${format.toLowerCase()}.pdf`) } : {}), format, printBackground: true });
      assert.equal(await page.getByLabel('外观').inputValue(), 'graphite');
      assert(!(await page.locator('#report-events').evaluate(node => node.open)));
      assert.deepEqual(await state(), beforePrintState, 'Printing must preserve screen chart state');
    }
    // Model each paper's printable content area and check the actual vector viewport, not clipping.
    await page.emulateMedia({ media: 'print' });
    for (const width of [703, 725]) {
      await page.setViewportSize({ width, height: 1000 });
      const printBounds = await page.evaluate(() => [...document.querySelectorAll('.track')].map(track => {
        const empty = track.querySelector('.empty-chart');
        if (empty) {
          const rect = empty.getBoundingClientRect();
          const style = getComputedStyle(empty);
          return { kind: 'empty', text: empty.textContent.trim(), visible: rect.width > 0 && rect.height > 0 && style.visibility !== 'hidden' && style.display !== 'none' };
        }
        const svg = [...track.querySelectorAll('svg')].find(node => node.getBoundingClientRect().width > 0);
        if (!svg) return null;
        const rect = svg.getBoundingClientRect();
        const plot = track.querySelector('.track-plot').getBoundingClientRect();
        return { kind: 'chart', width: rect.width, left: rect.left, right: rect.right, plotLeft: plot.left, plotRight: plot.right, viewBox: svg.getAttribute('viewBox'), text: svg.textContent };
      }));
      assert(printBounds.every(Boolean), 'Each metric must remain visible when printed');
      assert.equal(printBounds.filter(bounds => bounds.kind === 'chart').length, initial.length, 'Every populated metric must retain its print chart');
      assert.equal(printBounds.filter(bounds => bounds.kind === 'empty').length, emptyTrackCount);
      for (const bounds of printBounds) {
        if (bounds.kind === 'empty') {
          assert(bounds.visible, 'Missing-data message must remain visible when printed');
          assert.equal(bounds.text, '本次采集没有可用数据');
          continue;
        }
        assert(bounds.width > 350 && bounds.left >= bounds.plotLeft && bounds.right <= bounds.plotRight + 0.5, 'Whole SVG must fit within its printed track');
        assert(bounds.viewBox, 'Responsive print SVG requires a complete viewBox');
        assert(bounds.text.includes('3分10秒'), 'Print chart must include the actual session endpoint');
      }
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Paper content must not overflow');
    }
    await page.emulateMedia({ media: 'screen' });
    await page.setViewportSize({ width: 1280, height: 1000 });
    await page.evaluate(() => {
      window.printChecks = [];
      window.print = () => window.printChecks.push({ fonts: document.fonts.status, charts: document.querySelectorAll('.report-print-chart svg').length });
    });
    await page.getByRole('button', { name: '打印报告' }).click();
    await page.waitForFunction(() => window.printChecks.length === 1);
    assert.deepEqual(await page.evaluate(() => window.printChecks[0]), { fonts: 'loaded', charts: initial.length });
    await page.addInitScript(() => {
      window.printChecks = [];
      window.print = () => window.printChecks.push({ fonts: document.fonts.status, charts: document.querySelectorAll('.report-print-chart svg').length });
    });
    await page.goto(`${pathToFileURL(path.resolve(process.argv[2])).href}?print=1`);
    await page.waitForFunction(() => window.printChecks.length === 1);
    assert.deepEqual(await page.evaluate(() => window.printChecks[0]), { fonts: 'loaded', charts: initial.length });
    assert.deepEqual(errors, []);
    assert.deepEqual(requests, []);
    console.log('PASS: exact ended domain; wheel isolation; offline charts; all palettes/system/persistence; five screen widths; native A4/Letter PDF; responsive vectors; print button and auto-print readiness.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
