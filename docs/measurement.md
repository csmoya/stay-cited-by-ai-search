# Measuring publication and citation outcomes

Every example runs offline. Keep exports out of version control. The bundled observations refer to fictional Acme Notes.

## Which page received the citation?

```bash
python3 -m geo_harness panel summary example/panel-sample.csv --config example/geo.json
python3 -m geo_harness panel urls example/panel-sample.csv --site example/site
```

Set `expected_page` on an entry in `panel.prompts` or `panel.brand_prompts` to a site path.
For prompt 3 the sample records 12 answers across dates and engines. Five link to the site, all
to a Markdown export guide. None link to the intended encryption guide. R9 flags a snippet
restriction on that guide. Investigate it and repeat the panel before drawing conclusions.

The summary groups by date, engine and variant. Blank values are unobserved. Each rate uses
its own denominator. Wilson intervals describe the recorded rows under independence assumptions.
Repeated answers for a prompt may be correlated. The 30-day reminder is a project convention.

The URL report adds prompt ID and requires a distinct repetition per group. Supply full URLs in
`sources`, separated by semicolons. Each exact URL counts once per answer, preserving case,
query strings and fragments. The report counts answers with recorded sources and those linking
to the site separately. Missing source lists provide no evidence about the destination.
`own_domains` adds aliases for counting domain links. Expected pages use the configured site's
host and normalized static path, ignoring query and fragment. URLs differentiated by query
parameters need separate manual review. With `--site`, the report includes local indexability
and page-specific R9, R10 and R14 findings. A missing target or a disabled check cannot establish
that an engine can access the page.

In addition to the template, the panel accepts Spanish headers `fecha,motor,prompt_id,variante,
repeticion,prompt,menciona,cita,marcas,fuentes,exactitud,notas`, plus `mercado`, `palabras`, `motivo`, `dato_erroneo`
and `fuente_del_dato` for the newer columns. Use ISO dates and 1, 0 or a blank.
For brand prompts use variant `brand` or `marca`, optionally with a language suffix like `marca-es`.

## Why the brand loses a question

```bash
python3 -m geo_harness panel summary example/panel-sample.csv --config example/geo.json
python3 -m geo_harness panel gap example/panel-sample.csv --config example/geo.json
```

A rate says how often the brand appears. It does not say what to do. For every answer that does not pick the
brand, record one `lost_reason`:

| lost_reason | What the answer did | First move |
|---|---|---|
| `open` | Picked no product at all | Publish the clearest answer to that exact question |
| `absent` | Neither named nor cited the brand | Get onto the pages the answer reads, or publish the type of page it reads |
| `cited-not-picked` | Read your page and picked someone else | Make the case on that page: who it is for, price, comparison, proof |
| `named-not-picked` | Named the brand and picked someone else | Answer the objection the answer gives, on your page and at its source |
| `misdescribed` | Got a fact about the brand wrong, and that is why | Fix the fact at the source the answer cites |

The reason has to agree with the row: `absent` with mentions or cites at 1, `cited-not-picked` with cites 0,
`named-not-picked` with mentions 0 or `misdescribed` without `wrong_claim` stop the command with the row number.
Put what the answer gets wrong in `wrong_claim`, in a short sentence, and the URL it came from in `claim_source`.
A wrong claim without a source usually means your own site does not state the fact plainly. A wrong claim with a
source is fixed at that source: ask the publisher, edit the directory entry, answer in the thread.

`panel gap` takes the lost answers (a `lost_reason`, or mentions 0 when none was recorded; brand prompts are left
out) and lists, per question, the pages they read instead and the type of each. The ranking at the end shows the
pages that come back across questions: those are your competition more than the brands they name. Answers that cite
nothing are counted apart, because an answer from memory will not move soon with one new page.

The type is read from the URL only: forum, video, reference, review-site, directory (MCP and extension listings, package registries), code, paper, listicle, comparison, product,
collection, pricing, article, home or page. Open the page before acting on it.

## From the measurements to a weekly plan

```bash
python3 -m geo_harness plan example/site example/panel-sample.csv --save plan-1.json
# a person sets "approved": true, and later "done": "2026-12-15", in plan-1.json
python3 -m geo_harness plan example/site week-1.csv week-6.csv --previous plan-1.json --save plan-2.json
```

`--queries EXPORT` adds title moves from a Search Console export. `--save` never writes over a file, because that file
holds your approvals. Pass every CSV of the series and every earlier plan that still has open moves. Put the CSVs
before the options.

| Kind | Where it comes from | Where it is fixed |
|---|---|---|
| `site` | Anything `check` blocks, as one move | Your site |
| `brand` | Brand questions that miss the brand or confuse it, and each `wrong_claim` | Your site, or the source of the claim |
| `page` | `open`, `cited-not-picked` and `named-not-picked`, on the `expected_page` or the page the answers cite | Your site |
| `elsewhere` | `absent`: the pages those answers read, grouped by type | Other people's pages |
| `title` | Queries near page one whose title fails T1, from `refreshes.min_impressions` up | Your site |

The best move of each kind goes before the second of any, and within a kind the one that touches more questions goes
first. That order is a convention, not an estimate of impact. Only the latest answers of each question, engine and
variant count. Competitors' product, pricing and home pages, papers and pages of unknown type propose nothing:
`panel gap` lists them.

Held, with the reason: a page frozen by `refresh`, a move approved and not done, and any move done less than 30 days
ago or on the same page as one.

A done move is judged on its own questions, in the engines and variants observed both before and after. An answer is
won when the brand is mentioned and has no `lost_reason`; for brand questions, when `accuracy` is `correct` and there is
no `wrong_claim`. So label the new answers first: rows from `panel collect` have no `lost_reason` until someone reads
them, and the plan says so when that happens. "Up" and "down" need Wilson intervals that do not overlap. With three
repetitions of one question that almost never happens, and "no clear change" is then the honest answer. The untouched
questions are a comparison, not a randomized control. Two moves aimed at the same questions cannot be told apart.

## Which sentences could link to a guide near page one?

```bash
python3 -m geo_harness links example/site example/search-export.csv
```

```text
Guides at position 4 to 20: 4. With something to link: 1.

/guides/what-is-a-backlink-graph/  pos 9.8 · 150 impressions · 2 prose link(s)
    from /guides/encrypt-your-notes/: Search and the [backlink graph] still work because the index is built locally after decryption and never leaves the device
```

The export is the Pages sheet of Search Console, or its whole zip, which adds the queries. Guides go by impressions. The
sentences go by how much their phrase was searched, then by the impressions of their page. The text shows three sentences per guide and `--top` guides; `--format json` has them all.

- **Where the phrases come from.** The export does not say which query brings each page, so they come from the guide:
  its `target_queries`, title, `h1` and address. Set `target_queries` to get better ones: those phrases are always
  tried, while the others must be about that guide alone and have a word that most guides do not use. With the zip, an
  exported query at position `--near` or better that contains a target query adds its phrases to that guide.
- **`searched`** is the impressions of the exported queries that contain the phrase. Without it, the phrase is not
  proven useless: Search Console leaves most queries out.
- **Another product.** Fill in `entities`. A sentence that names one product is not offered to a guide about another; if
  it names none, its page's title, `h1`, address and target queries decide. The last line counts what was left out.
- **What is left out.** Pages that already link to the guide, the opening paragraph (the answer that gets quoted),
  headings, menus, `exclude_sources` of R13 and guides in another language.
- **`reword`** marks links whose text is in `generic_anchors`.
- **`frozen`** marks a page that `refresh` is measuring. Leave it until that ends.

There is no quota of links per page: add the ones that help the reader of that sentence. Search engines document that
link text should describe its page. How much one more internal link moves a position is not documented, so compare
positions some weeks later and expect other changes to be mixed in.

## Do the URLs the answers cite still work?

```bash
python3 -m geo_harness panel cited example/panel-sample.csv --config example/geo.json --live
```

It counts every URL of yours that the answers cite (`site.url` and `panel.own_domains`, subdomains included), once
per answer, grouped by host and language prefix. With `--live` it fetches each one with GET and says whether it
answers, redirects to another address, fails, or asks for a login (401 or 403, as an MCP endpoint does: it exists, it is not a page to fix). When half or more of your citations, and at least three, reach old or broken URLs, the
engines are reading an older version of the site: redirect each broken URL to its closest live page and get the
current URLs indexed before writing new pages. Without `--live` nothing is fetched.

## Let Claude fill its own rows

```bash
python3 -m geo_harness panel template --engines claude --asked sources,plain --config geo.json > panel.csv
python3 -m geo_harness panel collect panel.csv --config geo.json --max-usd 0.5
```

A subagent of your own session is not a buyer. It reads your project, your memory and your connectors, and any of
them can name your brand. `panel collect` asks each pending row (engine `claude`, mentions and cites blank) in its
own `claude -p` run, started in an empty temporary folder, with WebSearch and WebFetch as its only tools, in safe
mode (no CLAUDE.md of yours or the project's, no skills, plugins, hooks or MCP servers), no user settings and no
saved session. As a second guard it refuses to start when a CLAUDE.md sits in a folder above the temporary one;
point `TMPDIR` somewhere else. A run that takes over 10 minutes is reported as failed and its row stays pending. Each answer is saved word for word next to the CSV
(`<csv>-answers/`), and the row gets its sources, cites (any URL on your domains) and mentions (the brand or one of
`panel.aliases` as a whole word). When the prompt itself names the brand (brand questions), mentions stay blank: the answer repeats the name even when it says it found nothing. `notes` says the row was filled automatically: read the answer before trusting
mentions, because a brand named in a warning counts as named. `lost_reason`, `accuracy` and `wrong_claim` stay for
you. `--jobs` asks several at the same time (4 by default; each answer takes about a minute), `--limit` asks only the first rows, `--model` picks the model, `--out` writes elsewhere. ChatGPT, Gemini and
the rest are still filled by hand.

## Ask in two ways, and never average them

`panel collect` adds "List the URLs of the pages you used." to every prompt. That sentence changes the answer. On 23
December 2026 I asked Claude Code 12 questions: with it, 36 of 36 answers searched the web; without it, 6 of 24. A
panel that always asks for sources measures how you do when the engine searches, not how often it does.

`--asked sources,plain` writes both kinds of row. `asked` is recorded in each one, and `summary` prints two reports.
A blank `asked` counts as `sources`, because that is how `collect` asked before version 0.6.0. If you have a series
running, leave it as it is and add the plain rows as a second one.

## Where did the answer lose you?

From 0.6.0 `panel collect` also fills `searched` (0 or 1), `queries` (what Claude typed into its search) and `retrieved`
(the URLs it got back or opened). They come from the run's own events. With them, `panel gap` puts each lost answer in
one of three places:

| Stage | What happened | Where the work is |
|---|---|---|
| `no-search` | Answered from memory | Not on a page: nothing you publish this month changes that answer |
| `not-retrieved` | Searched, and your site was not in the results | Indexing, title and focus, or being on the sites it did find, which are listed |
| `not-cited` | Your page was in the results and was left out | The paragraph that answers that question |

For other engines, fill the three columns by hand when the app shows its searches, and leave them blank when it does
not. A blank is "unknown", never "did not search".

## Do your title and paragraphs match the real searches?

```bash
python3 -m geo_harness panel fanout example/panel-searches.csv --site example/site
```

It groups the searches of each question by the words they share, counts in how many answers each group comes back, and
holds the ones that repeat against your page: the most repeated one against the title, each one against its closest
paragraph. The page is the `expected_page`, else the one the searches found, else a guess by title.

It compares words, so it cannot see a synonym. Read the page before touching it. Engines word their searches
differently almost every time, and Google counts pages made for each variation as scaled content abuse: change a title
or a paragraph, never write a page or a section per search.

## How many times to ask

`panel template` asks each question 8 times. One study of four engines
([preprint](https://arxiv.org/abs/2604.07585)) needed at least 7 runs for brands and 8 for sources. Not appearing in 3
of 3 answers still fits appearing in more than half of them. With 12 questions and both ways of asking, that is 192
answers, about 5.4 USD at December 2026 prices. `summary` says so when a question was asked fewer times, and compares
the first date with the last one: up, down, or "no clear change" when the intervals overlap. Decide the number before
you start, not after seeing the result.

## Write the questions per market

A panel of translated questions measures the translation. Write each market's questions from scratch, the way a
buyer there would type them: the words, the currency, the local alternatives, the local regulator. Ask one person
from that market to read them. Set `market` on each prompt in `geo.json` (`us-en`, `ar-es`, `es-es`...) and keep a
market's prompts in one file per run, because answers change by country even in the same language.

Tag each prompt with `words`:

- `category`: the words of the category, the ones in your title ("best Markdown note app", "CRM for law firms").
- `buyer`: the words of the problem before the buyer knows the category ("my notes are a mess across three
  laptops", "I keep losing track of client emails").

The summary gives both rates side by side. A brand that wins category words and vanishes from buyer words has
pages written for people who already know what to search for. Keep about a third of the prompts in buyer words, and
never rewrite a prompt once the series has started: a new wording is a new prompt with a new id.

## Import one export at a time

```bash
python3 -m geo_harness metrics pages example/search-export.csv
python3 -m geo_harness metrics daily example/search-daily.csv
python3 -m geo_harness metrics bing-ai example/bing-ai.csv
python3 -m geo_harness metrics google-ai Performance-on-Search-Generative-AI-Features.zip
```

Use comma-separated UTF-8 CSVs with headers. Output is JSON. Dates use YYYY-MM-DD or US month/day/year
with an optional 12-hour timestamp. Counts are integers without thousands separators.

| Mode | Required columns | Meaning |
|---|---|---|
| pages | Page or Top pages, Clicks, Impressions | One row per URL, original keys retained |
| daily | Date, Clicks, Impressions | Property totals for observed dates only |
| google-ai | Page or Top pages, Clicks, Impressions | Search Console's generative AI export, with totals. Its file does not say it is one, so you have to |
| bing-ai | Date, Citations, Cited Pages | Total citations and mean of daily cited page counts |

Search exports also accept CTR, Avg. CTR and Position. Spanish headers include Páginas principales,
Clics, Impresiones, Posición and Fecha. Page exports without position work with refresh commands.
Duplicate keys fail, including local normalized paths in refresh inputs. Keep dimensions separate.
Missing rows in either refresh window prevent comparison. Report dates, filters and search surfaces
alongside the file. The CSV alone may omit them. Google AI features overlap the general search
report. Adding them double counts. Bing daily cited pages cannot identify unique URLs across dates.

## Who links to your competitors and not to you?

```bash
python3 -m geo_harness backlinks example/backlinks-quillpad.csv --panel example/panel-sample.csv --config example/geo.json
```

One export per competitor, and yours with `--own`. Bing Webmaster Tools gives them for any site, for free. The sites
that AI answers cite go first, then the ones that link to most competitors. I have not seen a real export of Bing's
report, and the guides disagree about its columns, so the reader accepts the names they give and prints the ones it
found when none fits. The domain counts are a sample: use them for `panel authority` only if every site comes from the
same tool on the same day.

## Compare publication weeks

```bash
python3 -m geo_harness cohorts example/cohorts.csv --as-of 2026-12-16
```

One row per published URL, grouped by Monday of publication week, language and experiment group.
Keep cohorts separate by source and market. Use the actual publication date. Enter `indexed_d14`
as 1 or 0 from the day-14 observation. Enter impressions and citations for the first 28 days
(publication day through day 27 inclusive) only when measured for that specific page. Do not
derive per-page observations from site-wide reports. A blank is unknown. A zero is a measured absence.

Each measure reports eligible pages old enough at the cutoff, observed pages with data, positive
pages and their fraction among observed pages. A null rate indicates no observations. Reconcile
missing measurements before comparing groups. A first impression is not an indexing timestamp.
