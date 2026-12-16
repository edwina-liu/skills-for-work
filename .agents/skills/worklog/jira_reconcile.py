"""Reconcile GitHub candidates and the member's A:I history before adding rows."""
import re
from collections import defaultdict
from math import isfinite

TICKET = re.compile(r"(?<![A-Z0-9])([A-Z][A-Z0-9_]*-[1-9]\d*)(?![A-Z0-9])", re.I)
PR = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/[1-9]\d*", re.I)


def canonical(url):
    url = url.rstrip("/").lower()
    if not PR.fullmatch(url):
        raise ValueError("請提供完整的 GitHub PR 網址")
    return url


def tickets(text):
    return set(TICKET.findall(text.upper()))


def total(rows):
    try:
        amount = sum(float(str(row[4])) for row in rows)
        return amount if isfinite(amount) else None
    except ValueError:
        return None


def difference(current, row, reason):
    try:
        value = float(str(current))
    except ValueError:
        value = None
    if value is not None and not isfinite(value):
        value = None
    if value == row[4]:
        return None
    return dict(key=row[7], title=row[3], current=current, proposed=row[4],
                delta=None if value is None else row[4] - value, reason=reason)


def cancelled(row):
    return len(row) > 8 and str(row[8]).upper() == "TRUE"


class SheetHistory:
    """Compare planned rows against the member's current and previous weeks."""

    def __init__(self, rows, other_points, member, week):
        self.existing = defaultdict(list)
        for row in rows:
            if len(row) >= 8 and row[1] == member and str(row[7]).startswith(("jira:", "jira-worklog:")):
                self.existing[row[7]].append(row)
        self.previous = {key for name, key in other_points if name == member}
        self.unseen = {key for key in self.existing
                       if key.startswith("jira-worklog:") and key.endswith(":" + week)}

    def compare(self, row, reason, worklog_key, result, *, reconciled):
        key = row[7]
        old = self.existing.get(key, [])
        if len(old) > 1:
            result["pending"].append(dict(key=key, reason="重複 key"))
        elif old and cancelled(old[0]):
            result["skipped"].append(dict(key=key, reason="已取消"))
        elif row[5] == "jira" and key in self.previous:
            result["skipped"].append(dict(key=key, reason="其他週已記錄"))
        elif not reconciled and row[5] == "jira" and worklog_key in self.existing:
            result["pending"].append(dict(key=key, reason="已有同週工時列，需核對來源"))
        elif not reconciled and row[5] == "jira-worklog" and "jira:" + key.split(":")[1] in self.existing:
            result["pending"].append(dict(key=key, reason="已有同週 Point 列，需核對來源"))
        elif not old:
            result["add"].append(row)
        elif old[0][5] != row[5]:
            result["pending"].append(dict(key=key, reason="來源不符"))
        else:
            change = difference(old[0][4], row, reason)
            if change:
                result["differences"].append(change)
            else:
                result["skipped"].append(dict(key=key, reason="點數相同"))

    def report_missing(self, result, found_ids=None):
        for key in sorted(self.unseen):
            if found_ids is not None and key.split(":")[1] not in found_ids:
                continue
            old = self.existing[key]
            if len(old) != 1 or old[0][5] != "jira-worklog":
                result["pending"].append(dict(key=key, reason="重複 key 或來源不符"))
            elif not cancelled(old[0]):
                result["missing"].append(dict(key=key, title=old[0][3], reason="來源已無工時"))


class Matches:
    def __init__(self, data, member, week):
        self.week = week
        self.links = data["links"]
        self.log_ids = data["log_ids"]
        self.prs = {}
        self.hints = defaultdict(set)
        self.confirmed = defaultdict(set)
        self.separate = {}
        self.history = []
        self.lookup = set()
        self.hold = set()
        self.exclude = set()
        for pr in data["prs"]:
            row = pr["row"]
            url = canonical(row[6])
            if (row[1] != member or row[5] != "github" or row[7] != "github:" + row[6]
                    or url in self.prs):
                raise ValueError("PR 成員、來源或 key 有誤")
            self.prs[url] = row
            for key in tickets(row[3]) | tickets(pr["branch"]):
                self.hints[key].add(url)
                self.lookup.add(key)
        for key, link in self.links.items():
            if key != key.upper() or not TICKET.fullmatch(key):
                raise ValueError("票號格式錯誤")
            self.lookup.add(key)
            same = {canonical(u) for u in link["same"]}
            separate = {canonical(u) for u in link["separate"]}
            if same & separate:
                raise ValueError("PR 範圍衝突")
            self.separate[key] = separate
            self.confirmed[key] = same
            self.hints[key] -= separate | same
        if week in data["history"]:
            raise ValueError("歷史紀錄重複包含本週資料")
        for w, rows in {week: data["rows"], **data["history"]}.items():
            for row in rows:
                if len(row) < 8 or row[1] != member:
                    continue
                if row[5] in ("github", "manual", "ai", "jira", "jira-worklog"):
                    self.history.append((w, row))
                if w == week and row[5] in ("jira", "jira-worklog"):
                    issue_id = row[7].split(":")[1]
                    if not issue_id.isdigit():
                        raise ValueError("Jira key 格式錯誤")
                    self.lookup.add(issue_id)

    def related(self, issue):
        key = issue["key"]
        same, hints = self.confirmed[key], self.hints[key]
        related = []
        for w, row in self.history:
            if row[5] == "github":
                url = canonical(row[6])
                if key in tickets(row[3]) and url not in same | self.separate.get(key, set()):
                    hints.add(url)
                if url in same | hints:
                    related.append((w, row))
            elif row[5] in ("manual", "ai"):
                if key in tickets(row[3] + " " + row[6]) or row[6].lower() in same | hints:
                    related.append((w, row))
            elif row[7].split(":")[1:2] == [issue["id"]]:
                related.append((w, row))
        return related

    def hold_issue(self, key):
        self.hold.update(self.hints[key] | self.confirmed[key])

    def finish(self, result, found):
        for key in sorted(self.lookup - found):
            self.hold_issue(key)
            result["pending"].append(dict(issue=key, reason="查不到票或沒有權限"))
        for name, urls in (("hold_prs", self.hold), ("exclude_prs", self.exclude - self.hold)):
            result[name] = [row[6] for url, row in self.prs.items() if url in urls]

    def moves(self, related, weeks, result, issue):
        moved = False
        for w, old in related:
            if old[5] != "jira-worklog":
                continue
            ids = self.log_ids.get(old[7], [])
            for dest, entries in weeks.items():
                overlap = sorted(set(ids).intersection(entries))
                new_key = f"jira-worklog:{old[7].split(':')[1]}:{dest}"
                if cancelled(old) and set(overlap).issubset(self.log_ids.get(new_key, [])):
                    continue
                if w != dest and self.week in (w, dest) and overlap:
                    result["moves"].append(dict(issue=issue, from_week=w, to_week=dest,
                                                ids=overlap, original=old,
                                                seconds={x: sum(weeks.get(x, {}).values())
                                                         for x in (w, dest)}))
                    moved = True
        return moved

    @staticmethod
    def switch(result, key, previous, replacement):
        before = total([r for _, r in previous])
        result["switches"].append(dict(
            issue=key, previous=[dict(week=w, row=r) for w, r in previous],
            replacement=replacement, current=before,
            delta=None if before is None else replacement[4] - before,
        ))
        return True

    def fallback(self, key, related, active, result, pending):
        """Keep GitHub estimates unless an existing row or shared scope conflicts."""
        same, hints = self.confirmed[key], self.hints[key]
        urls = same | hints
        if len(same.intersection(self.prs)) > 1:
            return pending("多個 PR 涵蓋同一份工作，請確認是否共用同一筆預估點數")
        for week, row in related:
            if row[5] != "github" or canonical(row[6]) not in self.prs:
                continue
            if cancelled(row):
                return pending("這筆 PR 已取消，請確認原有紀錄")
            if week != self.week:
                return pending("其他週已記錄同一 PR")
        others = [(w, r) for w, r in active if r[5] != "github"]
        if urls and related and not active:
            return pending("已取消的工作不可重建")
        if urls and others:
            self.hold.update(urls)
            candidates = same.intersection(self.prs)
            if not hints and len(candidates) == 1 and len(others) == len(active):
                return self.switch(result, key, others, self.prs[next(iter(candidates))])
            return pending("請確認這個 PR 是否已透過其他來源計點")
        return bool(urls)

    def reconcile(self, issue, weeks, bucket, item, result):
        """Return True when the usual single-source append/update must stop."""
        key = issue["key"]
        related = self.related(issue)
        same, hints = self.confirmed[key], self.hints[key]
        urls = same | hints
        active = [(w, r) for w, r in related if not cancelled(r)]
        prior = [r for w, r in active if r[5] == "jira-worklog" and w != self.week]
        current = weeks.get(self.week, {})
        row = item[0] if bucket == "row" else None
        point = issue["fields"].get(issue["point_field"])
        info = dict(issue=key, seconds=sum(current.values()), point=point,
                    prs=[dict(url=u, points=self.prs[u][4] if u in self.prs else None)
                         for u in sorted(urls)])
        if bucket == "outside" and not urls.intersection(self.prs) and not (
                issue["full_week"] and any(w == self.week for w, _ in related)):
            return False
        if urls or not issue["no_pr"] or prior or weeks:
            result["comparison"].append(info)

        def pending(reason):
            self.hold.update(urls)
            result["pending"].append(dict(info, reason=reason))
            return True

        if self.moves(related, weeks, result, key):
            return pending("工時跨週移動，請一起確認兩週")
        if any(u in other for k, other in self.confirmed.items() if k != key for u in same):
            return pending("同一 PR 對應多張票，請拆分工作範圍")
        if len({(w, r[7]) for w, r in related}) != len(related):
            return pending("重複 key")
        if not weeks and issue["point_field"] and issue["point_field"] not in issue["fields"]:
            return pending("未取得已設定的 Point 欄位")
        if bucket == "pending" and (weeks or point is not None):
            return pending(item["reason"])
        if issue["full_week"] and bucket == "outside" and not urls and any(
                w == self.week and r[5] == "jira" for w, r in active):
            return pending("既有 Point 不再符合條件，請核對原列")
        if bucket == "outside" and not urls:
            return False
        if not row and not weeks and not issue["eligible_point"]:
            return self.fallback(key, related, active, result, pending)

        if hints or (not issue["no_pr"] and key not in self.links):
            pending("PR 明細或工作範圍未確認")
            if not current or any(r[5] == "github" for _, r in related):
                return True
        self.exclude.update(same)
        if row and row[5] == "jira" and (weeks or prior):
            recorded = {w: set(self.log_ids.get(r[7], [])) for w, r in active
                        if r[5] == "jira-worklog"}
            if (weeks and len(prior) == len(active) and recorded.keys() == weeks.keys()
                    and all(recorded[w] == ids.keys() for w, ids in weeks.items())):
                result["skipped"].append(dict(key=row[7], reason="其他週已按工時計點"))
                return True
            return pending("其他週已有工時紀錄，不再採計整張票的 Point")
        if not row:
            if bucket == "outside" and not any(r[5] in ("jira", "jira-worklog") for _, r in active):
                return pending("請確認 Jira 工時或完成日期落在哪一週")
            return False

        target = [(w, r) for w, r in related if r[7] == row[7]]
        if len(target) > 1:
            return pending("重複 key")
        if target and cancelled(target[0][1]):
            result["skipped"].append(dict(key=row[7], week=target[0][0], reason="已取消"))
            return True
        replacing_point = current and any(r[5] == "jira" for _, r in active)
        if not target and not prior and not replacing_point and any(
                cancelled(r) and (r[5] != "jira-worklog" or row[5] == "jira") for _, r in related):
            return pending("已取消的工作不可重建")
        if target and (target[0][0] != self.week or target[0][1][0][:10] != row[0][:10]):
            info.update(original=target[0][1], new_date=row[0], proposed=row[4])
            return pending("日期異動，請核對原列與新日期")

        if current:
            result["log_ids"][row[7]] = sorted(current)
            old_ids = self.log_ids.get(row[7])
            if target and old_ids and set(old_ids) != set(current):
                result["pending"].append(dict(info, reason="工時 ID 有異動，請確認備註",
                                              old_ids=old_ids, new_ids=sorted(current)))
            if any(not self.log_ids.get(old[7]) for w, old in related
                   if w != self.week and old[5] == "jira-worklog"):
                return pending("缺少歷史工時 ID，請先確認工時是否移到其他週")
            amount = total(prior + [row])
            info["cumulative"] = amount
            if amount is not None and type(point) in (int, float):
                info["over_estimate"] = amount - point

        previous = [(w, r) for w, r in active if r[7] != row[7] and
                    (r[5] != "jira-worklog" or w == self.week)]
        if current and issue.get("reopens") and any(r[5] == "jira" for _, r in previous):
            # A recorded Point covers the original delivery, not subsequent repairs.
            points = [r for _, r in previous if r[5] == "jira"]
            if len(points) != 1 or not any(
                    t and points[0][0][:10] <= t.date().isoformat() and t <= issue["first_start"]
                    for t in issue["reopens"]):
                return pending("請核對重開時間與既有 Point 涵蓋的工時")
            previous = [(w, r) for w, r in previous if r[5] != "jira"]
        if previous:
            if target:
                return pending("已有多筆紀錄，請確認是否重複計點")
            return self.switch(result, key, previous, row)
        return False
