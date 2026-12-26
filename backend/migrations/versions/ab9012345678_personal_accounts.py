from alembic import op
import sqlalchemy as sa

revision = "ab9012345678"
down_revision = "59a79829d46d"


def upgrade():
    op.create_table("memberships",
        sa.Column("member_id", sa.Uuid(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("principal", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("owner", sa.Boolean(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False))
    op.create_table("invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("digest", sa.String(64), unique=True, nullable=False),
        sa.Column("expires", sa.Integer(), nullable=False))
    op.create_table("login_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("digest", sa.String(64), unique=True, nullable=False),
        sa.Column("expires", sa.Integer(), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False))
    op.create_table("provider_budget",
        sa.Column("day", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("micro_usd", sa.Integer(), nullable=False))
    op.create_table("investigation_slots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), index=True, nullable=False),
        sa.Column("started", sa.Integer(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False))

    op.create_table("personal_accounts",
        sa.Column("email", sa.String(255), primary_key=True),
        sa.Column("full_name", sa.String(100), nullable=False),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id"), unique=True),
        sa.Column("digest", sa.String(64), unique=True),
        sa.Column("expires", sa.Integer(), nullable=False),
        sa.Column("pending_hash", sa.String(512)))


def downgrade():
    op.drop_table("memberships")
    op.drop_table("invitations")
    op.drop_table("login_sessions")
    op.drop_table("provider_budget")
    op.drop_table("investigation_slots")
    op.drop_table("personal_accounts")
