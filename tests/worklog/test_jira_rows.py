import json
import unittest
from subprocess import CompletedProcess, TimeoutExpired
from unittest.mock import patch
from datetime import date

from tests.worklog.support import END, SITE, START, fixture, jira_client, jira_rows as j


class Rows(unittest.TestCase):
    def setUp(self):
        data = fixture()
        self.ticket = data["search"]["issues"][0]
        self.fields = self.ticket["fields"]
        self.logs = data["worklog"]["worklogs"]
        self.history = data["changelog"]["values"]
        self.ticket.update(no_pr=True, logs=self.logs, history=self.history)

    def plan(self, rows=(), other=(), start=START, end=END):
        return j.plan([self.ticket], "me", "Demo", SITE, start, end, rows, other)

    def test_dates_and_rounding(self):
        self.assertEqual(j.week_id(date(2025, 12, 29)), "2026-W01")
        self.assertEqual([j.rounded_points(n) for n in (600, 899, 900, 2700)], [0, 0, .5, 1])
        self.logs[1]["author"]["accountId"] = "other"
        self.logs[2]["started"] = "2026-12-13T16:00:00Z"
        self.assertEqual(j.my_week(self.logs, "me", END), [(START, 600)])

    def test_categories(self):
        for title, kind, category in [
            ("ReLease", "Bug", "部署"), ("規格", "Bug", "維護"),
            ("SPEC 文件", "Task", "規劃"), ("手冊", "Task", "文件"), ("API", "Task", "開發")
        ]:
            self.assertEqual(j.category(title, kind), category)

    def test_week_row(self):
        self.logs.append(self.logs[0])
        row, = self.plan()["add"]
        self.assertEqual(row, ["2026-12-07 (一)", "Demo", "規劃", "SUP-8 需求文件",
                               .5, "jira-worklog", f"https://{SITE}/browse/SUP-8",
                               "jira-worklog:123:2026-W50", False])
        self.assertEqual(self.plan([row])["skipped"][0]["reason"], "點數相同")
        self.assertEqual(self.plan([row, row])["pending"][0]["reason"], "重複 key")
        row[1] = "Another"
        self.assertEqual(len(self.plan([row])["add"]), 1)

    def test_tiny(self):
        del self.logs[1:]
        self.assertFalse(self.plan()["add"])
        self.assertIn("為 0", self.plan()["skipped"][0]["reason"])

    def test_point(self):
        self.logs.clear()
        row, = self.plan()["add"]
        self.assertEqual((row[0], row[4:6], row[7]), ("2026-12-07 (一)", [2, "jira"], "jira:123"))
        self.assertFalse(self.plan(other=[["Demo", "jira:123"]])["add"])
        self.fields["customfield_11100"] = 0
        self.assertEqual(self.plan([row])["differences"][0]["delta"], -2)
        self.fields["resolutiondate"] = "2026-12-13T16:00:00Z"
        self.assertFalse(self.plan()["add"])

    def test_same_week_source_change(self):
        self.ticket["logs"] = []
        point, = self.plan()["add"]
        self.ticket["logs"] = self.logs
        result = self.plan([point])
        self.assertFalse(result["add"])
        self.assertIn("核對來源", result["pending"][0]["reason"])

    def test_history(self):
        self.logs.clear()
        self.history[0]["items"][0]["from"] = "other"
        self.assertEqual(self.plan()["pending"][0]["reason"], "換過人")
        self.history.pop(0)
        self.history.append(self.history[0])
        self.assertEqual(self.plan()["pending"][0]["reason"], "重開過")

    def test_fin(self):
        self.ticket["key"] = "FIN-8"
        self.logs.clear()
        self.assertIn("未設定", self.plan()["pending"][0]["reason"])

    def test_parent(self):
        self.fields["subtasks"] = [{"key": "SUP-9"}]
        self.assertEqual(self.plan()["pending"][0]["reason"], "父票工時")
        self.fields["subtasks"] = []
        self.fields["issuetype"]["hierarchyLevel"] = 1
        self.assertFalse(self.plan()["add"])

    def test_linked(self):
        self.ticket["no_pr"] = False
        result = self.plan()
        self.assertFalse(result["add"])
        self.assertEqual(result["comparison"][0]["seconds"], 1800)

    def test_diff_and_cancel(self):
        row, = self.plan()["add"]
        self.logs[0]["timeSpentSeconds"] = 16800
        row[4] = 2
        for _ in range(2):
            result = self.plan([row])
            self.assertFalse(result["add"])
            self.assertEqual(result["differences"][0]["delta"], 3)
        self.assertEqual(row[4], 2)
        for value in ("", "未知", None):
            row[4] = value
            self.assertIsNone(self.plan([row])["differences"][0]["delta"])
        row[8] = True
        self.assertFalse(self.plan([row])["differences"])

    def test_partial(self):
        self.fields["resolutiondate"] = None
        self.logs.pop()
        self.logs[0]["timeSpentSeconds"] = 7200
        self.logs[1]["timeSpentSeconds"] = 3600
        today = START + j.DAY
        row, = self.plan(start=today, end=today)["add"]
        self.assertEqual(row[4], 3)
        self.assertFalse(self.plan(start=END)["add"])
        self.logs.clear()
        self.assertFalse(self.plan([row], start=today)["missing"])
        self.assertEqual(self.plan([row])["missing"][0]["key"], row[7])
        self.ticket["error"] = "HTTP 404"
        self.assertFalse(self.plan([row])["missing"])


    def test_incomplete_history(self):
        self.logs.clear()
        self.history.clear()
        self.assertIn("無法確認完成次數", self.plan()["pending"][0]["reason"])
        self.history.append({"items": [{"field": "resolution", "to": "1"}]})
        self.assertEqual(self.plan()["add"][0][4], 2)


def page(data, cursor=None):
    return dict(data=data, pageInfo=dict(hasNextPage=bool(cursor), nextCursor=cursor))


class Twg(unittest.TestCase):
    def setUp(self):
        f = fixture()
        ticket = f["search"]["issues"][0]
        self.issue = dict(ticket["fields"], key=ticket["key"], id=ticket["id"],
                          url=f"https://{SITE}/browse/SUP-8")
        self.search = {"data": {"issues": [self.issue]}}
        self.logs = f["worklog"]["worklogs"]
        self.history = f["changelog"]["values"]
        self.identity = dict(data=f["myself"])
        self.snapshot = {"rows": [], "other_points": []}
        self.env = {"WORKLOG_MEMBER": "Demo"}

    def replay(self, responses, start=START):
        def respond(cmd, **kwargs):
            self.assertEqual(cmd[:3], ["twg", "--mode", "agent"])
            self.assertEqual(cmd[-4:], ["-o", "json", "--output-summary", "none"])
            self.calls.append(cmd)
            item = next(stream)
            if isinstance(item, Exception):
                raise item
            if "error" in item:
                return CompletedProcess(cmd, 1, "", json.dumps(item))
            return CompletedProcess(cmd, 0, json.dumps(item), "")
        self.calls = []
        stream = iter(responses)
        with patch.object(jira_client.subprocess, "run", side_effect=respond):
            return j.run(start, start + 6 * j.DAY, self.snapshot, self.env)

    def test_no_weekly_results(self):
        empty = {"data": {"issues": []}}
        self.assertEqual(self.replay([self.identity, empty, empty]), j.report())
        self.assertEqual(len(self.calls), 3)

    def test_partial_response(self):
        self.snapshot["rows"] = [["", "Demo", "", "title", 1, "jira-worklog", "",
                                  "jira-worklog:123:2026-W50", False]]
        result = self.replay([self.identity, {"data": {"issues": []}, "errors": ["partial"]}])
        self.assertFalse(result["missing"])
        self.assertTrue(result["errors"])

    def test_disabled(self):
        for failure in [FileNotFoundError(), {"error": {"code": "TWG_AUTH_REQUIRED"}}]:
            self.assertEqual(self.replay([failure]), j.report(False))
            self.assertEqual(len(self.calls), 1)

    def test_abort(self):
        for failure in (TimeoutExpired("twg", 60), {"error": {"code": "TWG_NETWORK_ERROR"}},
                        {"error": {"code": "TWG_FORBIDDEN"}}):
            result = self.replay([self.identity, self.search, self.search, self.search, failure])
            self.assertIn("Jira 這次沒有查到", result["errors"][0]["reason"])
            self.assertFalse(result["add"])
            self.assertFalse(result["missing"])

    def test_pagination(self):
        logs = [dict(self.logs[0], id=str(i), timeSpentSeconds=360) for i in range(25)]
        result = self.replay([self.identity, page(self.search["data"], "next-query"),
                              {"data": {"issues": []}}, self.search, self.search,
                              page(logs[:20], "next-worklog"), page(logs[20:]),
                              page(self.history[:1], "next-history"), page(self.history[1:])])
        self.assertFalse(result["errors"])
        row, = result["add"]
        self.assertEqual(row[4], 2.5)
        self.assertEqual(row[6], self.issue["url"])
        self.assertEqual([c[c.index("--after")+1] for c in self.calls if "--after" in c],
                         ["next-query", "next-worklog", "next-history"])
        self.assertIn('worklogDate >= "2026-12-06"', self.calls[1][6])
        self.assertIn('resolved <= "2026-12-14"', self.calls[3][6])
        self.assertIn("development[pullrequests].all = 0", self.calls[4][6])
        self.assertIn("--started-after", self.calls[5])
        self.assertIn("--started-before", self.calls[5])

    def test_bad_cursor(self):
        for broken in ({"data": []}, {"data": [], "pageInfo": {"hasNextPage": True}},
                       page(self.logs[:1], "repeat")):
            result = self.replay([self.identity, self.search, self.search, self.search,
                                  page(self.logs[:1], "repeat"), broken])
            self.assertFalse(result["add"])
            self.assertIn("分頁", result["errors"][0]["reason"])

    def test_one_ticket_failure(self):
        first = dict(self.issue, id="124", key="SUP-9")
        search = {"data": {"issues": [first, self.issue]}}
        result = self.replay([self.identity, search, search, search,
                              {"error": {"code": "TWG_NOT_FOUND"}},
                              page(self.logs), page(self.history)])
        self.assertEqual(result["errors"][0]["issue"], "SUP-9")
        self.assertEqual(result["add"][0][7], "jira-worklog:123:2026-W50")

    def test_linked(self):
        result = self.replay([self.identity, self.search, self.search, {"data": {"issues": []}},
                              page(self.logs), page(self.history)])
        self.assertEqual(result["comparison"][0]["seconds"], 1800)
        self.assertFalse(result["add"])

    def test_two_week_replay(self):
        first = START - 7 * j.DAY
        self.issue["resolutiondate"] = first.isoformat() + "T09:00:00+0800"
        def run(start, logs):
            return self.replay([self.identity, self.search, self.search, self.search,
                                page(logs), page(self.history)], start)
        point, = run(first, [])["add"]
        self.assertEqual(point[4:6], [2, "jira"])
        self.snapshot["other_points"] = [[point[1], point[7]]]
        row, = run(START, self.logs)["add"]
        self.assertEqual(row[4:6], [.5, "jira-worklog"])
        self.snapshot["rows"] = [row]
        self.assertEqual(len(run(START, self.logs)["skipped"]), 1)
