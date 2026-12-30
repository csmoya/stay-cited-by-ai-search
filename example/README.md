# Example: Acme Notes

A fictional note-taking app on `example.com`, written to exercise every offline rule. Nothing here is real: the
brand, the author (Ada Park), the competitors in the panel data and the profile URLs (on the reserved `example.org`
and `example.net` domains) are all made up.

```bash
python3 -m geo_harness check example/site            # finds geo.json in example/
python3 -m geo_harness panel summary example/panel-sample.csv --config example/geo.json
python3 -m geo_harness panel authority example/authority-sample.csv --config example/geo.json
```

## What each page is built to show

| Page | Passes | Planted to fail or warn |
|---|---|---|
| `/` | R10, R15 minimum (2 `sameAs`) | R15 target (4): advisory |
| `/guides/export-notes-to-markdown/` | Everything: the reference guide | |
| `/guides/export-notes-as-markdown-files/` | R11, R12 | T2: competes with the guide above (similarity 0.59); R13: only 1 prose link in; R17: two canonicals that disagree |
| `/guides/sync-notes-between-devices/` | R11 | R12: sitemap `lastmod` behind `dateModified`; R14: filler opener, 43-word first sentence, no `answer` class; R18: links to `/guides/old-pricing-plans/`, which no longer exists |
| `/guides/encrypt-your-notes/` | R12 | R9 `max-snippet:0`; R10 image without `alt`; R11 byline without a link; R13 its only inbound links sit in "related" blocks, which do not count; T1 67-character title; R16: a trailing comma in its FAQ block; R20: a Spanish alternate with no URL |
| `/guides/what-is-a-backlink-graph/` | Everything | R8: missing from `search-index.json` |
| `/guides/` | R17 | R19: no meta description (advisory) |
| `/drafts/new-editor/` | `noindex` and outside the sitemap, which G1 accepts | |

`published-pages.txt` is the inventory of what is "live": it still lists `/guides/old-pricing-plans/`, which no
longer exists on disk, so G3 blocks. Three guides cite no outside source (R25); the two clean ones cite the CommonMark spec. The coverage topic in `geo.json` has one sub-question that no page answers (C1).

`panel-sample.csv` is a filled panel (3 engines, 4 prompts, 2 repetitions, 2 dates, plus brand prompts) generated
with a fixed seed. `search-export.csv` is a search-console-style export to try `refresh register` with.
