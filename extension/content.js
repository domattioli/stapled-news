/**
 * Marks or hides flagged headlines on Google News.
 *
 * Every pass compares the page with the wanted state, so it is safe to repeat:
 * a pass after our own changes finds nothing to do. Google News reuses nodes
 * for new headlines; a pass then also removes marks that no longer apply.
 */
(function () {
  'use strict';

  const { detect } = globalThis.stapledDetector;
  const MODES = ['flag', 'hide', 'off'];
  const HIDDEN = 'data-stapled-hidden';
  const BADGE = 'stapled-badge';
  const MIN_LENGTH = 15; // shorter link texts are menus and source names
  const SCAN_DELAY_MS = 100;

  let mode = 'flag';
  let timer = null;
  const verdicts = new Map();

  function verdict(text) {
    if (!verdicts.has(text)) {
      if (verdicts.size > 5000) verdicts.clear();
      verdicts.set(text, detect(text));
    }
    return verdicts.get(text);
  }

  /** Article links, found by their address: class names on the site are generated. */
  function headlineLinks(scope) {
    return [...scope.querySelectorAll('a[href]')].filter(
      (link) => /^\/(?:read|articles)\//.test(link.pathname) && link.textContent.trim().length >= MIN_LENGTH
    );
  }

  /** The card around a link, unless the card also holds other headlines. */
  function hideTarget(link) {
    const card = link.closest('article');
    if (!card) return link;
    const headlines = new Set(headlineLinks(card).map((other) => other.textContent.trim()));
    return headlines.size === 1 ? card : link;
  }

  function createBadge() {
    const badge = document.createElement('span');
    badge.className = BADGE;
    return badge;
  }

  function apply() {
    const hidden = new Set();
    const badges = new Set();
    for (const link of mode === 'off' ? [] : headlineLinks(document)) {
      const { flag, reasons } = verdict(link.textContent.trim());
      if (!flag) continue;
      if (mode === 'hide') {
        hidden.add(hideTarget(link));
        continue;
      }
      let badge = link.nextElementSibling;
      if (!badge || !badge.classList.contains(BADGE)) {
        badge = createBadge();
        link.after(badge);
      }
      const label = [...new Set(reasons.map((reason) => reason.split(':')[0]))].join(' + ');
      if (badge.textContent !== label) badge.textContent = label;
      if (badge.title !== reasons.join(', ')) badge.title = reasons.join(', ');
      badges.add(badge);
    }
    for (const element of document.querySelectorAll(`[${HIDDEN}]`)) {
      if (!hidden.has(element)) element.removeAttribute(HIDDEN);
    }
    for (const element of hidden) {
      if (!element.hasAttribute(HIDDEN)) element.setAttribute(HIDDEN, '');
    }
    for (const badge of document.querySelectorAll(`.${BADGE}`)) {
      if (!badges.has(badge)) badge.remove();
    }
  }

  function schedule() {
    if (timer !== null) return;
    timer = setTimeout(() => {
      timer = null;
      apply();
    }, SCAN_DELAY_MS);
  }

  function setMode(value) {
    mode = MODES.includes(value) ? value : 'flag';
    apply();
  }

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === 'sync' && changes.mode) setMode(changes.mode.newValue);
  });
  chrome.storage.sync.get({ mode: 'flag' }).then(
    (stored) => setMode(stored.mode),
    () => setMode('flag')
  );
  new MutationObserver(schedule).observe(document.documentElement, {
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ['href'],
    subtree: true,
  });
})();
