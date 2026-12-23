'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');

const root = path.join(__dirname, '..');
const read = (name) => fs.readFileSync(path.join(root, name), 'utf8');
const manifest = JSON.parse(read('manifest.json'));

test('asks for storage and Google News, nothing else', () => {
  assert.equal(manifest.manifest_version, 3);
  assert.deepEqual(manifest.permissions, ['storage']);
  assert.deepEqual(manifest.content_scripts.map((script) => script.matches), [['https://news.google.com/*']]);
  for (const key of ['host_permissions', 'optional_permissions', 'optional_host_permissions', 'background', 'web_accessible_resources', 'externally_connectable']) {
    assert.equal(key in manifest, false, key);
  }
});

test('names only files that exist, detector first', () => {
  const [script] = manifest.content_scripts;
  assert.deepEqual(script.js, ['detector.js', 'content.js']);
  for (const name of [...script.js, ...script.css, manifest.options_ui.page]) assert.ok(fs.existsSync(path.join(root, name)), name);
});

test('the shipped code has no network call and no HTML injection', () => {
  for (const name of ['detector.js', 'content.js', 'options.js', 'options.html']) {
    assert.doesNotMatch(
      read(name),
      /\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon|importScripts|eval|Function)\s*\(|innerHTML|outerHTML|insertAdjacentHTML|document\.write|https?:\/\//,
      name
    );
  }
});
