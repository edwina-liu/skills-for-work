"""Shared offline fixtures for the standalone worklog scripts."""
import json
import sys
from datetime import date
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / ".agents" / "skills" / "worklog"
sys.path.insert(0, str(SKILL))
try:
    import jira_client
    import jira_rows
finally:
    sys.path.pop(0)

START = date(2026, 12, 7)
END = date(2026, 12, 13)
SITE = "example.atlassian.net"


def fixture():
    return json.loads(Path(__file__).with_name("jira.json").read_text())
