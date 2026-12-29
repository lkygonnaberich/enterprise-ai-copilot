"""私有、只追加的复核图和工单复核记录。"""

from pathlib import Path

from alembic import op
from backend.migrations.ddl import run_ddl

revision = "0003_review"
down_revision = "0002_knowledge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_ddl(op.get_bind(), Path(__file__).with_suffix(".sql"))


def downgrade() -> None:
    op.drop_table("tenant_identity")
    op.drop_table("review_runs")
    op.drop_table("review_flows")
