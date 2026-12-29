"""新增文档维护、索引代际和本地评测记录，无需重建 P0 业务表。"""

from pathlib import Path

from alembic import op

revision = "0002_knowledge"
down_revision = "0001_local_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    from backend.migrations.ddl import run_ddl

    run_ddl(op.get_bind(), Path(__file__).with_suffix(".sql"))


def downgrade() -> None:
    for table in ("uploads", "evaluations", "index_builds"):
        op.drop_table(table)
