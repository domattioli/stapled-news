# Headline check for Google News

A small Chrome extension (Manifest V3). It reads the headlines on
`https://news.google.com/` and marks or hides those whose **wording** looks like
clickbait or opinion. It does not judge whether a story is true, and it does not
use the reliability scores of this repository.

- `detector.js`: the rules. A pure function, `detect(title)` returns `{flag, reasons, score}`.
- `content.js`: finds the headline links, adds a badge or hides the card, and follows the page while it loads more.
- `options.html`: mark (default), hide, or do nothing. The choice is kept in `chrome.storage.sync`.

The only permission is `storage`. The extension sends nothing anywhere.

## Try it

1. Open `chrome://extensions` and switch on Developer mode.
2. Choose **Load unpacked** and select this folder.
3. Open Google News. To change the mode, choose **Details**, then **Extension options**.

It is not published in any store.

## How good is the detector?

Measured on the headline snapshot of 2026-11-18 (99,444 distinct headlines, US
politics only). The rules were tuned on one random half. The numbers below come
from the other half, and the rules were not changed afterwards.

It flags 7.1 % of headlines. Among outlets with 500 or more headlines the share
runs from 1.8 % (reuters.com) and 1.9 % (nbcnews.com) to 17.1 % (huffpost.com)
and 18.3 % (theguardian.com). The Guardian and the Washington Post are high
partly because their feeds print a columnist's name or "Opinion" in the title.

A random sample of 100 flagged and 100 unflagged headlines was labelled. A
"borderline" headline is a voter guide or explainer ("What to know about ...") or
a news report with one strong verb ("slams", "blasts").

| | only clear cases count | borderline cases count too |
|---|---|---|
| Precision: flagged headlines that deserve it | 61 % (51 to 71 %) | 92 % (85 to 97 %) |
| Unflagged headlines that deserved a flag | 8 % (4 to 15 %) | 18 % (11 to 27 %) |
| Share of all such headlines that is found (estimate) | about 37 % | about 28 % |

Intervals are 95 % (Clopper-Pearson). So a flag is usually defensible, but most
clickbait and opinion passes unmarked. Opinion pieces without a label or
byline in the title are the largest gap.

**The labels come from one reader, a language model, and the same model wrote
the rules.** The labels were given without seeing the detector's answer, but this
is not an independent test. Treat the numbers as optimistic.

Known wrong flags in the sample: literal use of a word ("rips up his helipad"),
statements by a named person ("Durbin: Congress should ..."), voter information
("voters must register by Tuesday").

## What is and is not verified

Verified in Chromium, against `test/fixture.html`: marking, hiding, late-loaded
headlines, reused cards, the options page, and that headline text is never
treated as HTML.

**Not verified: the real Google News page.** It was not reachable while this was
written, and the fixture is hand-written, not a copy. The extension assumes that
headline links point to `/read/...` or `/articles/...` and that a card is an
`<article>` element. It uses no class names, because those are generated. If
nothing is marked on the real page, check these two assumptions in `content.js`
first. Only English headlines are covered.

## Tests

```
node --test extension/test/*.test.js
```

The browser test needs `playwright` with Chromium. Without it that test is
reported as skipped. This is the case in CI, so CI checks the rules and the
manifest but not the behaviour in the page.
