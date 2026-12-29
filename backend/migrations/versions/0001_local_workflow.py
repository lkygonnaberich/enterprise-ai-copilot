"""P0 初始结构。固定 SQL 快照与设计文档解耦，保留 SQLite STRICT 约束。"""
from pathlib import Path

from alembic import op

revision = "0001_local_workflow"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    from backend.migrations.ddl import run_ddl

    run_ddl(op.get_bind(), Path(__file__).with_suffix(".sql"))


def downgrade() -> None:
    for table in ("feedback", "confirmation_keys", "tickets", "draft_versions", "drafts",
                  "citations", "chunks", "clauses", "documents", "tool_calls", "run_events",
                  "messages", "runs", "sessions", "users"):
        op.drop_table(table)
