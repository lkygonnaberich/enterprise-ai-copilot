"""仅验证设计 DDL 的约束，不代替确认服务的并发和权限测试。"""

import sqlite3
import unittest
from pathlib import Path


class SchemaExamples(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        ddl = Path(__file__).resolve().parents[1] / "docs" / "schema.sql"
        self.db.executescript(ddl.read_text(encoding="utf-8"))
        self.db.executescript("""
            INSERT INTO users VALUES ('a','emp_a','employee',1), ('b','emp_b','employee',1);
            INSERT INTO sessions(id,owner_id,title,updated_at)
                VALUES ('s','a','预审','2026-12-27T02:00:00Z');
            INSERT INTO drafts VALUES
                ('d','s','a','task','expense_review','active',0,'2026-12-27T02:00:00Z');
        """)
        self.add_version(1, (182000, 182000, 0, 0))

    def add_version(self, version, amounts):
        self.db.execute(
            """INSERT INTO draft_versions VALUES
               ('d', ?, ?, 'standard', '{}', '{}', ?, ?, ?, ?, ?, '2026-12-27T02:00:00Z')""",
            (version, f"preview-{version}", "a" * 64, *amounts),
        )

    def add_ticket(self, ticket, owner="a", version=1):
        self.db.execute(
            """INSERT INTO tickets VALUES
               (?, ?, 'd', ?, 'pending_review', '{}', '2026-12-27T02:01:00Z')""",
            (ticket, owner, version),
        )

    def test_constraints_and_integrity(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone(), (1,))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone(), ("ok",))

    def test_amount_group(self):
        self.add_version(2, (None, None, None, None))
        for amounts in ((100, 90, 1, 0), (100, None, 0, 0), (0, 0, -1, 1)):
            with self.subTest(amounts=amounts), self.assertRaises(sqlite3.IntegrityError):
                self.add_version(3, amounts)

    def test_ticket_owner_and_revision(self):
        for owner, version in (("b", 1), ("a", 99)):
            with self.assertRaises(sqlite3.IntegrityError):
                self.add_ticket("ticket", owner, version)

    def test_unique_ticket_and_key(self):
        self.add_ticket("original")
        with self.assertRaises(sqlite3.IntegrityError):
            self.add_ticket("duplicate")
        sql = """INSERT INTO confirmation_keys VALUES
                 (?, 'key', ?, 'original','2026-12-27T02:01:00Z')"""
        self.db.execute(sql, ("a", "a" * 64))
        for owner in ("a", "b"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql, (owner, "b" * 64))
        self.assertEqual(self.db.execute("SELECT id FROM tickets").fetchall(), [("original",)])

    def test_run_request_and_done(self):
        sql = """INSERT INTO runs VALUES
                 (?, 's', ?, 'hash', 'demo', 'running', '{}', '2026-12-27T02:00:00Z', NULL)"""
        self.db.execute(sql, ("r1", "req"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("r2", "different"))
        self.db.execute("UPDATE runs SET status='completed', ended_at='2026-12-27T02:01:00Z'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(sql, ("r3", "req"))
        self.db.execute("INSERT INTO run_events VALUES ('r1',1,'done','{}')")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO run_events VALUES ('r1',2,'done','{}')")
