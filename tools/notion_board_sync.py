#!/usr/bin/env python3
"""Sync between Paul's Notion "Action Items" database and the Action Items Board.

The board (Supabase table public.tasks) is the source of truth once a task is on it.

  to-board   Add NEW open Notion action items to the board, then tick "On Board"
             in Notion. Never updates or deletes an existing board row.
  to-notion  Copy board COMPLETIONS back to Notion (Status = Done, Completed = checked).
             Never writes to the board.

Usage:
  python3 tools/notion_board_sync.py to-board  [--dry-run]
  python3 tools/notion_board_sync.py to-notion [--dry-run]

Environment:
  NOTION_TOKEN               Notion internal integration secret (connected to the Action Items database)
  SUPABASE_SERVICE_ROLE_KEY  Supabase service-role key for project lhholquyjzvikancakzq
  SUPABASE_URL               optional, defaults to the board's project URL
  DRY_RUN=1                  same as --dry-run: read everything, write nothing, print the plan

Standard library only, so it runs on any Python 3.9+ with nothing to install.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

NOTION_DATA_SOURCE = "e59f7f7c-8a61-406b-9d20-4e9aefe17b76"  # Action Items
NOTION_VERSION = "2025-09-03"
SUPABASE_URL = os.environ.get("SUPABASE_URL", "https://lhholquyjzvikancakzq.supabase.co").rstrip("/")
PAUL_EMAIL = "chalmers.p@gmail.com"


# ---------------------------------------------------------------- HTTP helpers

class HttpError(RuntimeError):
    pass


def _request(method, url, headers, body=None, tries=4):
    data = json.dumps(body).encode() if body is not None else None
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            # Retry rate limits and server errors; fail fast on everything else.
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                wait = float(e.headers.get("Retry-After") or 2 ** attempt)
                time.sleep(min(wait, 30))
                continue
            raise HttpError(f"{method} {url.split('?')[0]} -> HTTP {e.code}: {detail}") from None
        except urllib.error.URLError as e:
            if attempt < tries - 1:
                time.sleep(2 ** attempt)
                continue
            raise HttpError(f"{method} {url.split('?')[0]} -> {e.reason}") from None


def _env(name):
    val = os.environ.get(name, "").strip()
    if not val:
        sys.exit(f"Missing {name}. Add it as a repository secret (see tools/SYNC_SETUP.md).")
    return val


class Notion:
    def __init__(self, token):
        self.h = {"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION,
                  "Content-Type": "application/json"}

    def query(self, filter_):
        """All pages of the Action Items data source matching filter_ (handles paging)."""
        pages, cursor = [], None
        while True:
            body = {"filter": filter_, "page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            res = _request("POST", f"https://api.notion.com/v1/data_sources/{NOTION_DATA_SOURCE}/query",
                           self.h, body)
            pages += res.get("results", [])
            if not res.get("has_more"):
                return pages
            cursor = res["next_cursor"]

    def update_properties(self, page_id, properties):
        return _request("PATCH", f"https://api.notion.com/v1/pages/{page_id}", self.h,
                        {"properties": properties})


class Supabase:
    def __init__(self, key):
        self.h = {"apikey": key, "Content-Type": "application/json"}
        if not key.startswith("sb_"):
            # Legacy JWT service_role key also goes in Authorization; new sb_secret_ keys must not.
            self.h["Authorization"] = f"Bearer {key}"

    def select(self, table, params):
        q = urllib.parse.urlencode(params, safe="(),.*")
        return _request("GET", f"{SUPABASE_URL}/rest/v1/{table}?{q}", self.h)

    def insert_ignore_duplicates(self, table, rows, on_conflict="id"):
        h = dict(self.h, Prefer="resolution=ignore-duplicates,return=representation")
        return _request("POST", f"{SUPABASE_URL}/rest/v1/{table}?on_conflict={on_conflict}", h, rows) or []


# ---------------------------------------------------------------- pure logic (unit-tested)

def page_id(page):
    """Notion page id as 32 hex chars, no dashes (the format stored in tasks.notion_page_id)."""
    return page["id"].replace("-", "").lower()


def _prop(page, name):
    return page.get("properties", {}).get(name) or {}


def plain_title(page):
    return "".join(t.get("plain_text", "") for t in _prop(page, "Task").get("title", [])).strip()


def status_name(page):
    s = _prop(page, "Status").get("status")
    return s.get("name") if s else None


def is_checked(page, name):
    return bool(_prop(page, name).get("checkbox"))


def is_pending_for_board(page):
    """Open, not yet on the board (belt and braces on top of the API filter)."""
    return (not page.get("in_trash") and not page.get("archived")
            and not is_checked(page, "On Board") and not is_checked(page, "Completed")
            and status_name(page) != "Done")


def map_to_board_row(page, allowed_by_name):
    """Map one Notion page to a board row dict, or return (None, reason) to skip it."""
    title = plain_title(page)
    if not title:
        return None, "empty Task title"
    owners = [o["name"] for o in _prop(page, "Owner").get("multi_select", [])]
    owners = ["Paul" if o == "Me" else o for o in owners]
    # de-duplicate while keeping order
    seen, ordered = set(), []
    for o in owners:
        if o not in seen:
            seen.add(o)
            ordered.append(o)
    who = ordered[0] if ordered else "Paul"
    collaborators = [o for o in ordered[1:] if o != who]
    due = (_prop(page, "Due").get("date") or {}).get("start")
    pri = (_prop(page, "Priority").get("select") or {}).get("name") or ""
    if who == "Paul":
        email = PAUL_EMAIL
    elif who == "Leaders":
        email = None
    else:
        email = allowed_by_name.get(who.lower())
    pid = page_id(page)
    return {
        "id": "notion-" + pid,
        "title": title,
        "due_date": due[:10] if due else None,
        "status": "In Process" if status_name(page) == "In Progress" else "Not Started",
        "priority": pri if pri in ("High", "Medium", "Low") else "",
        "notes": "",
        "assignee_name": who,
        "assignee_email": email,
        "template": who == "Leaders",
        "notion_page_id": pid,
        "collaborators": collaborators,
    }, None


def plan_completions(board_done_rows, notion_open_pages):
    """Board rows that are Completed and whose Notion page is not yet Done.

    Returns [(notion_page, board_row)]. Board rows whose page is not among the open
    Notion pages are already Done in Notion (or were deleted there) and are ignored.
    """
    open_by_id = {page_id(p): p for p in notion_open_pages}
    matches = []
    for row in board_done_rows:
        p = open_by_id.get((row.get("notion_page_id") or "").replace("-", "").lower())
        if p is not None:
            matches.append((p, row))
    return matches


# ---------------------------------------------------------------- jobs

def to_board(notion, sb, dry):
    out = []
    pages = notion.query({"and": [
        {"property": "On Board", "checkbox": {"equals": False}},
        {"property": "Completed", "checkbox": {"equals": False}},
        {"or": [
            {"property": "Status", "status": {"does_not_equal": "Done"}},
            {"property": "Status", "status": {"is_empty": True}},
        ]},
    ]})
    pages = [p for p in pages if is_pending_for_board(p)]
    if not pages:
        return ["Action Items Board sync: nothing new in Notion today."]

    allowed = sb.select("allowed", {"select": "email,name"}) or []
    allowed_by_name = {a["name"].strip().lower(): a["email"] for a in allowed if a.get("name")}

    rows, skipped = [], []
    for p in pages:
        row, why = map_to_board_row(p, allowed_by_name)
        if row:
            rows.append(row)
        else:
            skipped.append(f"{page_id(p)}: {why}")

    # Rows already on the board (e.g. a previous run inserted but couldn't tick Notion).
    already = set()
    if rows:
        ids = ",".join(r["notion_page_id"] for r in rows)
        already = {r["notion_page_id"] for r in
                   sb.select("tasks", {"select": "notion_page_id", "notion_page_id": f"in.({ids})"}) or []}
    new_rows = [r for r in rows if r["notion_page_id"] not in already]

    inserted = []
    if new_rows and not dry:
        inserted = sb.insert_ignore_duplicates("tasks", new_rows)
    elif new_rows:
        inserted = new_rows
    on_board = already | {r["notion_page_id"] for r in inserted}

    ticked, tick_errors = 0, []
    for pid in sorted(on_board):
        if dry:
            ticked += 1
            continue
        try:
            notion.update_properties(pid, {"On Board": {"checkbox": True}})
            ticked += 1
        except HttpError as e:
            tick_errors.append(f"{pid}: {e}")

    prefix = "[DRY RUN] " if dry else ""
    out.append(f"{prefix}Action Items Board sync: added {len(inserted)} task(s)")
    for r in inserted:
        co = f" (with {', '.join(r['collaborators'])})" if r["collaborators"] else ""
        out.append(f"  {r['assignee_name']}{co}: {r['title']}")
    if already:
        out.append(f"  {len(already)} already on the board; ticked On Board in Notion")
    out.append(f"  On Board ticked in Notion: {ticked}")
    allowed_names = set(allowed_by_name) | {"paul", "leaders"}
    not_allowed = sorted({n for r in rows for n in [r["assignee_name"], *r["collaborators"]]
                          if n.lower() not in allowed_names})
    if not_allowed:
        out.append("  Not on the board access list (add their email to the Directors sheet): "
                   + ", ".join(not_allowed))
    for s in skipped:
        out.append(f"  Skipped {s}")
    for e in tick_errors:
        out.append(f"  ERROR ticking On Board {e}")
    if tick_errors:
        raise SystemExit("\n".join(out))
    return out


def to_notion(notion, sb, dry):
    board_done = sb.select("tasks", {
        "select": "notion_page_id,title,assignee_name",
        "status": "eq.Completed",
        "template": "is.false",
        "notion_page_id": "not.is.null",
    }) or []
    if not board_done:
        return ["Board completions to Notion: nothing new."]
    open_pages = notion.query({"or": [
        {"property": "Status", "status": {"does_not_equal": "Done"}},
        {"property": "Status", "status": {"is_empty": True}},
    ]})
    matches = plan_completions(board_done, open_pages)
    if not matches:
        return ["Board completions to Notion: Notion already up to date."]

    prefix = "[DRY RUN] " if dry else ""
    done, errors = [], []
    for page, row in matches:
        if not dry:
            try:
                notion.update_properties(page["id"], {"Status": {"status": {"name": "Done"}},
                                                      "Completed": {"checkbox": True}})
            except HttpError as e:
                errors.append(f"{row['title']}: {e}")
                continue
        done.append(f"  {row['assignee_name']}: {row['title']}")
    out = [f"{prefix}Board completions to Notion: marked {len(done)} task(s) Done", *done]
    out += [f"  ERROR {e}" for e in errors]
    if errors:
        raise SystemExit("\n".join(out))
    return out


def main(argv):
    if len(argv) < 2 or argv[1] not in ("to-board", "to-notion"):
        sys.exit(__doc__)
    dry = "--dry-run" in argv or os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")
    notion = Notion(_env("NOTION_TOKEN"))
    sb = Supabase(_env("SUPABASE_SERVICE_ROLE_KEY"))
    lines = (to_board if argv[1] == "to-board" else to_notion)(notion, sb, dry)
    report = "\n".join(lines)
    print(report)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a") as f:
            f.write("```\n" + report + "\n```\n")


if __name__ == "__main__":
    main(sys.argv)
