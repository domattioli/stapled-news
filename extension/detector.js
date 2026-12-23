/**
 * Rule-based detector for clickbait and subjective headlines.
 *
 * Pure function: no network, no storage, no DOM. It reads the wording only and
 * cannot tell whether a headline is true. Each rule adds its weight to the
 * score; a headline is flagged from THRESHOLD on, so weak cues need company.
 */
(function (root) {
  'use strict';

  const THRESHOLD = 2;
  const MAX_LENGTH = 500; // a headline is shorter; keeps the cost of the patterns bounded

  // `quoted: true` = also look inside quotation marks. All other rules skip
  // quoted words, because those belong to the person quoted and not to the outlet.
  // `cased: true` = match the original capitals ("US" is not "us").
  const RULES = [
    // Clickbait: the headline withholds the point, or sells the click.
    { id: 'heres-why', kind: 'clickbait', weight: 2,
      re: /\bhere(?:'s| is| are)\s+(?:why|how|what|who|where|when|everything|the (?:reason|truth)|(?:\w+ ){0,2}(?:reasons|ways|things|takeaways))\b|\bhere(?:'s| is) how\b/ },
    { id: 'numbered-list', kind: 'clickbait', weight: 2,
      re: /(?:^|[:;,.-] ?|\bthe |\bthese |\bhere are )(?:\d{1,2}|two|three|four|five|six|seven|eight|nine|ten) (?:(?:key|big|biggest|top|major|simple|easy|quick|important|surprising|crucial|wild|main|best|worst|early) )?(?:things|reasons|ways|takeaways|facts|questions|lessons|signs|tips|tricks|secrets|mistakes|moments|times|myths)\b|^\d{1,2} (?:[\w'-]+ ){1,4}(?:to (?:know|watch)|that|you)\b/ },
    { id: 'need-to-know', kind: 'clickbait', weight: 2,
      re: /\b(?:(?:what|everything|all) (?:you |we |voters |\w+ )?(?:need|should|have|want)?\s?to know|(?:you|need to) (?:should )?know (?:about|before|if)|what to (?:know|watch|expect)|things to (?:know|watch)|what we know|what it means|what (?:that|this) means)\b/ },
    { id: 'teaser', kind: 'clickbait', weight: 2,
      re: /\b(?:you (?:won't|will not|wouldn't) believe|will (?:shock|surprise|amaze|blow) you|what happen(?:s|ed) next|(?:the )?real reason|the truth (?:about|behind)|the (?:secret|hidden|surprising|untold|real) (?:reason|story|truth|history|meaning|cost)\w*|jaw-dropping|mind-blowing|(?:goes|went|going) viral|breaks? the internet|(?:people|fans|viewers|internet|we) can't stop|doesn't want you|no one is talking about|nobody is talking about|one weird|this is (?:why|how|what)|that's why)\b/ },
    { id: 'unnamed-this', kind: 'clickbait', weight: 2,
      re: /^(?:meet|watch|how|why|see)?\s?(?:this|these) (?!(?:is|isn't|was|are|were|might|also|can't|won't|doesn't|week|weekend|month|year|morning|afternoon|evening|day|\w+day|time|decade|term|session|january|february|march|april|may|june|july|august|september|october|november|december|fall|spring|summer|winter|season|election|one|may|could|will|week's|year's|month's|day in)\b)[\w'-]+/ },
    { id: 'meet-the', kind: 'clickbait', weight: 2, re: /^meet (?!the press\b)(?:the|a|an|your|\w+'s) (?!(?:\S+ ){0,4}candidates?\b)/ },
    { id: 'prediction', kind: 'clickbait', weight: 1,
      re: /\b(?:predict(?:s|ed|ion|ions)?|prophe(?:cy|sies|t))\b.*\b20\d\d\b|\b20\d\d\b.*\bpredict(?:s|ed|ion|ions)?\b/ },
    { id: 'just-now', kind: 'clickbait', weight: 1, re: /\bjust (?:did|said|got|made|became|dropped|took|had)\b/ },
    { id: 'question', kind: 'clickbait', weight: 1, quoted: true, re: /\?(?:$|\s)/ },
    { id: 'explainer-opening', kind: 'clickbait', weight: 1,
      re: /^(?:why|how|what|inside|behind)\b|: (?:why|how|what|inside)\b/ },
    { id: 'direct-address', kind: 'clickbait', weight: 1, re: /\b(?:you|your|you're|you'll|you've)\b/ },
    { id: 'exclamation', kind: 'clickbait', weight: 1, re: /!/ },
    { id: 'shouting-label', kind: 'clickbait', weight: 1, cased: true, re: /^(?:WATCH|VIDEO|BOMBSHELL|SHOCK|MUST SEE|LOOK)\b/ },

    // Subjective: the outlet judges, or tells the reader what to think.
    { id: 'opinion-label', kind: 'subjective', weight: 2,
      re: /^(?:opinion|editorial|column|commentary|op-ed|letters?(?: to the editor)?|analysis|guest (?:column|essay|view)|perspective|review)\s?[:|-]|[|:(-]\s?(?:opinion|editorial|column|commentary|op-ed|letters?)\)?$/ },
    { id: 'columnist-byline', kind: 'subjective', weight: 2, cased: true,
      re: /\| (?!.*\b(?:News|Politics|Weekly|Daily|World|India|National|Business|Sports?|Live|TV|Radio|Podcast|Review|Times|Post|Magazine|Report|County|City|State|University|Center|Institute|Coverage|Election|Elections)\b)(?:[A-Z][a-z'][\w'.-]* ){1,2}[A-Z][a-z'][\w'-]*(?: and (?:[A-Z][\w'.-]+ ){1,2}[A-Z][\w'-]+)?$/ },
    { id: 'loaded-word', kind: 'subjective', weight: 2,
      re: /\b(?:unhinged|deranged|disgrace(?:ful|d)?|shameful(?:ly)?|shameless(?:ly)?|pathetic|ridiculous(?:ly)?|absurd(?:ly|ity)?|insane(?:ly)?|bonkers|batshit|ballsy|bizarre(?:ly)?|hilarious(?:ly)?|brutal(?:ly)?|savage(?:ly|s|d)?|merciless(?:ly)?|humiliat(?:es|ed|ing|ion)|embarrass(?:es|ed|ing|ingly)|disastrous(?:ly)?|outrageous(?:ly)?|horrif(?:ic|ying)|reckless(?:ly)?|bombshells?|delusional|inhumane|disgusting(?:ly)?|vile|oh so|suck(?:s|ed|ing)? up to|terrifying|despicable|cringe\w*|epic|insidious|sinister|monstrous|grotesque|idiot(?:s|ic)?|moron(?:s|ic)?|stupid(?:ly|ity)?|dumb(?:est)?|lunatic|craz(?:y|iest)|nuts|wild(?:est)?(?! ?card)|creepy|weird(?:est|ly)?|ominous(?:ly)?|chilling|stunning(?:ly)?|shocking(?:ly)?|laughable|hypocri(?:sy|tical|te|tes)|meltdowns?|melts down|tantrum|hissy|bedevil(?:s|ed)|cowardly|ugly truth|beloved|glorious|brilliant(?:ly)?|genius|masterclass|unprecedented corruption|grift(?:er|ers|ing)?|power grab|witch hunt|hoax|propaganda|gaslight(?:s|ing)?|(?:radical|loony)[ -](?:left|right)|woke(?:ness)?|snowflakes?|trainwreck|dumpster fire|clown(?:s|ish)?|nightmare|kneecap(?:s|ped)?)\b/ },
    { id: 'attack-verb', kind: 'subjective', weight: 2,
      re: /\b(?:slam(?:s|med)|blast(?:s|ed)|rip(?:s|ped)(?! (?:off|through|from))|shred(?:s|ded)|destroy(?:s|ed) (?:\w+ )?(?:trump|biden|democrats?|republicans?|gop|critics?|reporter|host)|troll(?:s|ed|ing)|torch(?:es|ed)|roast(?:s|ed|ing)|eviscerat(?:es|ed)|skewer(?:s|ed)|clap(?:s|ped) back|obliterat(?:es|ed)|gloat(?:s|ed|ing)?|lash(?:es|ed) out|rag(?:es|ed) (?:at|over|against)|fumes?|fuming|smack(?:s|ed) down|tear(?:s|ing)? into|goes off|unload(?:s|ed) on|freak(?:s|ed|ing)? out|whin(?:es|ed|ing)|cave(?:s|d) (?:to|on)|bow(?:s|ed) to|flip(?:s|ped) out|hammers?|hit(?:s)? .{3,40} (?:right|where it hurts))\b/ },
    { id: 'prescription', kind: 'subjective', weight: 2, unlessAttributed: true,
      re: /\b(?:(?:democrats|republicans|congress|america|americans|the (?:gop|senate|house|left|right|media|president|court|supreme court|government|world|u\.?s\.?|west)|trump|biden|we|voters|conservatives|liberals|progressives) (?:should|must|needs? to|ought to|can't afford|deserves?)|it's time (?:to|for)|don't (?:let|be fooled|fall for|blame|call it)|let's|stop (?:pretending|calling|blaming)|enough (?:is enough|with))\b/ },
    { id: 'verdict', kind: 'subjective', weight: 2, unlessAttributed: true,
      re: /\b(?:(?:is|are|was|were) (?:\w+ )?(?:wrong|a mistake|a disaster|a joke|a farce|a disgrace|a sham|a scandal|not normal|not enough|dangerous|evil|corrupt|lying|failing|broken)|than (?:they|you|we|it|he|she) thinks?|makes no sense|the (?:case|argument) (?:for|against)|the (?:trouble|problem) with|in praise of|a love letter to)\b/ },
    { id: 'first-person', kind: 'subjective', weight: 1, unlessAttributed: true, cased: true, re: /\b(?:I|I'm|I've|[Mm]y|[Ww]e|[Ww]e're|[Oo]ur|[Uu]s)\b/ },
  ];

  const ATTRIBUTION = /\b(?:says?|said|tells?|told|urges?|argues?|warns?|claims?|according to|writes|calls? for|insists?|suggests?|finds?|found|rules?|ruled|asks?|poll|report)\b/;

  /** Straight quotes, single spaces, no invisible characters; case is kept. */
  function normalize(title) {
    return String(title == null ? '' : title)
      .slice(0, MAX_LENGTH)
      .replace(/[\u00AD\u200B-\u200F\u2060\uFEFF]/g, '')
      .replace(/[\u2018\u2019\u201B\u2032]/g, "'")
      .replace(/[\u201C\u201D\u201F\u2033]/g, '"')
      .replace(/[\u2013\u2014]/g, '-')
      .replace(/\s+/g, ' ')
      .trim();
  }

  /** Remove quoted passages. An apostrophe inside a word does not open or close one. */
  function withoutQuotes(text) {
    return text.replace(/"[^"]*"/g, ' " " ').replace(/(^|[\s(:-])'(?=\S)(?:[^']|'(?=\w))*'(?!\w)/g, "$1' '");
  }

  function detect(title) {
    const raw = normalize(title);
    const lower = raw.toLowerCase();
    const ownCased = withoutQuotes(raw);
    const own = ownCased.toLowerCase();
    const attributed = ATTRIBUTION.test(own);
    const reasons = [];
    let score = 0;
    for (const rule of RULES) {
      if (rule.unlessAttributed && attributed) continue;
      const text = rule.cased ? ownCased : rule.quoted ? lower : own;
      if (!rule.re.test(text)) continue;
      reasons.push(`${rule.kind}: ${rule.id}`);
      score += rule.weight;
    }
    return { flag: score >= THRESHOLD, reasons, score };
  }

  const api = { detect, RULES, THRESHOLD };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.stapledDetector = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
