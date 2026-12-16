"""Read Jira data through the Teamwork Graph CLI."""
import json
import re
import subprocess
from datetime import timedelta
from urllib.parse import urlsplit

DAY = timedelta(days=1)


class JiraError(Exception):
    """Abort the entire Jira plan, including any tentative additions."""


class TicketError(Exception):
    """Incomplete data for just one issue."""


class Disabled(Exception):
    """TWG is not installed or has no active login."""


def twg(*args):
    command = ["twg", "--mode", "agent", *args, "-o", "json", "--output-summary", "none"]
    try:
        proc = subprocess.run(command, capture_output=True, stdin=subprocess.DEVNULL,
                              text=True, timeout=60)
    except FileNotFoundError as error:
        raise Disabled from error
    except subprocess.TimeoutExpired as error:
        raise JiraError("twg 查詢逾時") from error
    except OSError as error:
        raise JiraError("無法執行 twg") from error

    # TWG can emit structured failures on stderr. Never relay raw account data.
    try:
        payload = json.loads(proc.stdout.strip() or proc.stderr)
    except ValueError as error:
        raise JiraError("twg 未回傳有效 JSON") from error
    if not isinstance(payload, dict):
        raise JiraError("twg 回應格式錯誤")
    if proc.returncode or payload.get("error") or payload.get("ok") is False:
        info = payload.get("error") or {}
        code = str(info.get("code", "TWG_ERROR")).upper()
        if not re.fullmatch(r"[A-Z0-9_]+", code):
            code = "TWG_ERROR"
        if args == ("whoami",):
            message = str(info.get("message", "")).lower()
            if any(word in code for word in (
                "NOT_LOGGED_IN", "AUTH_REQUIRED", "NO_AUTH", "MISSING_CREDENTIALS",
                "UNAUTHENTICATED", "AUTH_MISSING", "NOT_AUTHENTICATED", "NO_CREDENTIALS",
            )) or "not logged in" in message or "no credentials" in message:
                raise Disabled
        if code in ("TWG_NOT_FOUND", "TWG_ISSUE_NOT_FOUND") or info.get("status") == 404:
            raise TicketError("找不到 Jira 票")
        raise JiraError(f"twg {code}，請用 twg doctor 檢查登入、站台及連線")
    if payload.get("errors") or payload.get("partial"):
        raise JiraError("twg 回傳部分資料")
    return payload


def pages(*args, search=False):
    """Follow TWG cursors. A final JQL page can omit pageInfo."""
    seen = set()
    records = {}
    cursor = []
    while True:
        page = twg("jira", "workitem", *args, "--first", "100", *cursor)
        data = page["data"]["issues"] if search else page["data"]
        if not isinstance(data, list):
            raise TicketError("twg 清單格式錯誤")
        for item in data:
            if item["id"] in records:
                raise TicketError("twg 分頁紀錄重複")
            records[item["id"]] = item
        info = page.get("pageInfo")
        if info is None and search:
            return list(records.values())
        if not isinstance(info, dict) or not isinstance(info.get("hasNextPage"), bool):
            raise TicketError("twg 分頁資訊不完整")
        if not info["hasNextPage"]:
            return list(records.values())
        token = info.get("nextCursor")
        if not data or not token or token in seen:
            raise TicketError("twg 分頁游標缺漏或重複")
        seen.add(token)
        cursor = ["--after", token]


def search(jql, fields="key"):
    return pages("query", jql, "--fields", fields, search=True)


def current_account():
    account = twg("whoami")["data"]["accountId"]
    if not account:
        raise Disabled
    return account


def collect(start, end, *, point_fields, lookup=(), worklog_start=None):
    """Fetch all worklogs unless an explicit week start restricts the query."""
    fields = ",".join(["summary", "issuetype", "subtasks", "resolutiondate",
                       "assignee", *point_fields])
    queries = [
        f'worklogAuthor = currentUser() AND worklogDate >= "{start-DAY}" AND worklogDate <= "{end+DAY}"',
        f'assignee = currentUser() AND resolved >= "{start-DAY}" AND resolved <= "{end+DAY}"',
    ]
    if lookup:
        # Restrict supplementary queries to explicit PR hints and the current sheet.
        for field, ids in (("key", sorted(k for k in lookup if not k.isdigit())),
                           ("id", sorted(k for k in lookup if k.isdigit()))):
            for pos in range(0, len(ids), 50):
                queries.append(f"{field} in ({','.join(ids[pos:pos + 50])})")
    candidates = {}
    site = None
    for query in queries:
        for ticket in search(query, fields):
            url = urlsplit(ticket["url"])
            if url.scheme != "https" or not url.hostname or (site and site != url.hostname):
                raise JiraError("Jira 票單站台不一致")
            site = url.hostname
            candidates[ticket["id"]] = dict(id=ticket["id"], key=ticket["key"], fields=ticket)

    keys = [issue["key"] for issue in candidates.values()]
    no_pr = set()
    for pos in range(0, len(keys), 50):
        batch = ",".join(keys[pos:pos + 50])
        query = f"key in ({batch}) AND development[pullrequests].all = 0"
        no_pr.update(item["id"] for item in search(query))

    limits = []
    if worklog_start is not None:
        lower = int(worklog_start.timestamp() * 1000)
        upper = int((worklog_start + 7 * DAY).timestamp() * 1000)
        limits = ["--started-after", str(lower - 1), "--started-before", str(upper)]
    for issue in candidates.values():
        issue["no_pr"] = issue["id"] in no_pr
        try:
            issue["logs"] = pages("worklog", "query", "--issue-id", issue["key"], *limits)
            issue["history"] = pages("changelog", "query", "--issue-id", issue["key"])
        except (TicketError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
            issue["error"] = f"單票讀取失敗 {error}"
    return site, candidates.values()
