# geo.json

Everything specific to a site lives in one JSON file. The checks look for `geo.json` next to the site folder, then
in its parent, then in the current directory; `--config PATH` overrides that. Every key is optional and is merged
over the defaults in [`geo_harness/config.py`](../geo_harness/config.py). Keys that start with `_` are comments.
Relative paths inside the file are resolved from the file's own directory.

[`example/geo.json`](../example/geo.json) is a complete, working example.

## Site and authorship

| Key | Type | Default | Used by |
|---|---|---|---|
| `site.url` | string | `https://example.com` | Everything: turns absolute URLs into paths, checks the robots.txt Sitemap host |
| `site.brand` | string | `""` | R2 (llms.txt names it), `profiles` (each profile names it) |
| `site.confused_with` | list of strings | `[]` | R2 (llms.txt must say the site is not each of these), `profiles` (flags mentions) |
| `author.name` | string or null | `null` | R11: must be visible on every article |
| `author.page` | path or null | `null` | R11: every article must link to it, outside menus and footers |
| `author.pages` | path prefix or null | `null` | R11 on a site with several authors: the section where author pages live (`/author/`). Use it instead of `name` and `page` |
| `article_types` | list | `Article`, `BlogPosting`, `TechArticle`, `NewsArticle` | R11, R12, R13: which JSON-LD types count as an article |
| `products` | list of `{prefix}` or of prefixes | `[]` | R21-R23: a page under a prefix is a product page (the prefix itself is the category index). Pages that declare a `Product` in JSON-LD are product pages anyway |

## Guides

"Guides" are the pages you write to be cited: how-tos, explainers, comparisons. R13, R14, T1, T2 and C1 judge them.

| Key | Type | Default | Meaning |
|---|---|---|---|
| `guides` | list of `{prefix, lang}` | `[{"prefix": "/guides/", "lang": "en"}]` | A page is a guide if its path starts with a prefix (the prefix itself is the section index, not a guide). `lang` keeps T2 from comparing pages in different languages |
| `ignore_link_classes` | list | `related`, `next`, `breadcrumbs` | Links inside elements with these classes are navigation, not prose (R11, R13, C1). `nav`, `header`, `footer` and `aside` are always ignored, except that R11 accepts a byline in the `header` or an `aside` of the article |
| `ignore_paths` | list | `[]` | Folders in the site directory that are never published (a local preview, a build cache), as paths from the root closed with a slash: `"/_review/"`. Pages under them are not pages of the site for any rule. Not for hiding a published page from a rule |
| `hidden_classes` | list | `[]` | Classes your stylesheet hides (`display: none`). R10 uses them to tell a hidden `h1`, because the checks do not read CSS |
| `title_suffix` | string | `""` | Removed from `<title>` before T1 and T2 (e.g. `" \| Acme Notes"`) |
| `target_queries` | `{path: query}` or `{path: {query, also}}` | `{}` | T1 (the title must contain the query's words), T2 (two pages with the same query always clash). `also` lists other searches that land on the page: `queries` matches them, the title need not contain them. Keys starting with `_` are notes |
| `entities` | list | `[]` | Product or tool names. T2 only compares pages that name the same entities, or where one names none. `links` does not offer a sentence about one to a guide about another |
| `reviewed_pairs` | list of `{pair: [a, b], why}` | `[]` | T2 pairs a person reviewed and kept on purpose. Write the reason. Any other shape is an error, not a silent skip |
| `planned` | path to a JSON file | `null` | Guides written but not published yet, as `[{path, title, h1}]`. T2 compares them too, so a clash shows before the day the page goes out. Generate the file from wherever you keep your schedule. A planned path that is already on disk is ignored: the published page wins |
| `coverage` | `{topic: {pages: [...], subquestions: {name: [regex...]}}}` | `{}` | C1 |

## Rules

`rules.<ID>` holds `level` (`block`, `warn` or `off`) and the rule's parameters. Overriding one key keeps the others.

| Rule | Parameters (default) |
|---|---|
| R2 | `must_contain` (`[]`): regexes llms.txt must match |
| R3 | `must_contain` (`[]`) |
| R4 | `must_contain` (`["OAuth"]`) |
| R6 | `mcp_url` (`null`): the endpoint the server card must mention |
| R7 | `all_pages` (`false`): require `index.md` next to every page, not only the home page |
| R8 | `path` (`"search-index.json"`) |
| R9 | `data_nosnippet` (`"review"`): `"block"` makes a `data-nosnippet` section a blocking issue instead of a review |
| R10 | `min_words` (`100`) |
| R11 | `min_author_words` (`30`): what the author page must say, menus excluded |
| R12 | `exclude` (`[]`): path prefixes whose pages are not judged, such as a changelog kept out of the sitemap on purpose |
| R13 | `min_inbound` (`2`), `exclude_sources` (`[]`): path prefixes whose links do not count (changelogs, news), `generic_anchors` (English and Spanish defaults): link texts that say nothing about their page. Your list replaces the default |
| R14 | `max_first_sentence_words` (`35`), `answer_class` (`null`), `filler_openers` (`welcome`, `in this guide`, `in this article`, `in this post`) |
| R15 | `min_sameas` (`2`, blocks), `target_sameas` (`4`, advisory) |
| R18 | `ignore` (`["/cdn-cgi/"]`): path prefixes that are not in the folder on purpose (an app, a proxy) |
| G3 | `inventory` (`null`): file path or URL with the indexable paths that are live today, one per line (`python3 -m geo_harness inventory` writes it). A list that also holds noindex pages makes G3 report them as newly noindex. An empty inventory falls back to the live sitemap; `first_publish` (`false`) allows an empty one before the first publication (remove it afterwards) |
| R22 | `min_specs` (`3`) |
| R23 | `min_questions` (`1`) |
| R25 | `min_sources` (`1`): outside hosts a guide or article links to from its prose; `exclude` (`[]`): path prefixes whose pages are not judged (changelogs, news) |
| T1 | `max_length` (`60`) |
| T2 | `block_at` (`0.45`), `warn_at` (`0.25`) |

Default levels are listed in [`rules.md`](rules.md) and by `python3 -m geo_harness rules`.

## Live checks

| Key | Type | Meaning |
|---|---|---|
| `live.samples` | list of paths | Pages `bots` fetches on `site.url` |
| `live.extra_hosts` | `{host: [paths]}` | More hosts to check (an app subdomain, docs) |
| `live.profiles` | list of `{id, url, type, sameas?}` | `type` is `sameAs` (must appear in the home page's sameAs; `sameas` overrides the URL expected there, e.g. when `url` is an API endpoint) or `directory` (checked for a link back only) |
| `live.articles` | `{absolute URL: {h1, phrase}}` | For sampled guides: the exact visible `h1` and a distinctive sentence of the body that bots must receive. A page of the same size with the wrong content (a login wall, a cookie page) fails. Update both when the guide changes |

## Panel

| Key | Meaning |
|---|---|
| `panel.engines` | Default engines for `panel template` |
| `panel.prompts` | `[{id, prompt}]`, category questions. Optional `expected_page` sets the target path for `panel urls`; optional `market` (`us-en`, `ar-es`...) and `words` (`category` or `buyer`) are copied to every row by `panel template` |
| `panel.brand_prompts` | `[{id, prompt}]`, brand questions, optionally with `expected_page` and `market` |
| `panel.personas` | `{name: prefix}`, a sentence prepended to every prompt for that variant |
| `panel.own_domains` | Excluded from the cited-sources ranking; with `site.url`, what `panel cited` and `panel gap` count as yours (subdomains included) |
| `panel.aliases` | Other names of the brand for `panel collect` to recognise in an answer (`site.brand` always counts) |
| `panel.relevance_terms` | Words of your category. `panel relevance LINKS.csv` (columns `url,title`) scores each page that links to you or mentions you by how many of them its title and URL carry |
| `panel.collect_suffix` | Text `panel collect` appends to every prompt (default: a request to list the URLs used). Keep it fixed once the series starts. To also measure without it, add rows with `asked` set to `plain` (`panel template --asked sources,plain`) instead of changing this |

Keep the prompt text identical between runs. Changing a word changes the answers, and the series stops being
comparable.

## Refreshes

| Key | Default | Meaning |
|---|---|---|
| `refreshes.log` | `refreshes.jsonl` | Append-only log |
| `refreshes.measure_after_days` | `60` | A refreshed page is frozen this long before it is measured |
| `refreshes.control_days` | `90` | Controls are frozen this long |
| `refreshes.min_impressions` | `30` | Below this in any window, a result is flagged as noise |
| `refreshes.substantial_change` | `0.30` | Word-count change from which a refresh counts as substantial |
