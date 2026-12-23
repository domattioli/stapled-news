'use strict';

/**
 * Loads the unpacked extension into Chromium. Requests to news.google.com are
 * answered with fixture.html; nothing leaves the machine.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const test = require('node:test');

let chromium = null;
try {
  ({ chromium } = require('playwright'));
} catch {
  // Not installed (for example in CI): the browser tests are skipped, visibly.
}

const extension = path.join(__dirname, '..');
const fixture = fs.readFileSync(path.join(__dirname, 'fixture.html'), 'utf8');

test('in Chromium', { skip: chromium ? false : 'playwright is not installed' }, async (t) => {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'stapled-extension-'));
  const context = await chromium.launchPersistentContext(profile, {
    channel: 'chromium',
    args: [
      `--disable-extensions-except=${extension}`,
      `--load-extension=${extension}`,
      '--no-proxy-server',
      '--host-resolver-rules=MAP * ~NOTFOUND',
    ],
  });
  t.after(async () => {
    await context.close();
    fs.rmSync(profile, { recursive: true, force: true });
  });
  await context.route('https://**/*', (route) => route.fulfill({ contentType: 'text/html', body: fixture }));

  const page = await context.newPage();
  await page.goto('https://news.google.com/home');
  await page.waitForSelector('.stapled-badge');

  const badges = () => page.$$eval('.stapled-badge', (all) => all.map((b) => [b.previousElementSibling.getAttribute('href'), b.textContent]));
  const hidden = () => page.$$eval('[data-stapled-hidden]', (all) => all.map((e) => e.id));
  const settled = () => page.waitForTimeout(300);

  const extensionPage = await context.newPage();
  await extensionPage.goto('chrome://extensions');
  const id = await extensionPage.evaluate(async () => (await chrome.developerPrivate.getExtensionsInfo())[0].id);
  await extensionPage.goto(`chrome-extension://${id}/options.html`);

  await t.test('marks flagged headlines by default and leaves the rest alone', async () => {
    assert.deepEqual(await badges(), [
      ['./read/2', 'clickbait'],
      ['./articles/4', 'subjective'],
      ['./read/5', 'clickbait'],
      ['./read/6', 'clickbait'],
    ]);
    assert.deepEqual(await hidden(), []);
    assert.equal(await extensionPage.isChecked('input[value=flag]'), true);
  });

  await t.test('never turns headline text into HTML', async () => {
    assert.equal(await page.$$eval('img', (all) => all.length), 0);
    assert.equal(await page.evaluate(() => window.pwned), undefined);
    assert.doesNotMatch(await page.$eval('#hostile .stapled-badge', (b) => b.title), /img/);
  });

  await t.test('marks headlines that load later, once', async () => {
    await page.evaluate(() => {
      const card = document.createElement('article');
      card.id = 'late';
      const link = document.createElement('a');
      link.href = './read/7';
      link.textContent = '5 takeaways from the Senate debate';
      card.append(link);
      document.querySelector('main').append(card);
    });
    await page.waitForSelector('#late .stapled-badge');
    await settled();
    assert.equal((await badges()).length, 5);
  });

  await t.test('updates the mark when the page reuses a card for another headline', async () => {
    await page.$eval('#late a', (link) => { link.textContent = 'Senate confirms two judges on Tuesday'; });
    await page.waitForSelector('#late .stapled-badge', { state: 'detached' });
    await page.$eval('#late a', (link) => { link.firstChild.data = 'Here is why the Senate confirmed two judges'; });
    await page.waitForSelector('#late .stapled-badge');
  });

  await t.test('does not keep working on a page that does not change', async () => {
    const changes = await page.evaluate(() => new Promise((resolve) => {
      let count = 0;
      new MutationObserver((list) => { count += list.length; }).observe(document, { childList: true, subtree: true, attributes: true, characterData: true });
      setTimeout(() => resolve(count), 600);
    }));
    assert.equal(changes, 0);
  });

  await t.test('hide: removes the card, but only the link in a card with other headlines', async () => {
    await extensionPage.check('input[value=hide]');
    await page.waitForSelector('[data-stapled-hidden]', { state: 'attached' });
    assert.deepEqual((await hidden()).sort(), ['bait', 'bare', 'follow', 'hostile', 'late']);
    assert.deepEqual(await badges(), []);
    assert.equal(await page.isVisible('#lead'), true);
    assert.equal(await page.isVisible('#plain'), true);
    assert.equal(await page.isVisible('#bait'), false);
  });

  await t.test('hide: shows a card again when it gets a plain headline', async () => {
    await page.$eval('#late a', (link) => { link.textContent = 'Senate confirms two judges on Tuesday'; });
    await page.waitForSelector('#late', { state: 'visible' });
  });

  await t.test('off: restores the page', async () => {
    await extensionPage.check('input[value=off]');
    await page.waitForSelector('#bait', { state: 'visible' });
    assert.deepEqual([await badges(), await hidden()], [[], []]);
  });

  await t.test('keeps the choice for the next page load', async () => {
    await extensionPage.check('input[value=hide]');
    await page.reload();
    await page.waitForSelector('#bait', { state: 'hidden' });
    await extensionPage.reload();
    assert.equal(await extensionPage.isChecked('input[value=hide]'), true);
  });

  await t.test('does not run on other sites', async () => {
    const other = await context.newPage();
    await other.goto('https://news.example.com/');
    await other.waitForTimeout(500);
    assert.equal(await other.$('.stapled-badge, [data-stapled-hidden]'), null);
  });
});
