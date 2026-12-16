"""Plan Jira rows for one Taipei ISO week. Never write to Sheets."""
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from math import isfinite

import jira_client
from jira_reconcile import Matches, SheetHistory

TAIPEI = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
POINT_FIELDS = {"SUP": "customfield_11100"}


def local_time(value):
    # Older Python versions require a colon in Jira offsets such as +0800.
    value = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", value)
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("缺少時區")
    return stamp.astimezone(TAIPEI)


def local_day(value):
    return local_time(value).date()


def reopen_times(issue):
    """A missing timestamp means we cannot separate repairs from the original work."""
    completions = 0
    times = []
    for event in issue["history"]:
        for change in event["items"]:
            if (change.get("fieldId") or change.get("field")) != "resolution":
                continue
            if change.get("to"):
                completions += 1
            elif change.get("from"):
                times.append(local_time(event["created"]) if event.get("created") else None)
    if completions > len(times) + 1:
        return [None]
    return times


def monday(day):
    return day - DAY * day.weekday()


def week_id(day):
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02}"


def work_key(issue_id, day):
    return f"jira-worklog:{issue_id}:{week_id(day)}"


def rounded_points(seconds):
    return ((seconds + 900) // 1800) / 2


def category(title, issue_type):
    text = title.lower()
    if any(word in text for word in ("上線", "部署", "release", "deploy")):
        return "部署"
    if issue_type.lower() == "bug":
        return "維護"
    if any(word in text for word in ("規格", "需求", "spec")):
        return "規劃"
    if any(word in text for word in ("手冊", "文件")):
        return "文件"
    return "開發"


def history_flags(history, account):
    changed = False
    resolutions = 0
    for event in history:
        for item in event["items"]:
            field = item.get("fieldId") or item.get("field")
            if field == "assignee":
                changed |= any(item[k] not in (None, "", account) for k in ("from", "to"))
            if field == "resolution" and item["to"]:
                resolutions += 1
    reasons = ["換過人"] if changed else []
    if resolutions == 0:
        reasons.append("無法確認完成次數")
    elif resolutions > 1:
        reasons.append("重開過")
    return reasons


def my_logs(logs, account):
    entries = {}
    for log in logs:
        if log["author"]["accountId"] == account:
            entries[str(log["id"])] = (local_day(log["started"]), log["timeSpentSeconds"])
    return entries


def my_week(logs, account, start):
    return [entry for entry in my_logs(logs, account).values() if monday(entry[0]) == monday(start)]


def sheet_row(issue, member, site, day, points, source):
    fields = issue["fields"]
    kind = category(fields["summary"], fields["issuetype"]["name"])
    stamp = f"{day} ({'一二三四五六日'[day.weekday()]})"
    key = work_key(issue["id"], day) if source == "jira-worklog" else "jira:" + issue["id"]
    return [stamp, member, kind, issue["key"] + " " + fields["summary"], points,
            source, f'https://{site}/browse/{issue["key"]}', key, False]


def evaluate(issue, account, member, site, start, end, logs, *, match_prs=False):
    """Return a report bucket and item. Filter padded JQL matches locally."""
    fields = issue["fields"]
    kind = fields["issuetype"]
    parent = bool(fields["subtasks"]) or kind["hierarchyLevel"] >= 1
    resolved = fields["resolutiondate"]
    done = (resolved and (fields["assignee"] or {}).get("accountId") == account
            and start <= local_day(resolved) <= end)
    if not done and not any(start <= day <= end for day, _ in logs):
        return "outside", None
    point_field = POINT_FIELDS.get(issue["key"].split("-")[0])
    point = fields.get(point_field)
    seconds = sum(duration for _, duration in logs)
    info = dict(issue=issue["key"], seconds=seconds, point=point)
    if not match_prs and not issue["no_pr"]:
        return "comparison", dict(info, reason="另有連結 PR，依 GitHub 規則計點")
    reasons = []
    if parent:
        reasons.append("父票工時" if logs else "父票彙總 Point")
    if logs:
        amount = rounded_points(seconds)
        if not amount and not reasons:
            return "skipped", dict(info, reason="週工時四捨五入為 0")
        day = min(d for d, _ in logs)
        source, reason = "jira-worklog", f"本週累計工時 {seconds} 秒"
    else:
        if not point_field:
            reasons.append("專案未設定 Point")
        if type(point) not in (int, float) or not isfinite(point):
            reasons.append("沒有工時也沒有可用 Point")
        reasons.extend(history_flags(issue["history"], account))
        day, amount = local_day(resolved), point
        source, reason = "jira", f"{issue['key']} Point {point}"
    if reasons:
        return "pending", dict(info, reason="、".join(reasons))
    return "row", (sheet_row(issue, member, site, day, amount, source), reason)


def report(enabled=True):
    return dict(enabled=enabled, add=[], differences=[], missing=[], pending=[],
                comparison=[], skipped=[], errors=[])


def plan(issues, account, member, site, start, end, rows, other_points, matches=None):
    result = report()
    found = set()
    if matches:
        result.update(switches=[], moves=[], log_ids={})
    history = SheetHistory(rows, other_points, member, week_id(start))
    full = start == monday(start) and end == start + 6 * DAY
    for issue in issues:
        found.update([issue["id"], issue["key"]])
        key = work_key(issue["id"], start)
        try:
            if issue.get("error"):
                raise ValueError(issue["error"])
            entries = my_logs(issue["logs"], account)
            logs = [entry for entry in entries.values() if monday(entry[0]) == monday(start)]
            bucket, item = evaluate(issue, account, member, site, start, end, logs,
                                    match_prs=matches is not None)
            if matches:
                weeks = defaultdict(dict)
                for log_id, (day, seconds) in entries.items():
                    weeks[week_id(day)][log_id] = seconds
                fields = issue["fields"]
                field = POINT_FIELDS.get(issue["key"].split("-")[0])
                eligible = (fields["resolutiondate"] and fields.get(field) is not None and
                            (fields["assignee"] or {}).get("accountId") == account)
                candidate = dict(issue, point_field=field, eligible_point=eligible, full_week=full)
                if logs:
                    candidate["reopens"] = reopen_times(issue)
                    if candidate["reopens"]:
                        candidate["first_start"] = min(
                            local_time(log["started"]) for log in issue["logs"]
                            if str(log["id"]) in weeks[week_id(start)]
                        )
                if matches.reconcile(candidate, weeks, bucket, item, result):
                    history.unseen.discard(key)
                    continue
            if logs:
                history.unseen.discard(key)
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            history.unseen.discard(key)
            if matches:
                matches.hold_issue(issue["key"])
            result["errors"].append(dict(issue=issue["key"], reason=str(error)))
            continue
        if bucket == "outside":
            continue
        if bucket != "row":
            result[bucket].append(item)
            continue
        row, reason = item
        history.compare(row, reason, key, result, reconciled=matches is not None)
    if matches:
        matches.finish(result, found)
    if full:
        history.report_missing(result, found if matches else None)
    return result


def run(start, end, snapshot, env):
    try:
        if start > end or monday(start) != monday(end):
            raise ValueError("每次請提供同一台北週的起迄日")
        if not env.get("WORKLOG_MEMBER"):
            raise ValueError("缺少 WORKLOG_MEMBER")
        rows = snapshot["rows"]
        # Keep the original rows/other_points input for standalone Jira-only callers.
        matches = None
        if "prs" in snapshot:
            matches = Matches(snapshot, env["WORKLOG_MEMBER"], week_id(start))
        other = [] if matches else snapshot["other_points"]
        if not isinstance(rows, list) or not isinstance(other, list):
            raise ValueError("週報資料格式錯誤")
        account = jira_client.current_account()
        site, issues = jira_client.collect(
            start, end, point_fields=POINT_FIELDS.values(),
            lookup=matches.lookup if matches else (),
            worklog_start=None if matches else datetime.combine(monday(start), datetime.min.time(), TAIPEI),
        )
        return plan(issues, account, env["WORKLOG_MEMBER"], site, start, end, rows, other, matches)
    except jira_client.Disabled:
        return report(False)
    except (jira_client.JiraError, jira_client.TicketError, ValueError, KeyError,
            TypeError, AttributeError, IndexError) as error:
        result = report()
        result["errors"].append(dict(reason=f"Jira 這次沒有查到：{error}"))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("start", type=date.fromisoformat)
    parser.add_argument("end", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        snapshot = json.load(sys.stdin)
    except ValueError:
        snapshot = {}
    result = run(args.start, args.end, snapshot, os.environ)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
