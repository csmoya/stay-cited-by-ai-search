# Rules

Every rule has an id, a default level and a reason. Levels are set per site in `geo.json`
(`"rules": {"R14": {"level": "block"}}`):

- **block**: the rule fails the run (`check` exits 1). Use it for things that are already true and must stay true.
- **warn**: reported, never fails the run. Use it for a bar the site does not meet everywhere yet.
- **off**: not run. Rules R3 to R6 and R8 are off by default because not every site has agents, an MCP server or a
  search index.

Some issues are *advisory*: they warn even when their rule blocks (R15 below its target, T2 in its warning band, C1
gaps, a repeated canonical in R17, anything about descriptions in R19). With `check --new PATH`, the page-quality rules (R13, T1, T2) judge only the new pages, and R13 and T2
block: old pages below the bar are reported, new ones are not let in. T1 still warns, because it wants the literal
words and engines understand synonyms.

**Evidence** says what backs each rule, and no level of it promises a citation. No rule is `measured` today.

- **measured**: an experiment changed this and the citations changed.
- **association**: cited pages have it more often; nobody has shown it is the cause.
- **documented**: a search engine documents the mechanism; its effect on AI citations is not measured.
- **judgement**: our own reason, no outside proof.

One result stands out against page rules in general. In a study of 158,099 answers, being retrieved by the engine's
search explained 32% of the variation in ChatGPT citations within a site, and all page features together 2.8%
([Chen and Koudas, preprint](https://arxiv.org/html/2610.15033)). `panel gap` says which of the two you are losing.

All rules compare site paths, so `/a`, `/a/`, `/a/index.html` and `https://your.site/a#x` are the same page, in the
HTML, in the sitemap and in `geo.json`.

## Discovery files (R1-R8)

What crawlers and agents read before they read any page. Each file is cheap to add and easy to lose: a deploy from an
old branch removes it and nothing visibly breaks.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| R1 | block | judgement | `robots.txt` has a `Content-Signal` line (`search`, `ai-input`, `ai-train` set to `yes`/`no`) and a `Sitemap:` on the site's host | Crawlers read the usage preference from robots.txt. Without the line they have no signal, and without the Sitemap line they have to guess the page list | [contentsignals.org](https://contentsignals.org/), [Google: sitemaps](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap) |
| R2 | warn | judgement | `llms.txt` starts with an H1, names the brand, names every look-alike in `site.confused_with`, plus any `must_contain` patterns | A model that confuses two similar names mixes their facts. This optional check can flag missing names. It cannot verify how an agent interprets the file. It only warns: Google says its AI features do not need this file | [llmstxt.org](https://llmstxt.org/) |
| R3 | off | judgement | `agents.md` exists and matches `must_contain` | A literal instruction a user can paste into their assistant ("connect X to this assistant, then check it works") | |
| R4 | off | judgement | `auth.md` exists and mentions OAuth (configurable) | Agents learn how to authenticate without parsing HTML | |
| R5 | off | judgement | `.well-known/ai-catalog.json` is valid JSON, has entries, and every entry has `representativeQueries` | A catalog of resources for agents. An entry without example queries is hard to match to a question | |
| R6 | off | judgement | `.well-known/mcp/server-card.json` is valid JSON and mentions `mcp_url` | MCP discovery without touching the HTML | |
| R7 | warn | judgement | `index.md` exists (the home page in Markdown); with `all_pages`, every page has one | Agents read Markdown more cheaply and more reliably than HTML. No search engine asks for it, so it only warns | |
| R8 | off | judgement | the search index (`path`) is valid JSON and lists every indexable page | An agent can search the whole site in one request. A stale index is worse than none: it answers confidently from an old site | |

## Pages (R9-R20)

What lets an AI search feature quote a page, attribute it and date it. R9 to R12 follow Google's guidance on AI
features; R13 to R15 are habits that make a page and its publisher easy to pick as a source; R16 to R20 are the
template faults that break many pages at once and that a browser never shows.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| R9 | block | documented | Page-wide `nosnippet` or `max-snippet:0` blocks. A `data-nosnippet` on a span, div or section prompts review only. | Only pages that are indexed **and** snippet-eligible can be shown as a link in AI Overviews and AI Mode. One stray `nosnippet` in a template removes a page silently | [Google: AI features](https://developers.google.com/search/docs/appearance/ai-features), [robots meta tag](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag) |
| R10 | block | documented | Every indexable page has an `h1` that is not empty or hidden, at least `min_words` words **of its own** (script, style, SVG, menus, header, footer and asides excluded) and an `alt` attribute on every `<img>` (empty is fine for decoration). More than one `h1` is advisory. Author pages have their own minimum in R11 | Important content must be text, not only in images. Counting the menu would make an empty page look full. Hidden means the `hidden` attribute, an inline style or a class in `hidden_classes`: stylesheets are not read | [Google: AI features](https://developers.google.com/search/docs/appearance/ai-features), [image SEO](https://developers.google.com/search/docs/appearance/google-images) |
| R11 | block | documented | Every article (JSON-LD `Article`, `BlogPosting`, `TechArticle`, `NewsArticle`) has `author` in JSON-LD, the author's name visible, and a link to the author page **from the article**: its text, its own header or an aside inside it. That page exists, is indexable and has `min_author_words` words of its own; a missing `Person` there is advisory. With `author.pages`, each article is held to the names in its own JSON-LD | Author and publisher data support trust. A link in the site footer does not say who wrote this page, and a byline that leads to an empty page says nothing either | [Google: article structured data](https://developers.google.com/search/docs/appearance/structured-data/article) |
| R12 | block | documented | `datePublished <= dateModified <= today`, and the sitemap `lastmod` equals `dateModified` | Dates should change only when content changes. A `lastmod` that does not follow the page ends up ignored | [Google: publication dates](https://developers.google.com/search/docs/appearance/publication-dates), [sitemaps](https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap) |
| R13 | warn | documented | Each guide receives at least `min_inbound` links from the **prose** of other guides or articles. Menus, headers, footers, asides and blocks with a class in `ignore_link_classes` do not count. When every link to a guide has a text from `generic_anchors` ("here", "this other guide"), it warns and never blocks | Internal links in sentences tell a crawler what a page is about. Auto-generated "related" blocks give every page the same links and carry no context | [Google: crawlable links](https://developers.google.com/search/docs/crawling-indexing/links-crawlable) |
| R29 | warn | judgement | One link text in the prose of guides and articles leads to one page: the same words (ignoring case, accents and punctuation) linking to two indexable pages are reported with how many links go to each. Translations of one page (hreflang alternates) count as one page. Menus, headers, footers and asides do not count; generic texts are R13's, links to pages that do not exist are R18's | A link text tells a crawler what the page behind it is about. The same words pointing at two pages say both are about the same thing, and leave the engine to pick one | [Google: anchor text](https://developers.google.com/search/docs/crawling-indexing/links-crawlable#anchor-text-placement) |
| R14 | warn | judgement | Each guide's first paragraph after the `h1`: its **first sentence** has at most `max_first_sentence_words` words, it does not open with filler ("welcome", "in this guide"...), and, if `answer_class` is set, it carries that class | A short opening is an editorial preference. This rule cannot predict which passage an engine will cite. | |
| R15 | warn | documented | The home page JSON-LD has an `Organization` with at least `min_sameas` https `sameAs` links; advisory below `target_sameas` | "One name, one address": the site points at each of its own profiles and each profile points back, so an engine can tell they are one entity. It is structured data, and adding structured data to pages did not raise their AI citations ([Ahrefs, a vendor](https://ahrefs.com/blog/schema-ai-citations/)), so it warns | [Google: organization structured data](https://developers.google.com/search/docs/appearance/structured-data/organization) |
| R16 | block | documented | Every JSON-LD block on an indexable page parses as JSON | A line break or a trailing comma inside one field drops the whole block: the article loses its author and dates and nothing on the page shows it. R11 and R12 also report an article whose block is broken, instead of skipping it. This is hygiene and rich results, not a way to be cited more | [Google: structured data policies](https://developers.google.com/search/docs/appearance/structured-data/sd-policies) |
| R17 | block | documented | At most one canonical value per page, absolute, not empty, on this site and pointing at the page itself. Pointing at another page is allowed if that page is indexable and this one is out of the sitemap. The same canonical twice, or none, is advisory | Two canonicals that disagree are both ignored, and an empty or malformed one names a page that does not exist | [Google: canonical URLs](https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls) |
| R18 | block | documented | Every internal link, menus and footers included, leads to a page or file in the folder being published. A link that goes through `_redirects` is advisory. Reported per target, most linked first. `ignore` lists path prefixes served by something else | A renamed page stays in a shared block and every page that carries the block links to a 404 | [Google: crawlable links](https://developers.google.com/search/docs/crawling-indexing/links-crawlable) |
| R19 | block | documented | Every indexable page has exactly one `<title>`, different from the rest. A missing, repeated or shared meta description is advisory | A template that forgets the title field names every page the same. A missing description is milder: the search engine writes its own | [Google: title links](https://developers.google.com/search/docs/appearance/title-link), [snippets](https://developers.google.com/search/docs/appearance/snippet) |
| R20 | block | documented | On pages with `hreflang`: every alternate has a URL and a valid language code, one URL per language, the page lists itself, and each internal alternate is indexable and links back. A missing `x-default` is advisory. Pages without `hreflang` are not judged | Alternates that do not link back can be ignored, and a template that prints the tag for a translation that does not exist leaves it empty on every page | [Google: localized versions](https://developers.google.com/search/docs/specialty/international/localized-versions) |

## Product pages (R21-R23)

For shopping questions, answer engines cite product pages more and more, not only the articles about them. A product
page with three generic lines, no price in its text and no specs gives an answer nothing to quote, so it quotes a
competitor's page or a marketplace. The page keeps its job of selling and takes on the questions buyers used to read
the blog for. These rules judge only product pages: paths under a prefix in `products`, and any indexable page whose
JSON-LD declares a `Product` (or `ProductGroup`). A site without product pages passes them.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| R21 | block | documented | The page declares a `Product` in JSON-LD with one offer that has a price (`price`, `lowPrice`, `highPrice` or a price specification) and its currency together, on the product or one of its variants (an offer given by `@id` is read where it is defined), and the price appears in the visible text with a currency sign or code before or after it. Products a related property points at (`mentions`, `isRelatedTo`, `isSimilarTo`...) are not the page's product | A price only in JSON-LD, an image, a script or hidden text (`hidden`, `display: none`, a class in `hidden_classes`) cannot be quoted, and answers repeat old prices from other pages. An offer elsewhere on the page, or price and currency split across two offers, does not count | [Google: product structured data](https://developers.google.com/search/docs/appearance/structured-data/product) |
| R22 | warn | judgement | At least `min_specs` specs as text: table rows with a label and a value that both hold text (a header row of labels does not count), plus non-empty `<dd>` values. Commented-out HTML, scripts, templates and hidden elements do not count | An answer compares products by their attributes. "Made to last" cannot be compared; drop, weight, size and compatibility can | |
| R23 | warn | judgement | At least `min_questions` buyer questions answered on the page: headings, `<summary>`, `<dt>` or buttons whose text ends in a question mark (an aria-hidden icon after it is ignored; the same question in a heading and its button counts once) | Fit, size, compatibility, care, shipping and returns are what a buyer asks an assistant before choosing. Answered on the product page, the page can be the source. It is there for the buyer: question blocks showed no effect on citations between pages of one site ([preprint](https://arxiv.org/html/2610.15033)) | |

## Entities and sources (R24-R26)

An answer engine joins what every page says about a brand into one entity, and it quotes pages whose claims it can
check. These rules read the JSON-LD of every indexable page together. All three warn by default: most sites have
some of these problems in old templates, and none of them is proven to move citations on its own.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| R24 | warn | judgement | Across the site, every `@id` on the site's own host that a node points at (an object with only `@id` and `@type`) is defined somewhere (an object with more than that, or, for an `@id` without a fragment, a page of the site at that address, as translations point at each other); one `@id` keeps one `@type` on every page and one logo; and one Organization or Person name is not published under two `@id`s. Nested nodes and `@graph` are read. An `@id` on another host (Wikidata, a profile) is a link and owes nothing | A publisher split across two `@id`s, or a reference to an `@id` nobody defines, leaves two half entities where there should be one. The same brand with two logos or two types reads as two brands | [schema.org: @id and the data model](https://schema.org/docs/datamodel.html) |
| R25 | warn | judgement | Each guide and article links from its prose to at least `min_sources` outside hosts (menus, header, footer and asides do not count). Links to the site itself and to the hosts of the home page's `sameAs` are not sources. Author pages are skipped | A claim with its source can be checked, and an answer can cite both. In a lab test on generative engines, adding citations to a page raised its visibility in the answers ([Aggarwal et al., GEO](https://arxiv.org/abs/2311.09735)); that was a simulation, not real citations of a live site | |
| R26 | warn | documented | What the JSON-LD claims is in the page's visible text, ignoring case, accents and punctuation: an article's `headline`, a `Product`'s `name`, and every `Question` name of a `FAQPage` | Markup that describes text the reader cannot see is against search engines' structured-data rules, and an answer that quotes it quotes something the page does not say. A headline rewritten in the template but not on the page is the usual case | [Google: structured data general guidelines](https://developers.google.com/search/docs/appearance/structured-data/sd-policies) |

## Classic SEO (R27-R28)

Hygiene that ordinary search has asked for for years. Answer engines often start from a search index, so a page that
search handles badly reaches them less, but the effect of these rules on AI citations is not measured. Both warn.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| R27 | warn | documented | Every indexable page has `<!DOCTYPE html>`, a declared charset (`<meta charset>` or its `http-equiv` form), a `lang` on `<html>`, a viewport meta with `width=device-width`, at most one `<title>` (a missing one is R19's) and no "lorem ipsum" | Without a doctype the browser renders in quirks mode; without a charset accents can break; the language tells search which users to show the page to; without the viewport the page is not mobile-friendly, and Google indexes the mobile version | [Google: mobile-first indexing](https://developers.google.com/search/docs/crawling-indexing/mobile/mobile-sites-mobile-first-indexing), [MDN: lang](https://developer.mozilla.org/en-US/docs/Web/HTML/Global_attributes/lang) |
| R28 | warn | documented | Visible links and buttons have a name a screen reader can say (their text, a linked image's `alt`, `aria-label`, `aria-labelledby`, `title` or an icon's `<svg><title>`); visible form fields (not hidden, submit or button inputs) have a `<label>`, a wrapping label or an ARIA name; headings do not skip a level on the way down (h2 to h4). Image `alt` is R10's | A link without a name is "link" to a screen reader and an empty anchor to a crawler; a heading outline with gaps hides the page's structure from both | [WCAG 2.2: link purpose](https://www.w3.org/WAI/WCAG22/Understanding/link-purpose-in-context), [WCAG 2.2: info and relationships](https://www.w3.org/WAI/WCAG22/Understanding/info-and-relationships) |

The rest of classic SEO needs a live site and a browser, so it is in the live checks below: `headers`, `render` and
`vitals`.

## Publish gates (G1-G3)

They stop a deploy that would ship less site than is already live.

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| G1 | block | documented | The sitemap lists exactly the indexable pages on disk: nothing missing, nothing extra, no noindex page. A page whose canonical is another page may be left out. A sitemap entry `/a` also counts as on disk when `a.html` exists, the way Cloudflare Pages, Netlify and Vercel serve it | A sitemap generated from a different tree than the one deployed is the first symptom of a bad build | |
| G2 | block | documented | No page in the sitemap carries `noindex` | Asking a crawler to index a page that says "do not index me" wastes the crawl and hides the mistake | |
| G3 | block | judgement | Each previously indexable inventory path still exists and remains indexable. Both `none` and `noindex` remove indexability. | A deploy from a stale branch can replace a large site with a small one. A CDN keeps serving the old pages from cache for days, so nobody notices until they drop out of the index. Save `inventory` after every good deploy and point `inventory` at it (a file or a URL) | |

## Content (T1, T2, C1)

| Id | Default | Evidence | What it checks | Why | Source |
|---|---|---|---|---|---|
| T1 | warn | association | Each guide's `<title>` (minus `title_suffix`) has at most `max_length` characters and contains every content word of its target query | The title is what people search for, short and up front. Search results cut long titles. Between pages of one site, a title closer in meaning to the question went with 14% more citations, though not in ChatGPT. Meaning, not literal words: read a warning before obeying it | [Google: title links](https://developers.google.com/search/docs/appearance/title-link), [preprint](https://arxiv.org/html/2610.15033) |
| T2 | warn | judgement | No two guides compete for the same search: same target query, same leading question, or IDF-weighted similarity of title + h1 + query at or above `block_at` (advisory from `warn_at`) | Two near-identical pages split signals and make the engine pick one for you. Pages that name different entities, or are in different languages, do not compete. Reviewed pairs go in `reviewed_pairs` with a reason | |
| C1 | warn | judgement | For each topic in `coverage`, every sub-question is answered somewhere in the prose of the topic's pages (any regex matches); a missing page is a hard error | A gap is a reader's question nobody answers. AI search does split a question into several searches, but covering more of them did not predict citations better ([Laurelin Labs, a vendor](https://www.laurelinlabs.com/blog/query-fan-out-study)). Fill a gap for the reader, never one page per search | |

## Live checks (not part of `check`)

They need the network, so they run on demand or on a schedule, never inside the offline gate.

| Command | What it checks | Why |
|---|---|---|
| `bots` | Each sample page fetched as OAI-SearchBot, Claude-SearchBot, PerplexityBot, Googlebot and bingbot gets the same status as a browser and at least half its body, and robots.txt allows the path for that bot (Google's rule: the bot's own group wins, then the longest matching path, Allow on ties) | A CDN bot rule or a challenge page can lock answer engines out while humans see a perfectly working site |
| `profiles` | Each external profile answers 200, names the brand, mentions the domain and links back (reports `rel` follow/nofollow; the URL inside API data, as with a JSON endpoint used for a page that blocks bots, counts; a profile that names the domain but never links to it is a warning, not ok); `sameAs` profiles match the home page's `sameAs` exactly; look-alike names are flagged as notes | Profiles that contradict each other or the site make the entity ambiguous. Sites that block bots (401, 403, 429, 999) are reported as not checkable, not as failures |
| `headers` | Each sample page's response has `Strict-Transport-Security` with a max-age of six months or more (on https), `X-Frame-Options` or a CSP with `frame-ancestors`, `X-Content-Type-Options: nosniff` and a `Referrer-Policy` | Browsers and audits expect them; a site without them can be framed or sniffed. Search engines do not rank by them: this is hygiene |
| `render` | Each sample HTML page as served against the same page after Chrome runs its scripts (`--headless --dump-dom`): warns when the h1, or 50 or more words and a quarter of the text, appear only after JavaScript. Needs Chrome (`CHROME_BIN`); without it the command says "not measured" and exits 2 | Answer engines' crawlers read the HTML as served and do not run scripts; Google renders later and not always |
| `vitals` | Lighthouse on each sample page, mobile and desktop: LCP 2,500 ms or less, CLS 0.1 or less and TBT 200 ms or less (TBT stands in for INP, which a lab run cannot measure). Needs Lighthouse (`LIGHTHOUSE_BIN`, `lighthouse` on the PATH or the npx cache); without it, "not measured" and exit 2 | Core Web Vitals are part of Google's page experience signals. A lab run is one reading from one machine: what visitors get is in Search Console's Core Web Vitals report |
