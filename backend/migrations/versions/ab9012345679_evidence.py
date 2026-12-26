from alembic import op
import sqlalchemy as sa

revision = "ab9012345679"
down_revision = "ab9012345678"


def upgrade():
    op.create_table("evidence_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("incident_id", sa.Uuid(), nullable=False),
        sa.Column("uploader", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("digest", sa.String(64)),
        sa.Column("original", sa.LargeBinary(), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("uploaded", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("records", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["organization_id", "incident_id"], ["incidents.organization_id", "incidents.id"]),
        sa.UniqueConstraint("organization_id", "incident_id", "digest"))


def downgrade():
    op.drop_table("evidence_files")
