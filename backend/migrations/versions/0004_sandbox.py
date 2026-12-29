"""本地投递意图、双通道事件、收件回执及确认记录。"""

from pathlib import Path

from alembic import op
from backend.migrations.ddl import run_ddl

revision = "0004_sandbox"
down_revision = "0003_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_ddl(op.get_bind(), Path(__file__).with_suffix(".sql"))


def downgrade() -> None:
    for name in (
        "inbox_messages",
        "delivery_audit",
        "sandbox_receipts",
        "delivery_events",
        "delivery_keys",
        "deliveries",
    ):
        op.drop_table(name)
