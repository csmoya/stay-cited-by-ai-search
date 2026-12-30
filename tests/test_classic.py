import unittest

from geo_harness.live import classic

GOOD_HEADERS = {"strict-transport-security": "max-age=31536000; includeSubDomains", "x-frame-options": "DENY",
                "x-content-type-options": "nosniff", "referrer-policy": "strict-origin-when-cross-origin"}
PAGE = "<html><body><main><h1>Title</h1><p>{}</p></main></body></html>"


def report(score=0.95, lcp=1800, cls=0.02, tbt=50):
    return {"categories": {"performance": {"score": score}},
            "audits": {"largest-contentful-paint": {"numericValue": lcp}, "cumulative-layout-shift": {"numericValue": cls},
                       "total-blocking-time": {"numericValue": tbt}}}


class Headers(unittest.TestCase):
    def test_complete_set_passes(self):
        self.assertEqual(classic.header_problems("https://a.test/", 200, GOOD_HEADERS), [])

    def test_csp_frame_ancestors_replaces_x_frame_options(self):
        h = dict(GOOD_HEADERS, **{"content-security-policy": "frame-ancestors 'self'"})
        del h["x-frame-options"]
        self.assertEqual(classic.header_problems("https://a.test/", 200, h), [])

    def test_each_gap_is_named(self):
        problems = classic.header_problems("https://a.test/", 200, {"strict-transport-security": "max-age=300"})
        self.assertEqual(len(problems), 4)
        self.assertIn("Strict-Transport-Security", problems[0])

    def test_plain_http_needs_no_hsts_and_errors_are_reported(self):
        h = {k: v for k, v in GOOD_HEADERS.items() if k != "strict-transport-security"}
        self.assertEqual(classic.header_problems("http://a.test/", 200, h), [])
        self.assertEqual(classic.check_headers(["https://a.test/"], fetch=lambda u: (0, {})), ["https://a.test/: answered 0"])


class Render(unittest.TestCase):
    def test_same_text_passes(self):
        html = PAGE.format("word " * 300)
        self.assertIsNone(classic.render_verdict(html, html))

    def test_text_added_by_scripts_is_flagged(self):
        problem = classic.render_verdict(PAGE.format("short"), PAGE.format("word " * 300))
        self.assertIn("appear only after JavaScript", problem)

    def test_h1_added_by_scripts_is_flagged(self):
        raw = "<html><body><div id=app></div></body></html>"
        self.assertIn("h1 appears only after", classic.render_verdict(raw, PAGE.format("x")))

    def test_small_additions_are_tolerated(self):
        self.assertIsNone(classic.render_verdict(PAGE.format("word " * 300), PAGE.format("word " * 330)))

    def test_without_chrome_it_says_not_measured(self):
        original = classic.find_chrome
        classic.find_chrome = lambda: None
        try:
            problems, skipped = classic.check_render(["https://a.test/"])
        finally:
            classic.find_chrome = original
        self.assertEqual(problems, [])
        self.assertTrue(skipped.startswith("not measured"))

    def test_non_html_is_skipped(self):
        problems, _ = classic.check_render(["https://a.test/llms.txt"], fetch=lambda u: (200, b"# llms"),
                                           dump=lambda u: self.fail("should not render"))
        self.assertEqual(problems, [])

    def test_chrome_failure_is_not_a_pass(self):
        def boom(u):
            raise RuntimeError("crash")
        problems, _ = classic.check_render(["https://a.test/"], fetch=lambda u: (200, PAGE.format("x").encode()), dump=boom)
        self.assertIn("not measured", problems[0])


class Vitals(unittest.TestCase):
    def test_report_is_read(self):
        self.assertEqual(classic.vitals_from_report(report()), {"score": 95, "lcp_ms": 1800, "cls": 0.02, "tbt_ms": 50})

    def test_thresholds(self):
        self.assertEqual(classic.vitals_problems({"score": 90, "lcp_ms": 2500, "cls": 0.1, "tbt_ms": 200}), [])
        self.assertEqual(classic.vitals_problems({"score": 50, "lcp_ms": 3540, "cls": 0.125, "tbt_ms": 600}),
                         ["LCP 3540 ms (good is 2500 ms or less)", "CLS 0.125 (good is 0.1 or less)",
                          "TBT 600 ms (good is 200 ms or less)"])

    def test_mobile_and_desktop_per_page_and_text_files_skipped(self):
        calls = []
        lines, problems, skipped = classic.check_vitals(
            ["https://a.test/", "https://a.test/llms.txt"],
            measure=lambda u, d: calls.append((u, d)) or classic.vitals_from_report(report(lcp=3000 if not d else 900)))
        self.assertEqual(calls, [("https://a.test/", False), ("https://a.test/", True)])
        self.assertEqual(len(lines), 2)
        self.assertEqual(problems, ["https://a.test/ mobile: LCP 3000 ms (good is 2500 ms or less)"])
        self.assertIsNone(skipped)

    def test_without_lighthouse_it_says_not_measured(self):
        original = classic.find_lighthouse
        classic.find_lighthouse = lambda: None
        try:
            self.assertTrue(classic.check_vitals(["https://a.test/"])[2].startswith("not measured"))
        finally:
            classic.find_lighthouse = original


if __name__ == "__main__":
    unittest.main()
