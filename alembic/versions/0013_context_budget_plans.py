"""Persist per-request context budget and evidence selection details."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision="0013"
down_revision="0012"
branch_labels=None
depends_on=None


json_type=sa.JSON().with_variant(postgresql.JSONB(),"postgresql")


def upgrade():
	op.add_column("model_context_audits",sa.Column("budget_plan",json_type,nullable=False,server_default=sa.text("'{}'")))
	op.add_column("model_context_audits",sa.Column("evidence_selection",json_type,nullable=False,server_default=sa.text("'[]'")))


def downgrade():
	op.drop_column("model_context_audits","evidence_selection")
	op.drop_column("model_context_audits","budget_plan")
