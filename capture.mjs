import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';

const [module, executablePath, png] = process.argv.slice(2);
if (!module || !executablePath || !png) {
  throw new Error('Usage: node capture.mjs <Playwright module> <Chromium executable> <PNG output>');
}
const { chromium } = createRequire(import.meta.url)(resolve(module));
const browser = await chromium.launch({ executablePath, headless: true, args: ['--disable-gpu'] });
const url = new URL('./index.html', import.meta.url).href;
const errors = [];
const attempts = [];
async function open(options) {
  const context = await browser.newContext({ offline: true, ...options });
  await context.route(/^https?:\/\//, async route => {
    attempts.push(route.request().url());
    await route.abort();
  });
  const page = await context.newPage();
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', event => {
    if (event.type() === 'error') errors.push(event.text());
  });
  await page.goto(url);
  return page;
}
async function widthOk(page) {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
}

try {
  const desk = await open({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  assert.equal(await desk.locator('#eligible-result').innerText(), '21/21');
  assert.equal(await desk.locator('#hold-result').innerText(), '9/9');
  assert.equal(await desk.locator('#false-result').innerText(), '0');
  assert.equal(await desk.locator('#invoice-line').innerText(), 'Unreadable');
  assert.equal(await desk.locator('#invoice-qty').innerText(), await desk.locator('#po-qty').innerText());
  assert.equal(await desk.locator('#invoice-unit').innerText(), await desk.locator('#po-unit').innerText());
  await widthOk(desk);
  assert.ok(await desk.locator('.image-wrap img').evaluate(img => img.complete && img.naturalWidth > 100));
  const marker = await desk.locator('#scan-marker').boundingBox();
  assert.ok(marker.width > 40 && marker.height > 20);
  assert.match(await desk.locator('#limit-note').innerText(), /0\/6.*6\/6/);
  const summary = await desk.locator('.benchmark').boundingBox();
  assert.ok(summary.y + summary.height <= 900);

  await desk.locator('#show-queue').focus();
  await desk.keyboard.press('Enter');
  assert.equal(await desk.locator('#show-queue').getAttribute('aria-pressed'), 'true');
  assert.equal(await desk.locator('#queue-items article').count(), 30);
  await desk.locator('#queue-filter').selectOption('HOLD');
  assert.equal(await desk.locator('#queue-items article[data-status="HOLD"]').count(), 9);
  await desk.locator('#queue-filter').selectOption('CLEAR');
  assert.equal(await desk.locator('#queue-items article[data-status="CLEAR"]').count(), 21);
  await desk.locator('#show-case').click();
  await desk.evaluate(() => document.activeElement.blur());
  await desk.mouse.move(5, 5);

  const mobile = await open({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  assert.equal(await mobile.locator('#invoice-line').innerText(), 'Unreadable');
  await widthOk(mobile);
  await mobile.locator('#show-queue').tap();
  await mobile.locator('#queue-filter').selectOption('HOLD');
  assert.equal(await mobile.locator('#queue-items article').count(), 9);
  await widthOk(mobile);
  assert.deepEqual(errors, []);
  assert.deepEqual(attempts, []);
  await desk.screenshot({ path: png, animations: 'disabled' });
  const bytes = readFileSync(png);
  assert.deepEqual([bytes.readUInt32BE(16), bytes.readUInt32BE(20)], [2880, 1800]);
  console.log(JSON.stringify({ desktop: '1440x900', mobile: '390x844', png: '2880x1800', clear: 21, hold: 9,
    keyboard: 'tested', touch: 'tested', browserErrors: errors.length, networkRequests: attempts.length }));
} finally {
  await browser.close();
}
