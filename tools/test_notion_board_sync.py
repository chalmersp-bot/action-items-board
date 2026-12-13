"""Tests for notion_board_sync.py. Run: python3 -m unittest tools/test_notion_board_sync.py"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import notion_board_sync as s  # noqa: E402


def page(pid, title="Task", status="Not Started", owners=(), due=None, priority=None,
         on_board=False, completed=False):
    return {
        "id": pid, "archived": False, "in_trash": False,
        "properties": {
            "Task": {"title": [{"plain_text": title}]},
            "Status": {"status": {"name": status} if status else None},
            "Owner": {"multi_select": [{"name": o} for o in owners]},
            "Due": {"date": {"start": due} if due else None},
            "Priority": {"select": {"name": priority} if priority else None},
            "On Board": {"checkbox": on_board},
            "Completed": {"checkbox": completed},
        },
    }


ALLOWED = {"carla": "carla@example.com", "andy": "andy@example.com"}
PID = "1f26bfd7-0bc8-80aa-bbcc-0123456789ab"
PID_HEX = "1f26bfd70bc880aabbcc0123456789ab"


class Mapping(unittest.TestCase):
    def test_me_becomes_paul_with_email(self):
        row, _ = s.map_to_board_row(page(PID, "Send deck", owners=["Me"]), ALLOWED)
        self.assertEqual(row["assignee_name"], "Paul")
        self.assertEqual(row["assignee_email"], "chalmers.p@gmail.com")
        self.assertEqual(row["id"], "notion-" + PID_HEX)
        self.assertEqual(row["notion_page_id"], PID_HEX)
        self.assertEqual(row["collaborators"], [])
        self.assertFalse(row["template"])

    def test_co_owners_and_lookup(self):
        row, _ = s.map_to_board_row(page(PID, owners=["Carla", "Me", "Andy"]), ALLOWED)
        self.assertEqual(row["assignee_name"], "Carla")
        self.assertEqual(row["assignee_email"], "carla@example.com")
        self.assertEqual(row["collaborators"], ["Paul", "Andy"])

    def test_no_owner_defaults_to_paul(self):
        row, _ = s.map_to_board_row(page(PID), ALLOWED)
        self.assertEqual(row["assignee_name"], "Paul")

    def test_leaders_is_template(self):
        row, _ = s.map_to_board_row(page(PID, owners=["Leaders"]), ALLOWED)
        self.assertTrue(row["template"])
        self.assertIsNone(row["assignee_email"])

    def test_unknown_owner_has_no_email(self):
        row, _ = s.map_to_board_row(page(PID, owners=["Will"]), ALLOWED)
        self.assertIsNone(row["assignee_email"])

    def test_status_priority_due(self):
        row, _ = s.map_to_board_row(page(PID, status="In Progress", priority="High",
                                         due="2026-12-20T09:00:00.000-07:00"), ALLOWED)
        self.assertEqual(row["status"], "In Process")
        self.assertEqual(row["priority"], "High")
        self.assertEqual(row["due_date"], "2026-12-20")
        row, _ = s.map_to_board_row(page(PID, status="Blocked"), ALLOWED)
        self.assertEqual(row["status"], "Not Started")
        self.assertEqual(row["priority"], "")
        self.assertIsNone(row["due_date"])

    def test_empty_title_skipped(self):
        row, why = s.map_to_board_row(page(PID, title="  "), ALLOWED)
        self.assertIsNone(row)
        self.assertIn("empty", why)

    def test_pending_filter(self):
        self.assertTrue(s.is_pending_for_board(page(PID)))
        self.assertTrue(s.is_pending_for_board(page(PID, status=None)))
        self.assertFalse(s.is_pending_for_board(page(PID, status="Done")))
        self.assertFalse(s.is_pending_for_board(page(PID, completed=True)))
        self.assertFalse(s.is_pending_for_board(page(PID, on_board=True)))


class Completions(unittest.TestCase):
    def test_plan(self):
        open_pages = [page(PID, "A"), page("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "B")]
        board = [{"notion_page_id": PID_HEX, "title": "A", "assignee_name": "Paul"},
                 {"notion_page_id": "ffffffffffffffffffffffffffffffff", "title": "Already done",
                  "assignee_name": "Carla"}]
        m = s.plan_completions(board, open_pages)
        self.assertEqual([r["title"] for _, r in m], ["A"])


class EndToEnd(unittest.TestCase):
    """Run both jobs against fake Notion and Supabase backends."""

    def setUp(self):
        self.calls = []
        self.notion_pages = [page(PID, "New task", owners=["Carla", "Me"])]
        self.board = [{"notion_page_id": "aaaaaaaabbbbccccddddeeeeeeeeeeee", "title": "Old",
                       "assignee_name": "Paul", "status": "Completed"}]

        def fake(method, url, headers, body=None, tries=4):
            self.calls.append((method, url.split("?")[0], body))
            if "api.notion.com" in url and url.endswith("/query"):
                return {"results": self.notion_pages, "has_more": False}
            if "api.notion.com" in url and method == "PATCH":
                return {}
            if "/rest/v1/allowed" in url:
                return [{"email": "carla@example.com", "name": "Carla"}]
            if "/rest/v1/tasks" in url and method == "GET":
                if "notion_page_id=in." in url:
                    return []
                return self.board
            if "/rest/v1/tasks" in url and method == "POST":
                return body
            raise AssertionError(url)

        self._orig = s._request
        s._request = fake
        self.n, self.sb = s.Notion("x"), s.Supabase("y")

    def tearDown(self):
        s._request = self._orig

    def test_to_board_inserts_and_ticks(self):
        out = s.to_board(self.n, self.sb, dry=False)
        posts = [c for c in self.calls if c[0] == "POST" and "/rest/v1/tasks" in c[1]]
        self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0][2][0]["collaborators"], ["Paul"])
        patches = [c for c in self.calls if c[0] == "PATCH"]
        self.assertEqual(patches[0][2], {"properties": {"On Board": {"checkbox": True}}})
        self.assertIn("added 1 task", out[0])
        # No write verbs against the board other than the single insert
        self.assertFalse([c for c in self.calls if "/rest/v1/" in c[1] and c[0] in ("PATCH", "DELETE", "PUT")])

    def test_to_board_dry_run_writes_nothing(self):
        out = s.to_board(self.n, self.sb, dry=True)
        self.assertFalse([c for c in self.calls if c[0] in ("POST", "PATCH") and "/query" not in c[1]])
        self.assertTrue(out[0].startswith("[DRY RUN]"))

    def test_to_notion_marks_done(self):
        self.notion_pages = [page("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "Old")]
        out = s.to_notion(self.n, self.sb, dry=False)
        patches = [c for c in self.calls if c[0] == "PATCH"]
        self.assertEqual(patches[0][2], {"properties": {"Status": {"status": {"name": "Done"}},
                                                        "Completed": {"checkbox": True}}})
        self.assertIn("marked 1", out[0])
        self.assertFalse([c for c in self.calls if "/rest/v1/" in c[1] and c[0] != "GET"])


if __name__ == "__main__":
    unittest.main()
