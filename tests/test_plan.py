"""The weekly plan: which moves it proposes, which it holds, and how it judges the ones already done."""
import contextlib
import datetime
import io
import json
import unittest

from geo_harness import cli, panel, plan
from tests.helpers import SiteCase, page
from tests.test_lost import row
from tests.test_queries import CSV as SEARCHES

TODAY = datetime.date(2026, 12, 22)
OWN = {"example.com"}
CFG = {"prompts": [{"id": 3, "prompt": "p3", "expected_page": "/guides/three/"}]}
DIRECTORY, LISTICLE = "https://glama.ai/mcp/servers/x", "https://zeta.io/best-apps/"


def path(url):
    return url.removeprefix("https://example.com") if url.startswith(("https://example.com/", "/")) else None


def build(rows, **kw):
    kw.setdefault("today", TODAY)
    return plan.build(kw.pop("results", []), rows, CFG, OWN, path, **kw)


def ids(data):
    return [m["id"] for m in data["moves"]]


def on(date, **kw):
    return dict(row(**kw), date=date)


def approve(m, done=None):
    return dict(m, approved=True, done=done)


class Moves(unittest.TestCase):
    def test_only_the_latest_answers_of_each_series_count(self):
        rows = [on("2026-12-01", reason="absent", sources=DIRECTORY), on("2026-12-08", mentions="1"),
                on("2026-12-01", engine="b", reason="absent", sources=LISTICLE)]  # engine b was not asked again
        self.assertEqual(ids(build(rows)), ["elsewhere:listicle"])

    def test_pages_of_others_are_grouped_by_type_and_competitors_left_out(self):
        rows = [row(reason="absent", sources=f"{DIRECTORY};https://example.com/blog/a;https://zeta.io/pricing"),
                row(pid="2", sources=f"{DIRECTORY};https://glama.ai/other"), row(pid="4", sources=LISTICLE)]
        first, second = build(rows)["moves"]
        self.assertEqual((first["id"], first["where"], first["pages"]),
                         ("elsewhere:directory", "elsewhere", [DIRECTORY, "https://glama.ai/other"]))
        self.assertEqual([q["id"] for q in first["questions"]], ["1", "2"])
        self.assertIn("2 of 3 answers", first["evidence"])
        self.assertEqual(second["id"], "elsewhere:listicle")

    def test_each_reason_points_at_the_right_page(self):
        rows = [row(cites="1", mentions="1", reason="cited-not-picked", sources="https://example.com/guides/one/"),
                row(pid="3", cites="1", mentions="0", sources="https://example.com/guides/one/"),  # no label, but cited
                row(pid="5", reason="open")]
        moves = {m["id"]: m for m in build(rows)["moves"]}
        self.assertEqual(set(moves), {"page:cited-not-picked:/guides/one/", "page:cited-not-picked:/guides/three/", "page:open:5"})
        self.assertIn("cite /guides/one/ instead", moves["page:cited-not-picked:/guides/three/"]["evidence"])
        self.assertEqual(moves["page:open:5"]["pages"], [])

    def test_brand_questions_and_wrong_facts(self):
        rows = [row(pid="b1", variant="brand", reason="absent", sources=DIRECTORY),
                row(pid="b2", variant="brand", mentions="1", claim="is a bank", source="https://wiki.example/Acme"),
                row(pid="b3", variant="brand", mentions="1", claim="has no price", source="https://example.com/pricing/"),
                row(pid="b4", variant="brand", mentions="1", claim="is new")]
        moves = {m["id"]: m for m in build(rows, brand="Acme")["moves"]}
        self.assertEqual(set(moves), {"brand:identity", "brand:is a bank", "brand:has no price", "brand:is new"})
        self.assertIn("1 of 4", moves["brand:identity"]["evidence"])
        self.assertEqual({k: (m["where"], m["pages"]) for k, m in moves.items() if k != "brand:identity"},
                         {"brand:is a bank": ("elsewhere", ["https://wiki.example/Acme"]),
                          "brand:has no price": ("your site", ["/pricing/"]), "brand:is new": ("your site", [])})

    def test_one_of_each_kind_before_a_second_of_any(self):
        rows = [row(reason="absent", sources=f"{DIRECTORY};{LISTICLE}"), row(pid="2", reason="absent", sources=DIRECTORY),
                row(pid="5", reason="open")]
        self.assertEqual(ids(build(rows)), ["page:open:5", "elsewhere:directory", "elsewhere:listicle"])
        data = build(rows, top=2)
        self.assertEqual((ids(data), data["left_out"]), (["page:open:5", "elsewhere:directory"], 1))

    def test_the_kind_comes_second_to_the_place_within_it(self):
        rows = [row(pid="4", reason="open"), row(pid="5", reason="open"), row(reason="absent", sources=DIRECTORY)]
        self.assertEqual([m["kind"] for m in build(rows)["moves"]], ["page", "elsewhere", "page"])

    def test_a_brand_taken_for_another_is_an_identity_problem(self):
        rows = [dict(row(pid="b1", variant="brand", mentions="1"), accuracy="confused")]
        self.assertEqual(ids(build(rows)), ["brand:identity"])

    def test_answers_from_memory_are_counted(self):
        rows = [row(reason="absent"), row(pid="2", reason="absent"), row(pid="4", reason="absent", sources=DIRECTORY)]
        data = build(rows)
        self.assertEqual(data["based_on"]["from_memory"], 2)
        self.assertIn("2 answer(s) without the brand cited nothing", plan.format_plan(data))

    def test_urls_keep_their_case(self):
        rows = [row(reason="absent", sources="https://videos.example/watch?v=aBc"),
                row(pid="2", cites="1", reason="cited-not-picked", sources="https://example.com/Guides/One/")]
        self.assertEqual({u for m in build(rows)["moves"] for u in m["pages"]}, {"https://videos.example/watch?v=aBc", "/Guides/One/"})

    def test_titles_need_enough_impressions(self):
        q = {"query": "q", "clicks": 0, "impressions": 30, "position": 9.0, "guide": "/guides/one/", "match": "target",
             "title_problems": ["too long"]}
        self.assertEqual(ids(build([], review={"close": [q]})), ["title:/guides/one/"])
        self.assertEqual(ids(build([], review={"close": [dict(q, impressions=29)]})), [])


class Held(unittest.TestCase):
    ROWS = [row(cites="1", reason="cited-not-picked", sources="https://example.com/guides/one/")]

    def test_a_frozen_page_is_not_proposed(self):
        data = build(self.ROWS, frozen={"/guides/one/": "control until day 90"})
        self.assertEqual(ids(data), [])
        self.assertIn("control until day 90", data["held"][0]["why"])

    def test_approved_or_recent_moves_are_held_until_day_30(self):
        move, = build(self.ROWS)["moves"]
        for past, held in ((move, False), (approve(move), True), (approve(move, "2026-11-23"), True),
                           (approve(move, "2026-11-22"), False)):
            with self.subTest(done=past["done"], approved=past["approved"]):
                self.assertEqual(bool(build(self.ROWS, past=[past])["held"]), held)

    def test_another_move_on_the_same_page_waits_too(self):
        move, = build(self.ROWS)["moves"]
        other = approve(dict(move, id="title:/guides/one/"), "2026-12-20")
        self.assertIn("title:/guides/one/ was done", build(self.ROWS, past=[other])["held"][0]["why"])
        elsewhere = approve(dict(move, id="title:/guides/two/", pages=["/guides/two/"]), "2026-12-20")
        self.assertEqual(build(self.ROWS, past=[elsewhere])["held"], [])


class FollowUp(unittest.TestCase):
    """Question 1 is what the move worked on, question 2 is the control."""
    MOVE = {"id": "elsewhere:directory", "kind": "elsewhere", "pages": [], "queries": [], "approved": True,
            "done": "2026-11-01", "questions": [{"id": "1", "brand": False, "prompt": "p"}]}

    def series(self, date, pid, won, n=10, **kw):
        return [on(date, pid=pid, rep=str(i), mentions="1" if i < won else "0", reason="" if i < won else "absent", **kw)
                for i in range(n)]

    def verdict(self, rows, **kw):
        item, = plan.follow_up([dict(self.MOVE, **kw)], rows)
        return item

    def test_a_rise_the_untouched_questions_do_not_share(self):
        rows = (self.series("2026-11-01", "1", 0) + self.series("2026-12-01", "1", 9)
                + self.series("2026-11-01", "2", 2) + self.series("2026-12-01", "2", 3))
        got = self.verdict(rows)
        self.assertEqual((got["verdict"], got["answers"]["before"], got["answers"]["after"]), ("up", (0, 10), (9, 10)))
        self.assertEqual((got["untouched"]["before"], got["untouched"]["after"]), ((2, 10), (3, 10)))

    def test_a_rise_everyone_shares_is_not_the_move(self):
        rows = [r for q in "12" for r in self.series("2026-11-01", q, 0) + self.series("2026-12-01", q, 9)]
        self.assertIn("probably the engines", self.verdict(rows)["verdict"])

    def test_a_fall_is_said(self):
        rows = self.series("2026-11-01", "1", 10) + self.series("2026-12-01", "1", 0)
        self.assertTrue(self.verdict(rows)["verdict"].startswith("down"))

    def test_only_series_seen_before_and_after_are_counted(self):
        rows = (self.series("2026-11-01", "1", 0) + self.series("2026-12-01", "1", 9)
                + self.series("2026-12-01", "1", 10, engine="new") + self.series("2026-11-01", "1", 0, engine="old"))
        got = self.verdict(rows)["answers"]
        self.assertEqual((got["before"], got["after"]), ((0, 10), (9, 10)))

    def test_a_right_answer_with_a_wrong_fact_is_not_a_win(self):
        r = dict(row(pid="b1", variant="brand", mentions="1", claim="is a bank"), accuracy="correct")
        self.assertIs(plan._won(r), False)
        self.assertIs(plan._won(dict(r, wrong_claim="")), True)

    def test_small_changes_and_early_ones_are_not_judged(self):
        before = self.series("2026-11-01", "1", 1)
        self.assertEqual(self.verdict(before + self.series("2026-12-01", "1", 4))["verdict"], "no clear change")
        self.assertEqual(self.verdict(before + self.series("2026-11-30", "1", 9))["verdict"], "too early (day 29 of 30)")

    def test_an_engine_seen_only_after_the_move_is_not_a_change(self):
        rows = self.series("2026-11-01", "1", 0) + self.series("2026-12-01", "1", 10, engine="new")
        got = self.verdict(rows)
        self.assertIsNone(got["answers"]["change"])
        self.assertIn("no answers to compare", got["verdict"])

    def test_brand_questions_are_judged_by_their_facts_and_against_brand_questions(self):
        def brand(date, pid, accuracy):
            return [dict(on(date, pid=pid, rep=str(i), variant="brand", mentions="1"), accuracy=accuracy) for i in range(10)]
        rows = (brand("2026-11-01", "1", "confused") + brand("2026-12-01", "1", "correct")
                + self.series("2026-11-01", "2", 0) + self.series("2026-12-01", "2", 9))
        got = self.verdict(rows, questions=[{"id": "1", "brand": True, "prompt": "p"}])
        self.assertEqual(got["verdict"], "up, with no untouched questions to compare against")

    def test_unread_answers_and_shared_questions_are_said(self):
        rows = self.series("2026-11-01", "1", 0) + self.series("2026-12-01", "1", 10)
        twin = dict(self.MOVE, id="page:open:1")
        text = plan.follow_up([self.MOVE, twin], rows)[0]["verdict"]
        self.assertIn("read those answers", text)
        self.assertIn("page:open:1 aimed at the same questions", text)

    def test_what_nobody_did_is_not_judged(self):
        self.assertEqual(self.verdict([], done=None)["verdict"], "approved, not done")
        self.assertEqual(plan.follow_up([dict(self.MOVE, approved=False, done=None)], []), [])


class Command(SiteCase, unittest.TestCase):
    def run_plan(self, root, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["plan", str(root), *argv, "--today", "2026-12-22"])
        return code, out.getvalue() + err.getvalue()

    def site(self):
        lines = [",".join(panel.COLUMNS)] + [",".join(row(reason="absent", sources=DIRECTORY).get(c, "") for c in panel.COLUMNS)]
        return self.site_dir({"index.html": page(), "panel.csv": "\n".join(lines) + "\n", "q.csv": SEARCHES,
                              "guides/md/index.html": page(title="Notes"),
                              "geo.json": json.dumps({"site": {"url": "https://example.com", "brand": "Acme"},
                                                      "target_queries": {"/guides/md/": "export notes markdown"}})})

    def test_a_plan_is_saved_approved_and_followed(self):
        root = self.site()
        saved = str(root / "plan.json")
        code, text = self.run_plan(root, str(root / "panel.csv"), "--queries", str(root / "q.csv"), "--save", saved)
        self.assertEqual(code, 0)
        for expected in ("On your site:", "Elsewhere", "Get listed", "Rewrite the title", "Fix what blocks"):
            self.assertIn(expected, text)
        data = json.loads((root / "plan.json").read_text())
        self.assertEqual({(m["approved"], m["done"]) for m in data["moves"]}, {(False, None)})
        for m in data["moves"]:
            m.update(approved=True, done="2026-12-20")
        (root / "done.json").write_text(json.dumps(data))
        code, text = self.run_plan(root, str(root / "panel.csv"), "--queries", str(root / "q.csv"), "--previous", str(root / "done.json"))
        self.assertEqual(code, 0)
        self.assertIn("'export notes markdown' position 6.2 -> 6.2", text)
        self.assertIn("elsewhere:directory was done on 2026-12-20", text)
        self.assertIn("Fix what blocks", text)  # still blocked, so still proposed

    def test_a_saved_plan_is_never_overwritten(self):
        root = self.site()
        (root / "plan.json").write_text("mine")
        code, _ = self.run_plan(root, "--save", str(root / "plan.json"))
        self.assertEqual((code, (root / "plan.json").read_text()), (2, "mine"))

    def test_unusable_plans_say_why(self):
        root = self.site()
        move = {"id": "x", "kind": "page", "pages": [], "queries": [], "questions": [], "approved": False, "done": None}
        for change, message in (({"done": "2026-12-01"}, "nobody approved"), ({"approved": "yes"}, "true or false"),
                                ({"approved": True, "done": "2026-12-23"}, "future"), ({"questions": [{}]}, "not a usable plan")):
            with self.subTest(message=message):
                (root / "old.json").write_text(json.dumps({"moves": [dict(move, **change)]}))
                code, text = self.run_plan(root, "--previous", str(root / "old.json"))
                self.assertEqual(code, 2)
                self.assertIn(message, text)

    def test_a_move_done_today_is_valid(self):
        root = self.site()
        move = {"id": "x", "kind": "page", "pages": [], "queries": [], "questions": [], "approved": True, "done": "2026-12-22"}
        (root / "old.json").write_text(json.dumps({"moves": [move]}))
        self.assertEqual(self.run_plan(root, "--previous", str(root / "old.json"))[0], 0)

    def test_without_a_panel_it_says_so(self):
        self.assertIn("No AI answers given", self.run_plan(self.site())[1])


class Site(SiteCase, unittest.TestCase):
    def test_blocking_checks_are_one_move_that_names_frozen_pages(self):
        from geo_harness.rules import run
        ctx = self.ctx({"index.html": page(), "guides/a/index.html": page(robots="nosnippet")})
        results = run(ctx, ["R9", "R14"])
        move, = plan.site_moves(results, {"/guides/a/": "why"})
        self.assertIn("R9", move["evidence"])
        self.assertIn("/guides/a/", move["do"])
        self.assertEqual(plan.site_moves(run(ctx, ["R14"]), {}), [])


if __name__ == "__main__":
    unittest.main()
