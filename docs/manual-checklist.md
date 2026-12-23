# What no file check can see

These need your own accounts, so they stay on a list for a person. Go through it once when you set a site up, and the
measurements once a month.

## Once

- [ ] **Search Console: the site is included in Google's generative AI features.** Google asks for it before a site can
  appear in them ([guide](https://developers.google.com/search/docs/fundamentals/ai-optimization-guide)). No rule on
  files can tell, and with it off every page rule passes for nothing.
- [ ] **Bing Webmaster Tools: the site is verified.** It can import it from Search Console.
- [ ] **The pages you most want cited are indexed**, in both tools. An engine cannot cite what its search does not hold.

## Every month

- [ ] **Google generative AI report** (Search Console, Performance on Search generative AI features): export it and run
  `python3 -m geo_harness metrics google-ai EXPORT.zip`. It has clicks and impressions per page, never the question.
  Those clicks are already inside the general Search report, so do not add the two.
- [ ] **Search Console Insights**: it groups searches by topic with your share of impressions in each. The topics where
  the share is low are where Google links to someone else.
- [ ] **Bing AI Performance**: export the overview and run `python3 -m geo_harness metrics bing-ai EXPORT.csv`.
- [ ] **Links to your competitors** (Bing Webmaster Tools, Backlinks, any site): export one file per competitor and run
  `python3 -m geo_harness backlinks rival-a.csv rival-b.csv --own mine.csv --panel panel.csv`.
