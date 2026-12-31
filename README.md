# Stay cited by AI search

**Keep your pages quoted in ChatGPT, Perplexity and Google's AI answers, and find out before a deploy, not a month
later, that one of them stopped being quotable or disappeared.** It is a set of zero-dependency Python checks that
run on a static website before every publish: can answer engines and agents read it, quote it, attribute it and date
it, and is this deploy about to ship less site than is already live? Every rule has a reason and a level, and the run
exits 1 when something would block the next publish.

![python](https://img.shields.io/badge/python-3.10%2B%20·%20stdlib%20only-blue)
![license](https://img.shields.io/badge/license-MIT-green)

**What it caught on a real site**, a product site with about a hundred guides in two languages:

- A deploy from a worktree that held only part of the site replaced production, and 23 indexed pages returned 404 for
  a week while the CDN kept serving them from cache. G3 now stops any deploy that would ship less than is live.
- My first answer-first rule flagged 61 pages. It measured the wrong thing: by the first sentence, which is what an AI
  answer lifts, 12 were too long. A threshold I had made up overstated the problem fivefold.
- Asking the engine for its sources changes what you measure: Claude Code searched the web in 36 of 36 answers with
  that sentence and in 6 of 24 without. The panel now records both and never averages them.

[Everything I got wrong building it](#what-i-learned-building-it), with what changed because of it.

---

## Why

GEO (generative engine optimization) is mostly advice. Most of it is untestable, and the part that is testable
breaks without anyone noticing. A template change adds `nosnippet` and a page can no longer be quoted in an AI
answer. A deploy from an old branch removes `llms.txt`. A sitemap `lastmod` stops following the page. A CDN rule
starts serving OAI-SearchBot a "verify you are human" page. Nothing looks broken to a person, so nothing gets fixed.

These checks treat those things the way a test suite treats code: **what is already true must stay true, and a
machine checks it on every publish.** What a machine cannot check (a Search Console setting, whether an answer is
good) stays on a [manual list](docs/manual-checklist.md) and the checks do not pretend otherwise.

It grew out of the checks I run before every publish of a real product site with about a hundred guides in two
languages. This repo is the engine without the site: everything site-specific moved to one config file.

## What it does

| Group | Rules | In one line |
|---|---|---|
| Discovery files | R1-R8 | `robots.txt` with Content-Signal and Sitemap, `llms.txt` that disambiguates look-alike brands, `agents.md`, `auth.md`, AI catalog, MCP server card, Markdown mirror, a search index that is not stale |
| Pages | R9-R15, R29 | Snippet-eligible, real text (a visible h1, words of its own, alt), authorship that leads to a real author page, honest dates that match the sitemap, prose links into every guide, answer-first openings, an Organization with `sameAs`; one prose link text leads to one page |
| Templates | R16-R20 | JSON-LD that parses, one canonical per page and its own, no internal link to a 404, a distinct title on every page, hreflang that is complete and reciprocal |
| Product pages | R21-R23 | One offer with price and currency, the price as visible text, specs as text, buyer questions answered on the page |
| Entities and sources | R24-R26 | One `@id` per entity, defined, with one type and one logo; guides that link to outside sources; JSON-LD headline, product name and FAQ questions that are on the page |
| Publish gates | G1-G3 | Sitemap equals the pages on disk, no noindex in the sitemap, **no inventoried page disappears or becomes noindex** |
| Content | T1, T2, C1 | Titles that contain the query, no two guides competing for one search, sub-question coverage per topic |
| Classic SEO | R27-R28, `headers`, `render`, `vitals` | A well-formed document (doctype, charset, lang, viewport); links, buttons and fields with names and no skipped heading levels; security headers; text that does not need JavaScript; Core Web Vitals |
| Live | `bots`, `profiles` | Answer-engine bots get the same page a browser gets; external profiles name the brand and link back |
| Internal links | `links` | Sentences already on your site that could link to the guides near page one, and links that say only "this guide" |
| Planning | `plan` | At most five moves out of everything above, for a person to approve, and whether the last ones worked |
| Measurement | `metrics`, `cohorts`, `panel`, `refresh`, `backlinks` | An AI-answer panel with Wilson intervals, what the engine searched for and whether it found you, cited sources and the type of page cited (product, category, article...); content refreshes measured against a control group |

Each rule, its default level, what evidence backs it, its reason and its source is in
[`docs/rules.md`](docs/rules.md). The config schema is in [`docs/config.md`](docs/config.md).

## Quick start

Python 3.10+ and nothing else. To install it instead of cloning it:

```bash
pip install "git+https://github.com/csmoya/stay-cited-by-ai-search"
```

```bash
git clone https://github.com/csmoya/stay-cited-by-ai-search && cd stay-cited-by-ai-search

python3 -m geo_harness check example/site      # the dashboard: exits 1 if anything blocks
python3 -m geo_harness rules                   # every rule and its level
python3 -m unittest discover -s tests          # offline test suite
```

The example is **Acme Notes**, a made-up note-taking app on `example.com` with five guides, each built to pass or
fail something on purpose (see [`example/README.md`](example/README.md)). Real output:

```text
geo-harness · Acme Notes · example/site · 2026-12-11

  ok    R1   robots.txt declares Content-Signal and the sitemap
  ok    R2   llms.txt names the brand and disambiguates look-alikes
  FAIL  R9   no indexable page blocks snippets
              /guides/encrypt-your-notes/ (blocks snippets)
  ...
BLOCKED: 10 blocking, 7 warning(s), 8 passed, 4 off
```

A page that is about to be published is held to the bar that old pages are only warned about:

```text
$ python3 -m geo_harness check example/site --only R13,T1,T2 --new /guides/export-notes-as-markdown-files/

  FAIL  R13  each guide gets enough prose links from other pages
              /guides/export-notes-as-markdown-files/ gets 1 prose link(s), minimum 2
  ok    T1   guide titles are short and contain the target query
  FAIL  T2   no two guides compete for the same search
              /guides/export-notes-as-markdown-files/ <-> /guides/export-notes-to-markdown/: similarity 0.59 (shared: export markdown notes)
```

## What should I do this week?

Every command above prints its own list. `plan` joins them into at most five moves, each with its evidence and the
questions it is meant to win, and separates what you can fix on your site from what depends on other people.

```bash
python3 -m geo_harness plan example/site example/panel-sample.csv --today 2026-12-22
```

```text
On your site:
  3. Make the case on the page: who it is for, price, comparison, proof
       /guides/export-notes-to-markdown/
     why: 5 answer(s): cited-not-picked
     to win: 3 question(s), e.g. Best note-taking app that stores notes as Markdown files

Elsewhere (it depends on other people):
  4. Get listed and reviewed on the review sites these answers read
       https://notes-review.example/best-markdown-apps
     why: 10 of 16 answers without the brand read one (1 page(s), the most repeated first)
     to win: 4 question(s), e.g. Best note-taking app that stores notes as Markdown files
```

It proposes and a person approves. `--save` writes the plan as JSON, where you mark each move `approved` and, once it
is live, `done` with its date. Give that file back with `--previous` and the next plan starts with what happened: the
same questions before and after, next to the questions nobody worked on. If those rose too, the engines changed, not
your page. It gives no verdict before day 30, and it holds any page frozen by a `refresh` experiment.
[`AGENTS.md`](AGENTS.md) says what an agent may do alone and what waits for a person.

## Which page did the AI cite?

In the fictional Acme Notes panel, five of twelve answers about encryption link to the site.
All five link to a Markdown export guide. The expected encryption guide blocks snippets.
Check the observed URLs and the local build together, then repeat the measurement after a fix.

```bash
python3 -m geo_harness panel urls example/panel-sample.csv --site example/site
python3 -m geo_harness metrics bing-ai example/bing-ai.csv
python3 -m geo_harness cohorts example/cohorts.csv --as-of 2026-12-16
```

[Measurement guide](docs/measurement.md) covers Search Console and Bing CSVs, source URLs,
missing observations and publication cohorts. All examples use synthetic data.

## Use it on your own site

1. Build your site into a folder with any generator. The checks read the output: one `index.html` per page.
2. Copy [`example/geo.json`](example/geo.json) next to that folder and set `site`, `author`, `guides` and the rule
   levels. Start with the rules you already pass as `block` and the rest as `warn`.
3. After a good deploy, save what is live with `python3 -m geo_harness inventory public > published-pages.txt`, and
   point `rules.G3.inventory` at that file (or at a URL where your deploy publishes it).
4. Run `python3 -m geo_harness check public` before every deploy. On your own machine a pre-push hook is enough, with
   nothing to pay for or wait for: put the lines below in `.git/hooks/pre-push`, and `chmod +x` it. `--md dashboard.md`
   also writes the dashboard as Markdown, and `--format json` prints it as JSON.
5. Run the live checks on a schedule, not in the gate: `python3 -m geo_harness bots` and
   `python3 -m geo_harness profiles public`.

```bash
#!/bin/sh
# .git/hooks/pre-push: a push with a blocking problem does not leave this machine
python3 -m geo_harness check public
```

Only the state of the site blocks. AI answers change on their own, so the panel informs and never stops a publish.

## How each gate works

**Discovery (R1-R8).** These are file checks against the folder being published. R1 parses the `Content-Signal`
line, accepts only `search`, `ai-input` and `ai-train` set to `yes` or `no`, and requires a `Sitemap:` on the site's
own host. R2 requires the llms.txt H1 and makes the file name every look-alike listed in `site.confused_with`. R8 does
more than check that the search index exists. An index that is missing a page on disk is stale, and a stale index
answers confidently about an old site.

**Pages (R9-R15).** Every page is parsed once with the standard library's `HTMLParser`, not with regexes, so nesting
is respected: a link inside a `<nav>` inside an `<article>` is navigation. From that single pass the checks read the
robots meta, the visible text (script, style and SVG excluded), images without `alt`, JSON-LD (including `@graph`),
the first paragraph after the `h1`, and the prose links of the `<article>` (or `<main>`). Prose links leave out
menus, footers, asides and blocks with an ignored class. R11 wants the author link in the article (a byline in
its header or in a margin `<aside>` counts; a footer link does not say who wrote this page) and follows it: a byline that leads to an
empty page fails too. R10 counts the words of the page, not the ones in its menu. R14 measures the *first sentence*, not the paragraph (see the findings below).

**Templates (R16-R20).** One wrong field in a template breaks every page that uses it, and a browser shows nothing.
R16 fails on a JSON-LD block that does not parse. R17 wants one canonical, absolute and its own; a deliberate
duplicate is fine while it stays out of the sitemap. R18 reports broken links per target, most linked first, because
the fix is one shared block and not forty pages. R20 follows each hreflang alternate and checks that it links back.
Run these on the folder your build produces: on a copy made by crawling a sitemap, R18 also reports pages that are
live but not listed there.

**Product pages (R21-R23).** For shopping questions, answers increasingly cite the product page itself, not an
article about it. So a product page now has two jobs: sell, and answer what buyers used to read the blog for. R21
wants a `Product` with one offer carrying price and currency together, and the price in the visible text, because a
price only in JSON-LD or a script cannot be quoted. R22 counts specs that are text: table rows with a label and a
value, and `<dd>` values; three generic lines of copy count zero. R23 counts buyer questions answered on the page,
in headings, FAQ summaries or accordion buttons. They judge pages under a `products` prefix and any page that
declares a `Product`, so a site with no store passes them.

**Entities and sources (R24-R26).** R24 reads the JSON-LD of every page together: an `@id` that pages point at but
none defines, one `@id` with two types or two logos, and one organization published under two `@id`s. Each leaves an
answer engine two half entities where there should be one. R25 wants each guide to link from its prose to an outside
source, not counting the brand's own profiles. R26 checks that the headline, product name and FAQ questions in the
JSON-LD are also in the visible text. All three warn by default.

**Classic SEO (R27-R28, `headers`, `render`, `vitals`).** The breadth of an ordinary SEO audit, for the parts that
matter to a content site. R27 and R28 read the HTML on disk: doctype, charset, `lang`, viewport and a single title;
links and buttons a screen reader can name, labelled form fields and headings that do not skip a level. The other
three need the live site. `headers` reads the security headers of the sample pages. `render` compares each page as
served with the same page after Chrome runs its scripts, because answer engines' crawlers do not run JavaScript.
`vitals` runs Lighthouse on mobile and desktop and holds LCP, CLS and TBT to Google's "good" thresholds. `render`
and `vitals` use Chrome and Lighthouse if the machine has them; if not, they print "not measured" and exit 2, never a
pass. All of this improves classic search and the reader's visit. Its effect on AI citations is not measured, so
nothing here blocks.

**Publish gates (G1-G3).** G1 compares the sitemap with the indexable pages on disk in both directions. G2 catches
`noindex` pages in the sitemap. G3 compares what is about to be published with an inventory of what is live today,
read from a file or a URL. It does not trust the local sitemap, because the local tree is exactly what might be
stale.

**Content (T1, T2, C1).** T1 normalizes accents, case and stopwords and checks that every content word of the target
query is in the title. T2 weights each word of title, h1 and query by its inverse document frequency on the site, so
the brand and the site's main topic count for little, and then compares pages pairwise with a weighted Jaccard
score. Two pages only compete if they share a language and name the same entities, or if one names none. An identical
target query or the same leading question ("Does X keep history?") blocks whatever the score. C1 matches regexes per
sub-question against the prose of each topic's pages. It finds where there is nothing, not whether what is there is
good.

**Live (`bots`, `profiles`).** `bots` fetches each sample page, with a cache-busting parameter, as a browser and as
OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot and bingbot. It fails on a different status, on a body
under half the browser's (usually a challenge page), or when robots.txt disallows the path. Robots rules follow
Google's precedence: the bot's own group beats `*`, the longest matching path wins, and Allow wins ties. `profiles`
checks that each profile answers, names the brand, mentions the domain and links back. It records whether that link
is `follow` or `nofollow` and cross-checks the profile list against the home page's `sameAs` in both directions.
Sites that block bots are reported as "not checkable", never as failed.

**Panel.** `panel template` writes an empty CSV of prompts × engines × repetitions × variants (base, brand and
personas) to fill by hand or with an agent. `panel summary` gives mention and citation rates per date, engine and variant with 95%
Wilson intervals, brand accuracy (correct, confused, invented) and the domains cited most, which is your list of
places to earn a mention. It also counts the type of page cited (product, category, pricing, comparison, article),
read from each URL: whether answers settle your questions with product pages or with articles says which page to
fix first. Short series display a reminder. The panel does not test trends. For each answer that does not pick the
brand you can record why (`lost_reason`: no product picked, brand absent, cited but not picked, named but not
picked, misdescribed) and, when it gets the brand wrong, the wrong fact and the URL it came from; the summary counts
both and names the first move for each reason. It also splits rates by `words`: prompts in category words ("best
Markdown note app") against prompts in buyer words ("my notes are a mess across three laptops"). `panel gap` lists,
per lost question, the pages the answers read instead, with their type (forum, review site, comparison, product...),
and ranks the pages that come back across questions. `panel cited --live` fetches every URL of yours the answers cite
and says which now redirect or fail: when most do, the engines are reading an older version of the site.
`panel summary` (and `urls`, `gap`, `cited`) read several CSVs as one series, one file per week. `panel collect` fills the Claude rows itself, one `claude -p` run per answer from an empty temporary folder with
only web search and fetch, so nothing of your project, memory or connectors leaks into the answer. `panel authority` compares your
authority score with the median of the category leaders, using whatever metric you pick as long as it is the same one
every time, and `panel relevance` scores the pages that link to you by how on-topic they are.

`panel collect` also records what Claude searched for and which URLs it got back, so `panel gap` can say whether a lost
answer never searched, searched and did not find you, or found you and left you out: three problems with three
different fixes. `panel fanout` holds those real searches against your title and paragraphs. Rows can be asked with or
without a request for sources (`--asked`), and the two are reported apart.

**Search Console queries.** `queries SITE Queries.csv` (or the whole export zip) lists the queries already at
position 15 or better, the guide that should answer each (from `target_queries`, or the closest title as a
suggestion) and whether that title passes T1, the ones that miss the most clicks (impressions minus clicks) first.
Below position 15 a new title moves nothing, so those are listed apart.

**Internal links.** `links SITE Pages.csv` (or the zip) takes the guides at position 4 to 20 and lists the sentences of
your other guides that already use their words without linking them, plus the links to reword. It proposes and never
edits. A phrase in another guide's target query is not offered, because linking it would make the two compete, and
frozen pages say so. A sentence about one of your `entities` is not offered to a guide about another, and with the zip
the phrases people searched for come first. Expect to discard many: it matches words, and you judge whether the link
helps the reader.

**Refreshes.** `refresh register` records a page's word count before an edit and picks controls: pages in the same
section with the closest baseline impressions, frozen while the experiment runs. `refresh close` classifies the edit
as substantial or a touch-up by how much the word count changed. `refresh measure` reports the page's change in
impressions minus the median change of its controls, and flags any window with too few impressions as noise.
`refresh check` exits 1 if a page you are about to edit is frozen.

## What I learned building it

Most of these are things that went wrong first.

- **The worst failure was invisible for a week.** A deploy launched from a worktree that held only part of the site
  replaced the whole production site, and 23 indexed pages started returning 404. The CDN kept serving them from
  cache, so every manual check looked fine. That is why G3 exists, why it compares against an inventory of what is
  *live* instead of the local sitemap, and why every live check adds a cache-busting parameter.
- **The gate was checking the wrong folder.** For a while the requirement checks ran on the source folder while the
  deploy uploaded a separately assembled build folder. Everything passed on a tree that was not the one being
  published. Now `check` takes the folder you are about to publish and nothing else.
- **My first threshold was made up, and it overstated the problem fivefold.** The first answer-first rule measured
  the whole opening paragraph against a 60-word limit and flagged 61 pages. What an AI answer lifts is the first
  sentence. Measured that way, 12 pages were over 35 words, and the median was 17. The rule now measures the first
  sentence, and it warns instead of blocking.
- **Links that look like internal linking are not.** When I counted only links inside sentences, leaving out menus,
  footers and the auto-generated "next guides" block, 33 of 79 guides had fewer than two. The guides already close to
  page one were the worst linked. Hence R13. It blocks new guides only, because forcing a retrofit of 33 old ones
  would have produced filler links, which defeats the point.
- **Counting links was not enough.** Two guides close to page one passed R13 with two links each, and all four said
  "this other guide" or "another one". R13 now warns when no link to a guide says what it is about. The first version of
  `links` matched any two shared words and offered "the same" and "what happens" as link texts. It got useful when it
  dropped the words every guide uses.
- **Sitemaps drift quietly.** Six pages had a `lastmod` older than their `dateModified` after content edits that did
  not regenerate the sitemap. Nothing errors when that happens; the crawler just learns to ignore your `lastmod`.
  R12 requires them to be equal.
- **A directory listing is a mention, not authority.** The largest directories in my niche link out with
  `rel="nofollow"`. They are worth having for the entity (`sameAs`) and worthless as a ranking link. `profiles`
  reports the `rel` of each link back so the difference is visible.
- **Don't add requirements the source doesn't ask for.** Google's guidance on AI features does not ask for AI-content
  labels, special structured data or "E-E-A-T" markup. Every page rule here traces back to something a search engine
  documents or to a failure I actually had. Everything else stayed out.
- **Small panels lie.** With a couple dozen prompts, visibility in AI answers swings from week to week far more than
  any change I made. The panel reports intervals and flags series shorter than 30 days. In the first baseline most
  engines confused the brand with a similarly named site, which is why R2 makes `llms.txt` say what the site is not.
- **Asking for sources makes the engine search.** My panel added "List the URLs of the pages you used" to every
  question. I asked the same 12 questions with and without it: Claude Code searched in 36 of 36 answers with the
  sentence and in 6 of 24 without. I had been measuring a buyer who always asks for sources. Both ways are now
  recorded and never averaged.
- **The counter said zero and it was wrong.** The run's own summary reported 0 web searches in all 60 answers. Its
  events showed 50. `collect` counts events.
- **A check that skips what it cannot read passes it.** An article whose JSON-LD had a stray line break parsed to
  nothing, so the authorship and date rules saw no article and said ok. The same happened with an empty page under a
  long menu: the menu had enough words. I found both by running the checks on a large site built with a CMS, next to
  an SEO audit someone else had made of it. Now a broken block is a failure (R16) and the menu does not count (R10).
- **Assuming a trailing slash is assuming a generator.** Sites that publish `/a` instead of `/a/` failed the sitemap
  gate on every page. Every rule now compares the same normalized path.
- **A test that has never failed proves nothing.** Every rule has a passing and a failing case, and I seeded 20
  hand-written mutants into the checks (off-by-one thresholds, inverted precedence, dropped exclusions). The suite
  kills all 20, and the 29 added with R16-R20. Three survived the first pass each time, and each one got the test it
  was missing.

## Layout

```text
geo_harness/
  cli.py              commands: check, plan, links, inventory, rules, bots, headers, render, vitals, profiles, panel, queries, refresh, metrics, cohorts, backlinks
  config.py           geo.json defaults, merge and validation
  extract.py          one-pass HTML extraction (stdlib HTMLParser)
  urls.py             one path per page, however its URL is written
  site.py             the site on disk: one page per index.html
  rules.py            rule registry and runner
  report.py           text, Markdown and JSON dashboards
  checks/             discovery (R1-R8), pages (R9-R16, R29), head (R17, R19, R20), links (R18), products (R21-R23), entities (R24-R26), markup (R27-R28), publishing (G1-G3),
                      titles (T1), cannibalization (T2), coverage (C1)
  live/               http (the only network code), bots, profiles, classic (headers, render, vitals)
  panel.py            AI answer panel: template, Wilson intervals, sources, lost reasons, gap, authority gap, relevance
  plan.py             the few moves worth doing next, and what became of the last ones
  queries.py          Search Console queries near page one, matched to their guide's title
  internal_links.py   sentences that could link to the guides near page one
  collect.py          panel rows answered by clean `claude -p` runs, with their searches
  fanout.py           those searches, grouped, against your title and paragraphs
  backlinks.py        sites that link to competitors and not to you
  refreshes.py        refreshes measured against a control group
  exports.py          page and daily search exports
  cohorts.py          age-matched publication weeks
tests/                unittest tests on temporary fixtures; the network is always mocked
example/              Acme Notes: a fictional site, its geo.json and sample panel data
AGENTS.md             what an agent may do alone, and what waits for a person
docs/                 rules.md (every rule, level, evidence, reason, source), config.md (the schema), measurement.md,
                      manual-checklist.md
```

## Out of scope, on purpose

- **Anything that needs a vendor account.** Search Console settings, Bing Webmaster AI reports and third-party
  agent-readiness scanners stay on the [manual list](docs/manual-checklist.md); their exports can be read here. They are real signals, but a check that needs credentials is a
  check nobody runs.
- **Deploying and pinging.** The checks decide whether a publish should happen. It never publishes, and it never
  calls IndexNow or a CDN API.
- **Rendering.** The checks read HTML, not CSS or JavaScript. An `h1` hidden by a stylesheet has to be declared in
  `hidden_classes`, and speed, contrast and tap targets belong to Lighthouse.
- **Judging quality.** C1 finds gaps and T2 finds overlap. Whether a guide is good is a human call.

## License

MIT. Built by **Carlos Moya** ([@csmoya](https://github.com/csmoya)).
