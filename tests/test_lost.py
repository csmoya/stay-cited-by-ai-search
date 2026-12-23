"""Why answers are lost, what they get wrong, what they read instead, and whether your cited URLs still answer."""
import datetime
import unittest

from geo_harness import panel

CFG = {"engines": ["claude"], "personas": {}, "own_domains": ["docs.example.com"],
       "prompts": [{"id": 1, "prompt": "best note app", "market": "us-en", "words": "category"},
                   {"id": 2, "prompt": "my notes are a mess across three laptops", "words": "buyer"}],
       "brand_prompts": [{"id": "b1", "prompt": "What is Acme?", "market": "es-es"}]}


def row(pid="1", rep="1", mentions="0", cites="0", sources="", reason="", claim="", source="", words="", variant="base",
        engine="a", prompt="best note app", market="us-en"):
    return {"date": "2026-12-01", "engine": engine, "prompt_id": pid, "variant": variant, "repetition": rep,
            "market": market, "words": words, "prompt": prompt, "mentions": mentions, "cites": cites,
            "brands": "", "sources": sources, "accuracy": "", "lost_reason": reason, "wrong_claim": claim,
            "claim_source": source, "notes": ""}


class Template(unittest.TestCase):
    def test_market_and_words_travel_from_the_prompt_to_every_row(self):
        rows = panel.template(CFG, ["claude"], 2, ["base", "brand"], datetime.date(2026, 12, 1))
        self.assertEqual(list(rows[0]), panel.COLUMNS)
        first = [r for r in rows if r["prompt_id"] == "1"]
        self.assertEqual({(r["market"], r["words"]) for r in first}, {("us-en", "category")})
        self.assertEqual({(r["market"], r["words"]) for r in rows if r["prompt_id"] == "2"}, {("", "buyer")})
        self.assertEqual({r["market"] for r in rows if r["prompt_id"] == "b1"}, {"es-es"})

    def test_a_brand_prompt_with_the_same_id_keeps_its_own_labels(self):
        cfg = dict(CFG, brand_prompts=[{"id": 1, "prompt": "What is Acme?", "market": "es-es", "words": "buyer"}])
        rows = panel.template(cfg, ["claude"], 1, ["base", "brand"], datetime.date(2026, 12, 1))
        labels = {(r["variant"], r["prompt_id"]): (r["market"], r["words"]) for r in rows}
        self.assertEqual(labels[("base", "1")], ("us-en", "category"))
        self.assertEqual(labels[("brand", "1")], ("es-es", "buyer"))


class Labels(unittest.TestCase):
    def test_valid_labels_pass(self):
        rows = [row(reason="absent"), row(mentions="1", reason="named-not-picked"), row(cites="1", reason="cited-not-picked"),
                row(reason="open"), row(mentions="1", reason="misdescribed", claim="x"), row(words="buyer")]
        self.assertEqual(len(panel.answered(rows)), 6)

    def test_contradictions_are_errors(self):
        bad = {
            "words must be": row(words="keyword"),
            "lost_reason must be one of": row(reason="lost"),
            "absent contradicts": row(mentions="1", reason="absent"),
            "cited-not-picked contradicts": row(cites="0", reason="cited-not-picked"),
            "named-not-picked contradicts": row(mentions="0", reason="named-not-picked"),
            "misdescribed contradicts": row(mentions="1", reason="misdescribed"),
            "claim_source needs": row(source="https://x.example/"),
        }
        for message, r in bad.items():
            with self.subTest(message=message):
                with self.assertRaisesRegex(ValueError, f"row 2: .*{message.split()[-1]}"):
                    panel.answered([r])

    def test_absent_with_cites_blank_is_fine(self):
        self.assertEqual(len(panel.answered([row(cites="", reason="absent")])), 1)


class Duplicates(unittest.TestCase):
    def test_an_identical_repeat_is_dropped_and_a_different_one_is_an_error(self):
        first, other = row(), row(rep="2")
        warnings = []
        self.assertEqual(panel.unique_observations([first, other, dict(first)], warnings.append), [first, other])
        self.assertEqual(warnings, ["duplicate observation, rows 2 and 4"])
        with self.assertRaisesRegex(ValueError, "conflicting observations in rows 2 and 3"):
            panel.unique_observations([first, dict(first, mentions="1")])

    def test_rows_without_an_identity_are_left_to_answered(self):
        incomplete = row(rep="")
        self.assertEqual(panel.unique_observations([incomplete, dict(incomplete)]), [incomplete, incomplete])


class Summary(unittest.TestCase):
    def test_questions_count_once_however_many_repetitions(self):
        rows = [row(cites="1"), row(rep="2", cites="1"), row(pid="2", cites="0")]
        s, = panel.summary(rows)
        self.assertEqual((s["cited_questions"], s["questions"]), (1, 2))

    def test_without_prompt_id_the_prompt_text_names_the_question(self):
        rows = [dict(row(cites="1", prompt="a"), prompt_id=""), dict(row(rep="2", cites="1", prompt="b"), prompt_id=""),
                dict(row(rep="3", cites="1", prompt=""), prompt_id="")]
        s, = panel.summary(rows)
        self.assertEqual((s["cited_questions"], s["questions"]), (2, 2))

    def test_words_gap_reasons_and_claims_in_the_text(self):
        rows = [row(mentions="1", words="category"), row(rep="2", mentions="1", words="category"),
                row(pid="2", words="buyer", reason="absent"), row(pid="2", rep="2", words="buyer", reason="absent"),
                row(pid="b1", variant="brand", mentions="1", reason="misdescribed", claim="it is a bank",
                    source="https://wiki.example/Acme"),
                row(pid="b1", rep="2", variant="brand", mentions="1", claim="it is a bank")]
        words = {w["words"]: (w["mentions"], w["n_mentions"]) for w in panel.by_words(rows)}
        self.assertEqual(words, {"category": (2, 2), "buyer": (0, 2)})
        self.assertEqual(panel.lost_reasons(rows), [("absent", 2), ("misdescribed", 1)])
        self.assertEqual(panel.wrong_claims(rows), [{"claim": "it is a bank", "answers": 2,
                                                     "sources": [("https://wiki.example/Acme", 1), (None, 1)]}])
        text = panel.format_summary(rows)
        self.assertIn("buyer     n=2   mentions 0/2", text)
        self.assertIn("2  absent: brand neither named nor cited", text)
        self.assertIn("it is a bank · https://wiki.example/Acme (1), no source (1)", text)

    def test_nothing_extra_without_the_new_columns(self):
        text = panel.format_summary([row(mentions="1")])
        for heading in ("Category words", "Why answers", "What answers get wrong"):
            self.assertNotIn(heading, text)


class Gap(unittest.TestCase):
    OWN = {"example.com", "docs.example.com"}

    def test_pages_read_for_lost_questions_ranked_across_questions(self):
        rows = [
            row(reason="absent", sources="https://zeta.io/vs/acme;https://example.com/a;https://www.reddit.com/r/x/1"),
            row(rep="2", sources="https://zeta.io/vs/acme"),                       # mentions 0, no reason: lost
            row(rep="3", mentions="1", sources="https://won.example/"),            # named, no reason: not lost
            row(pid="2", prompt="p2", reason="open", sources="https://zeta.io/vs/acme;https://shop.io/products/x"),
            row(pid="3", prompt="p3", reason="absent"),                            # nothing cited
            row(pid="b1", variant="brand", reason="absent", sources="https://brand-only.example/"),
        ]
        gap = panel.lost_gap(rows, self.OWN)
        q1, q2, q3 = gap["questions"]
        self.assertEqual((q1["answers"], q1["reasons"]), (2, {"absent": 1}))
        self.assertEqual(q1["pages"], {"https://www.reddit.com/r/x/1": "forum", "https://zeta.io/vs/acme": "comparison"})
        self.assertEqual(q3["no_sources"], 1)
        self.assertEqual(gap["pages"][0], {"url": "https://zeta.io/vs/acme", "type": "comparison", "domain": "zeta.io",
                                           "questions": ["1", "2"]})
        self.assertNotIn("https://won.example/", [p["url"] for p in gap["pages"]])
        self.assertNotIn("https://brand-only.example/", [p["url"] for p in gap["pages"]])
        self.assertEqual(dict(gap["page_types"]), {"comparison": 2, "forum": 1, "product": 1})
        text = panel.format_gap(gap)
        self.assertIn("answered from memory", text)
        self.assertIn("    2  comparison  https://zeta.io/vs/acme", text)

    def test_no_lost_answers_says_how_to_record_them(self):
        self.assertIn("record lost_reason", panel.format_gap(panel.lost_gap([row(mentions="1")], self.OWN)))


class Cited(unittest.TestCase):
    OWN = {"example.com"}

    def test_own_citations_by_version_of_the_site_and_outcome(self):
        rows = [row(sources="https://example.com/blog/a;https://example.com/blog/a;https://other.io/"),
                row(rep="2", sources="https://www.example.com/es/guia/"),
                row(rep="3", sources="https://example.com/blog/a;https://docs.example.com/x")]
        routes = {"https://example.com/blog/a": (200, "https://example.com/guides/a/"),
                  "https://www.example.com/es/guia/": (200, "https://example.com/es/guia"),
                  "https://docs.example.com/x": (404, "https://docs.example.com/x")}
        data = panel.cited_own(rows, self.OWN, lambda u: routes[u])
        self.assertEqual([(e["url"], e["citations"], e["outcome"]) for e in data["urls"]],
                         [("https://example.com/blog/a", 2, "redirected"), ("https://docs.example.com/x", 1, "broken"),
                          ("https://www.example.com/es/guia/", 1, "ok")])
        self.assertEqual(data["sections"]["example.com/"], {"citations": 2, "redirected": 2})
        self.assertEqual(data["sections"]["example.com/es/"], {"citations": 1, "ok": 1})
        text = panel.format_cited(data)
        self.assertIn("redirected https://example.com/blog/a -> https://example.com/guides/a/", text)
        self.assertIn("3 of 4 citations reach old or broken URLs", text)

    def test_fragments_ports_and_www_are_the_same_page(self):
        rows = [row(sources="https://example.com#intro;https://example.com:443/a")]
        data = panel.cited_own(rows, self.OWN, lambda u: (200, u.replace("#intro", "/").replace(":443", "")))
        self.assertEqual({e["url"]: e["outcome"] for e in data["urls"]},
                         {"https://example.com#intro": "ok", "https://example.com:443/a": "ok"})
        self.assertEqual(panel.domain("https://user@WWW.Example.com:8080/x#y"), "example.com")
        self.assertEqual(panel.domain("example.com/path"), "example.com")

    def test_a_login_is_not_broken_and_one_dead_link_is_not_an_old_site(self):
        rows = [row(sources="https://app.example.com/mcp;https://example.com/old")]
        routes = {"https://app.example.com/mcp": (401, "https://app.example.com/mcp"),
                  "https://example.com/old": (404, "https://example.com/old")}
        data = panel.cited_own(rows, self.OWN, lambda u: routes[u])
        self.assertEqual({e["url"]: e["outcome"] for e in data["urls"]},
                         {"https://app.example.com/mcp": "sign-in", "https://example.com/old": "broken"})
        text = panel.format_cited(data)
        self.assertIn("sign-in    https://app.example.com/mcp (401)", text)
        self.assertNotIn("older version", text)

    def test_stage_says_where_the_answer_lost_you(self):
        cases = {"no-search": {"searched": "0"}, "not-retrieved": {"searched": "1", "retrieved": "https://notexample.com/"},
                 "not-cited": {"searched": "1", "retrieved": "https://docs.example.com/a;https://z.example/"},
                 None: {"searched": ""}}
        for want, extra in cases.items():
            with self.subTest(want=want):
                self.assertEqual(panel.stage(dict(row(), cites="0", **extra), {"example.com"}), want)
        self.assertIsNone(panel.stage({"searched": "1", "cites": "1"}, {"example.com"}))

    def test_gap_lists_who_was_found_instead(self):
        rows = [dict(row(), mentions="0", cites="0", lost_reason="", searched="1", retrieved=r)
                for r in ("https://rival.io/a;https://rival.io/b", "https://rival.io/a;https://example.com/")]
        gap = panel.lost_gap(rows, {"example.com"})
        self.assertEqual(gap["stages"], {"not-retrieved": 1, "not-cited": 1})
        self.assertEqual(gap["found_instead"], [("rival.io", 1)])

    def test_without_resolve_it_only_counts(self):
        data = panel.cited_own([row(sources="https://example.com/a")], self.OWN)
        self.assertNotIn("outcome", data["urls"][0])
        self.assertNotIn("old or broken", panel.format_cited(data))
        self.assertEqual(panel.format_cited(panel.cited_own([row()], self.OWN)), "No answer cites your own site.")


if __name__ == "__main__":
    unittest.main()
