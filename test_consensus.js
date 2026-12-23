// Regression check for docs/consensus.html against its data bundle.
//
//   node test_consensus.js [page.html] [bundle.json]
//
// Runs the page's own script on a small DOM, then compares what a reader would
// see with the bundle: every section rendered, every number and gate verdict in
// the text follows from the data. Exits 1 and lists each problem otherwise.
'use strict';
const fs = require('fs');

const PAGE = process.argv[2] || 'docs/consensus.html';
const BUNDLE = process.argv[3] || 'docs/data/consensus_us.json';

// === Minimal DOM ===

const VOID = new Set(['br', 'hr', 'img', 'input', 'link', 'meta']);
const RAW = new Set(['script', 'style', 'textarea', 'title']);
const NAMED = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'", nbsp: '\u00a0' };

const decode = (s) => s.replace(/&(#x[0-9a-f]+|#\d+|\w+);/gi, (whole, e) => {
    if (e[0] !== '#') return e in NAMED ? NAMED[e] : whole;
    return String.fromCodePoint(/^#x/i.test(e) ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10));
});

class Text {
    constructor(text) { this.text = String(text); }
    get textContent() { return this.text; }
}

class Element {
    constructor(tag, attrs = {}) {
        this.tag = tag;
        this.attrs = attrs;
        this.style = {};
        this.childNodes = [];
        this.classList = { add: (c) => { this.className = `${this.className} ${c}`.trim(); } };
    }
    get id() { return this.attrs.id || ''; }
    get className() { return this.attrs.class || ''; }
    set className(v) { this.attrs.class = v; }
    get textContent() { return this.childNodes.map((n) => n.textContent).join(''); }
    set textContent(v) { this.childNodes = [new Text(v)]; }
    set innerHTML(v) {
        this.childNodes = RAW.has(this.tag) ? [new Text(decode(String(v)))] : parse(String(v));
    }
    get value() { return this.textContent; }
    appendChild(node) { this.childNodes.push(node); return node; }
    *walk() {
        for (const n of this.childNodes) {
            if (n instanceof Element) { yield n; yield* n.walk(); }
        }
    }
    all(test) { return [...this.walk()].filter(test); }
    byClass(c) { return this.all((n) => n.className.split(/\s+/).includes(c)); }
    // Text a reader sees: no script or style, whitespace collapsed.
    get visibleText() {
        const read = (n) => n instanceof Text ? n.text
            : n.tag === 'script' || n.tag === 'style' ? '' : n.childNodes.map(read).join('');
        return read(this).replace(/\s+/g, ' ').trim();
    }
}

function parse(html) {
    const root = new Element('#root');
    const stack = [root];
    const token = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-z][\w-]*)\s*>|<([a-z][\w-]*)((?:\s+[^\s=>\/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?)*)\s*\/?>/gi;
    let at = 0;
    const text = (s) => { if (s) stack[stack.length - 1].appendChild(new Text(decode(s))); };
    for (let m; (m = token.exec(html));) {
        text(html.slice(at, m.index));
        at = token.lastIndex;
        if (m[1]) {
            const open = stack.map((e) => e.tag).lastIndexOf(m[1].toLowerCase());
            if (open > 0) stack.length = open;
        } else if (m[2]) {
            const attrs = {};
            for (const a of m[3].matchAll(/([^\s=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|(\S+)))?/g)) {
                attrs[a[1].toLowerCase()] = decode(a[2] ?? a[3] ?? a[4] ?? '');
            }
            const el = new Element(m[2].toLowerCase(), attrs);
            stack[stack.length - 1].appendChild(el);
            if (RAW.has(el.tag)) {
                const end = html.toLowerCase().indexOf(`</${el.tag}`, at);
                const raw = html.slice(at, end < 0 ? html.length : end);
                el.appendChild(new Text(el.tag === 'script' || el.tag === 'style' ? raw : decode(raw)));
                at = token.lastIndex = end < 0 ? html.length : html.indexOf('>', end) + 1;
            } else if (!VOID.has(el.tag)) {
                stack.push(el);
            }
        }
    }
    text(html.slice(at));
    return root.childNodes;
}

// === Run the page ===

// bundle: parsed object, or an Error the fetch should end in.
async function render(html, bundle) {
    const page = new Element('#document');
    page.innerHTML = html;
    const out = { page, charts: {}, errors: [], missingIds: new Set() };
    const find = (id) => page.all((n) => n.id === id)[0] || null;
    out.find = find;

    const document = {
        getElementById: (id) => {
            const el = find(id);
            if (!el) out.missingIds.add(id);
            return el;
        },
        createElement: (tag) => new Element(tag),
        createTextNode: (t) => new Text(t)
    };
    const resize = [];
    const window = { addEventListener: (type, fn) => { if (type === 'resize') resize.push(fn); } };
    const Plotly = {
        newPlot: (id, traces, layout) => {
            if (!find(id)) out.missingIds.add(id);
            out.charts[id] = { traces, layout };
        },
        Plots: { resize: (id) => { if (!out.charts[id]) out.errors.push(`resize of a chart never drawn: ${id}`); } }
    };
    // Only the bundle's real address answers, relative to the page as published.
    const fetch = (url) => bundle instanceof Error || String(url).split('?')[0] !== 'data/consensus_us.json'
        ? Promise.resolve({ ok: false, status: 404 })
        : Promise.resolve({ ok: true, json: () => Promise.resolve(structuredClone(bundle)) });
    const console_ = { ...console, error: (...a) => out.errors.push(a.map((x) => (x && x.message) || String(x)).join(' ')) };

    const inline = page.all((n) => n.tag === 'script' && !('src' in n.attrs));
    if (inline.length === 0) out.errors.push('page has no inline script');
    for (const script of inline) {
        try {
            new Function('document', 'window', 'Plotly', 'fetch', 'console', script.textContent)(
                document, window, Plotly, fetch, console_);
        } catch (e) {
            out.errors.push(`script failed: ${e.message}`);
        }
    }
    await new Promise((done) => setTimeout(done, 20));
    resize.forEach((fn) => fn());
    return out;
}

// === Checks ===

const problems = [];
let scenario = '';
let nChecks = 0;
function check(ok, message) {
    nChecks += 1;
    if (!ok) problems.push(`[${scenario}] ${message}`);
}

const SECTIONS = ['sec-motivation', 'sec-overview', 'sec-method', 'sec-take', 'sec-ranking', 'sec-panel',
    'sec-direction', 'sec-explorer', 'sec-regional', 'sec-validation', 'sec-future'];

function checkRendered(r, b) {
    const textOf = (id) => {
        const el = r.find(id);
        check(el, `no element with id "${id}"`);
        return el ? el.visibleText : '';
    };
    const includes = (id, want) => {
        const got = textOf(id);
        check(got.includes(want), `#${id} should say "${want}", says "${got.slice(0, 200)}"`);
    };
    const is = (id, want) => {
        const got = textOf(id);
        check(got === String(want), `#${id} should be "${want}", is "${got.slice(0, 200)}"`);
    };

    // Nothing failed and nothing was skipped.
    r.errors.forEach((e) => check(false, `error logged: ${e}`));
    r.missingIds.forEach((id) => check(false, `script writes to #${id}, which is not on the page`));
    const ids = r.page.all((n) => n.id).map((n) => n.id);
    check(new Set(ids).size === ids.length, `duplicate ids: ${ids.filter((x, i) => ids.indexOf(x) !== i)}`);
    r.page.all((n) => n.id && n.visibleText === '—')
        .forEach((n) => check(false, `#${n.id} still shows its placeholder`));
    const visible = r.page.visibleText;
    const junk = visible.match(/\b(undefined|NaN|null|Infinity)\b|\[object|&#?\w+;/);
    check(!junk, `page text contains "${junk && junk[0]}"`);

    // Every section is there, has a body, and is linked exactly once.
    const links = r.page.byClass('toc')[0]?.all((n) => n.tag === 'a').map((a) => a.attrs.href) || [];
    check(new Set(links).size === links.length, 'table of contents links a section twice');
    for (const id of SECTIONS) {
        check(textOf(id).length > 100, `#${id} is empty`);
        check(links.includes(`#${id}`), `table of contents does not link #${id}`);
    }

    // Charts drawn, from finite numbers.
    const charts = { 'hero-swarm': b.ranking, 'us-ranking': b.ranking_display, 'lean-axis-plot': b.consensus_lean.per_event,
        'us-weekly': Object.values(b.weekly_display), 'regional-impact-plot': [1, 2] };
    for (const [id, rows] of Object.entries(charts)) {
        const chart = r.charts[id];
        check(chart, `chart #${id} was not drawn`);
        if (!chart) continue;
        const points = chart.traces.flatMap((t) => [...t.x, ...t.y]);
        check(points.length >= rows.length, `chart #${id} has ${points.length} values for ${rows.length} rows`);
        check(points.every((v) => typeof v === 'string' ? v : Number.isFinite(v)), `chart #${id} plots a non-number`);
    }

    const weekly = r.charts['us-weekly'];
    const weeks = [...new Set((weekly?.traces || []).flatMap((t) => t.x))];
    check(weekly?.layout.xaxis.categoryorder === 'category ascending' || weeks.every((w, i) => !i || weeks[i - 1] < w),
        `weekly chart shows the weeks in the order ${weeks.join(', ')}`);
    for (const s of r.charts['lean-axis-plot']?.layout.shapes || []) {
        check(s.layer === 'below', `a ${s.type} covers the dots of the direction chart, the mean among them`);
    }

    // Overview and ranking.
    const n = (x) => x.toLocaleString();
    is('stat-articles', n(b.corpus.n_articles));
    is('stat-outlets', n(b.ranking.length));
    is('tldr-outlets-ranking', n(b.ranking.length));
    is('stat-events', n(b.corpus.n_events));
    is('header-date-range', `${b.corpus.since} to ${b.corpus.until}`);
    is('top-outlet-text', b.ranking[0].outlet);
    is('bottom-outlet-text', b.ranking[b.ranking.length - 1].outlet);
    check(r.find('syndication-list')?.childNodes.filter((c) => c instanceof Element).length
        === b.syndication.top_syndicated.length, 'syndication list does not show every entry');

    // Panel: the three means, the largest gap, and which intervals overlap.
    const camps = ['left', 'center', 'right'].map((c) => b.lean_breakdown.groups[c]);
    const means = camps.map((g) => g.mean_distance.toFixed(3));
    is('panel-means-text', means.join(' vs. '));
    const values = camps.map((g) => g.mean_distance);
    is('panel-gap-text', (Math.max(...values) - Math.min(...values)).toFixed(3));
    const overlap = (i, j) => camps[i].ci_low <= camps[j].ci_high && camps[j].ci_low <= camps[i].ci_high;
    const pairs = [[0, 1, 'left and center'], [1, 2, 'center and right'], [0, 2, 'left and right']];
    const apart = pairs.filter(([i, j]) => !overlap(i, j)).map((p) => p[2]);
    const gapText = textOf('panel-gap-verdict');
    if (apart.length === 0) check(/^All three .*overlap/.test(gapText), `panel verdict "${gapText}": every interval overlaps`);
    else if (apart.length === 3) check(/^No two .*overlap/.test(gapText), `panel verdict "${gapText}": no interval overlaps`);
    else {
        const [, no = '', yes = ''] = gapText.match(/do not overlap for (.*); they do overlap for (.*)\./) || [];
        pairs.forEach(([, , label]) => check((apart.includes(label) ? no : yes).includes(label),
            `panel verdict "${gapText}" is wrong about ${label}`));
    }
    includes('lean-prose', gapText);
    const byCategory = b.panel_spectrum.by_category;
    is('panel-left-of-center-text', Math.round((byCategory.left.weighted_share + byCategory['lean-left'].weighted_share) * 100));

    // Direction: the verdict follows from the interval.
    const lean = b.consensus_lean;
    is('mean-position-text', lean.mean_position.toFixed(2));
    is('n-events-lean-text', lean.n_events_scored);
    const side = lean.ci_high < 0.5 ? 'left' : lean.ci_low > 0.5 ? 'right' : null;
    includes('direction-title', side ? `Sits ${side[0].toUpperCase()}${side.slice(1)} of the Midpoint` : 'Near the Midpoint');
    includes('direction-verdict', side ? `${side}ward tilt remains` : 'spans the 0.5 midpoint');

    // Explorer: outlet counts, headline text, and colours that agree with the data.
    const cards = r.page.byClass('explorer-card');
    const events = b.events_detail.slice(0, 6);
    check(cards.length === events.length, `explorer shows ${cards.length} of ${events.length} stories`);
    cards.forEach((card, i) => {
        const e = events[i];
        const kicker = card.byClass('card-kicker')[0].visibleText;
        check(kicker.includes(`${e.n_outlets} OUTLETS`) && kicker.includes(`${e.members.length} SHOWN`),
            `story ${e.event_id} has ${e.n_outlets} outlets, ${e.members.length} shown; card says "${kicker}"`);
        const words = card.byClass('token');
        const tokens = e.members.slice().sort((x, y) => x.distance - y.distance).flatMap((m) => m.tokens);
        check(words.length === tokens.length, `story ${e.event_id} shows ${words.length} of ${tokens.length} words`);
        words.forEach((w, k) => {
            const t = tokens[k];
            if (!t || t.weight < 0.01 || Math.abs(t.alignment - 0.5) < 0.01) return;
            const hue = t.alignment < 0.5 ? 'rgba(252' : 'rgba(109';
            check((w.style.backgroundColor || '').startsWith(hue),
                `word "${t.token}" (alignment ${t.alignment}) has colour ${w.style.backgroundColor}`);
        });
    });

    // Unrated outlets.
    const reg = b.regional_impact;
    includes('regional-title', `${Math.round(reg.pct_unrated)}%`);
    includes('regional-title', reg.mean_drift_unrated < reg.mean_drift_rated ? 'Closer to' : 'Farther from');
    is('regional-unrated-count', reg.n_unrated_outlets);

    // Gates: heading, sentence and pill agree with the recorded verdicts, and no
    // other sentence on the page contradicts them.
    const v1 = b.validation.v1_planted;
    const v2 = b.validation.v2_split_half;
    check(v2.gate_pass === (v2.rho >= 0.6 && v2.n_outlets >= 9),
        `bundle records V2 ${v2.gate_pass ? 'pass' : 'fail'} at rho ${v2.rho} across ${v2.n_outlets} outlets`);
    includes('validation-title', ['Neither', 'One of Two', 'Both'][Number(v1.gate_pass) + Number(v2.gate_pass)]);
    includes('validation-v1-verdict', v1.gate_pass ? 'passes' : 'fails');
    includes('validation-v2-verdict', v2.gate_pass ? 'passes' : 'fails');
    includes('validation-v2-verdict', `${v2.rho.toFixed(3)} across ${v2.n_outlets} outlets`);
    const pills = r.page.byClass('validation-pill').map((p) => /Pass/.test(p.visibleText));
    check(JSON.stringify(pills) === JSON.stringify([v1.gate_pass, v2.gate_pass]), `gate pills show ${pills}`);
    if (!(v1.gate_pass && v2.gate_pass)) check(!/both validation gates pass/i.test(visible), 'page says both gates pass');
    if (!v2.gate_pass) {
        const claim = visible.match(/(V2|split-half)[^.:;]*\bpass(es|ed)\b[^.]*/i);
        check(!claim, `page claims V2 passes: "${claim && claim[0].trim()}"`);
    }
}

// Headings and sentences that are written into the page. If a refresh makes one
// of them false, this goes red and the sentence has to change.
function checkFixedClaims(r, b) {
    const text = r.page.visibleText;
    const says = (claim, holds, why) => check(!text.includes(claim) || holds, `page says "${claim}", but ${why}`);

    const means = Object.values(b.lean_breakdown.groups).map((g) => g.mean_distance);
    const gap = Math.max(...means) - Math.min(...means);
    for (const claim of ['Political Lean Barely Predicts', 'Drift Nearly the Same Distance', 'Too small to use as a lean signal',
        'differ only slightly in mean drift']) {
        says(claim, gap < 0.02, `the camps differ by ${gap.toFixed(3)}`);
    }

    // Spearman correlation of the five-point lean with distance, at the 5% level.
    const lean5 = ['left', 'lean-left', 'center', 'lean-right', 'right'];
    const rated = b.ranking.filter((o) => lean5.includes(o.lean5));
    const rank = (v) => v.map((x) => v.filter((y) => y < x).length + v.filter((y) => y === x).length / 2);
    const [x, y] = [rank(rated.map((o) => lean5.indexOf(o.lean5))), rank(rated.map((o) => o.mean_distance))];
    const avg = (v) => v.reduce((s, q) => s + q, 0) / v.length;
    const cov = (u, v) => avg(u.map((q, i) => (q - avg(u)) * (v[i] - avg(v))));
    const rho = cov(x, y) / Math.sqrt(cov(x, x) * cov(y, y));
    const significant = Math.abs(rho) * Math.sqrt(rated.length - 1) > 1.96;
    for (const claim of ['Lean does not correlate with distance', 'Does Not Track Political Lean']) {
        says(claim, !significant, `Spearman rho is ${rho.toFixed(2)} over ${rated.length} rated outlets`);
    }

    const median = (v) => v.slice().sort((p, q) => p - q)[Math.floor(v.length / 2)];
    const ends = [b.ranking.slice(0, 20), b.ranking.slice(-20)].map((o) => median(o.map((q) => q.n_articles)));
    says('Most outlets at either end have few analyzed headlines', Math.max(...ends) < 30, `their medians are ${ends}`);

    // The bundle has no figure for these, so the page must not state them.
    for (const claim of ['Wire Syndication, Not Political Lean, Predicts', 'Tracks Wire-Copy Volume', 'Hourly collection',
        'trailing week', 'uncorrected estimate']) {
        says(claim, false, 'nothing in the bundle supports it');
    }
}

// === Scenarios ===

(async () => {
    const html = fs.readFileSync(PAGE, 'utf8');

    scenario = 'published bundle';
    let bundle;
    try {
        bundle = JSON.parse(fs.readFileSync(BUNDLE, 'utf8'));
        const published = await render(html, bundle);
        checkRendered(published, bundle);
        checkFixedClaims(published, bundle);
    } catch (e) {
        check(false, `cannot check ${BUNDLE}: ${e.message}`);
    }

    // The same page has to stay true when the next refresh changes the data.
    const variant = async (name, change, inspect = () => {}) => {
        if (!bundle || problems.length) return;
        scenario = name;
        try {
            const b = structuredClone(bundle);
            change(b);
            const r = await render(html, b);
            checkRendered(r, b);
            inspect(r, b);
        } catch (e) {
            check(false, e.message);
        }
    };

    await variant('both gates pass, tilt left, all intervals overlap, one far word', (b) => {
        Object.assign(b.validation.v1_planted, { gate_pass: true });
        Object.assign(b.validation.v2_split_half, { rho: 0.81, n_outlets: 24, gate_pass: true });
        Object.assign(b.consensus_lean, { mean_position: 0.41, ci_low: 0.38, ci_high: 0.44 });
        Object.values(b.lean_breakdown.groups).forEach((g) => { g.ci_low = 0.1; g.ci_high = 0.95; });
        b.regional_impact.mean_drift_unrated = b.regional_impact.mean_drift_rated + 0.1;
        // A word that only pulls away from consensus: alignment 0 is not neutral.
        Object.assign(b.events_detail[0].members[0].tokens[0], { weight: 0.5, alignment: 0 });
    });
    await variant('no gate passes, tilt right, no intervals overlap', (b) => {
        b.validation.v1_planted.gate_pass = false;
        Object.assign(b.validation.v2_split_half, { rho: 1, n_outlets: 2, gate_pass: false });
        Object.assign(b.consensus_lean, { mean_position: 0.6, ci_low: 0.56, ci_high: 0.64 });
        Object.values(b.lean_breakdown.groups).forEach((g, i) => {
            Object.assign(g, { mean_distance: 0.3 + i / 10, ci_low: 0.29 + i / 10, ci_high: 0.31 + i / 10 });
        });
    });
    await variant('headlines with markup and entities', (b) => {
        const hostile = '<img src=x onerror=alert(1)> AT&amp;T&#8217;s <b>deal</b>';
        b.events_detail[0].consensus_headline = hostile;
        b.syndication.top_syndicated[0].headline = hostile;
        b.consensus_lean.per_event.forEach((e) => { e.consensus_headline = hostile; });
        b.events_detail[0].members[0].outlet = '<img src=x onerror=alert(1)>';
    }, (r) => {
        check(r.page.all((n) => n.attrs.src === 'x').length === 0, 'a headline was inserted as HTML');
        const shown = '<img src=x onerror=alert(1)> AT&T’s <b>deal</b>';
        for (const where of ['syndication-list', 'explorer-container']) {
            check(r.find(where).visibleText.includes(shown), `#${where} does not show the headline as written`);
        }
        const labels = r.charts['lean-axis-plot'].layout.annotations.map((a) => a.text)
            .concat(r.charts['lean-axis-plot'].traces[0].customdata.map((d) => d[0]));
        check(labels.every((t) => !/<(img|b)\b/.test(t)), 'a headline reaches Plotly as markup');
    });

    await variant('outlet names with markup', (b) => {
        const rename = (o) => `<b>${o}</b> & Co`;
        for (const key of ['ranking', 'ranking_display']) {
            if (b[key]) b[key] = b[key].map((r) => ({ ...r, outlet: rename(r.outlet) }));
        }
        for (const key of ['weekly', 'weekly_display']) {
            if (b[key]) b[key] = Object.fromEntries(Object.entries(b[key]).map(([o, w]) => [rename(o), w]));
        }
    }, (r) => {
        const hero = r.charts['hero-swarm'].traces.flatMap((t) => (t.customdata || []).map((d) => d[0]));
        const axis = r.charts['us-ranking'].traces.flatMap((t) => t.y);
        const weekly = r.charts['us-weekly'].traces.flatMap((t) => [t.name, t.hovertemplate.split('<br>')[0].slice(3, -4)]);
        for (const [where, names] of Object.entries({ hero, axis, weekly })) {
            check(names.length > 0 && names.every((n) => /^&lt;b>.*&lt;\/b> &amp; Co$/.test(n)),
                `${where}: an outlet name reaches Plotly as markup`);
        }
    });

    scenario = 'bundle missing';
    const offline = await render(html, new Error('404'));
    check(offline.errors.some((e) => e.includes('consensus_us.json')), 'a missing bundle is not reported');
    check(offline.find('explorer-container')?.visibleText.includes('Unable to load'), 'a missing bundle shows no message');
    check(!/gates? pass/i.test(offline.page.visibleText), 'page claims a gate result without data');

    if (problems.length) {
        console.log(`FAIL: ${problems.length} of ${nChecks} checks`);
        problems.forEach((p) => console.log(`  - ${p}`));
        process.exit(1);
    }
    console.log(`PASS: ${nChecks} checks (${PAGE}, ${BUNDLE})`);
})();
