from datetime import datetime
from uuid import UUID, uuid4



from sqlalchemy import (
    String,
    Text,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    UniqueConstraint,
    CheckConstraint,
    Index,
    JSON,
    func
)

from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


# Common fields shared by all models
class BaseFields:

    id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now()
    )


# 1. Organization
class Organization(BaseFields, Base):

    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    slug: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False
    )


# 2. User
class User(BaseFields, Base):

    __tablename__ = "users"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id"),
        nullable=False,
        index=True
    )

    email: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    password_hash: Mapped[str] = mapped_column(
        String(255),
        nullable=False
    )

    role: Mapped[str] = mapped_column(
        String(20),
        default="viewer",
        nullable=False
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "email"),
        UniqueConstraint("organization_id", "id"),

        CheckConstraint(
            "role IN ('admin', 'engineer', 'viewer')",
            name="valid_user_role"
        ),
    )


# 3. Incident
class Incident(BaseFields, Base):

    __tablename__ = "incidents"

    organization_id: Mapped[UUID] = mapped_column(
        ForeignKey("organizations.id"),
        nullable=False,
        index=True
    )

    title: Mapped[str] = mapped_column(String(255))

    service: Mapped[str] = mapped_column(String(100))

    description: Mapped[str] = mapped_column(
        Text,
        default=""
    )

    severity: Mapped[str] = mapped_column(
        String(20),
        default="medium"
    )

    status: Mapped[str] = mapped_column(
        String(30),
        default="open"
    )

    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
    )


# 4. Investigation
class Investigation(BaseFields, Base):

    __tablename__ = "investigations"

    organization_id: Mapped[UUID] = mapped_column(
        index=True
    )

    incident_id: Mapped[UUID] = mapped_column(
        index=True
    )

    result: Mapped[dict] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False
    )

    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"]
        ),
    )


# 5. Approval
class Approval(BaseFields, Base):

    __tablename__ = "approvals"

    organization_id: Mapped[UUID] = mapped_column(
        index=True
    )

    incident_id: Mapped[UUID] = mapped_column(
        index=True
    )

    actor_id: Mapped[UUID] = mapped_column()
    # Nullable for approvals created before Day 6 integration.
    run_id: Mapped[UUID | None] = mapped_column(nullable=True)
    decision_id: Mapped[UUID | None] = mapped_column(nullable=True)
    proposal_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)

    decision: Mapped[str] = mapped_column(
        String(20),
        nullable=False
    )

    reason: Mapped[str] = mapped_column(
        Text,
        default=""
    )

    __table_args__ = (

        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"]
        ),

        ForeignKeyConstraint(
            ["organization_id", "actor_id"],
            ["users.organization_id", "users.id"]
        ),

        ForeignKeyConstraint(
            ["organization_id", "incident_id", "run_id"],
            ["agent_runs.organization_id", "agent_runs.incident_id", "agent_runs.id"],
            name="fk_approval_agent_run"
        ),
        UniqueConstraint("run_id", name="uq_approval_run"),
        CheckConstraint(
            "decision IN ('approved', 'rejected')",
            name="valid_approval_decision"
        ),
    )
    

class LogRecord(BaseFields, Base):

    __tablename__ = "incident_logs"

    organization_id: Mapped[UUID] = mapped_column()

    incident_id: Mapped[UUID] = mapped_column()

    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False
    )

    service: Mapped[str] = mapped_column(Text)

    level: Mapped[str] = mapped_column(String(10))

    message: Mapped[str] = mapped_column(Text)

    trace_id: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    __table_args__ = (

        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"]
        ),

        CheckConstraint(
            "level IN ('INFO', 'WARN', 'ERROR')",
            name="valid_log_level"
        ),

        Index(
            "ix_logs_org_incident_timestamp",
            "organization_id",
            "incident_id",
            "timestamp"
        ),
    )

class AgentRun(BaseFields, Base):
    """Durable ownership of a LangGraph thread, not an authorization token."""
    __tablename__ = "agent_runs"
    organization_id: Mapped[UUID] = mapped_column(index=True)
    incident_id: Mapped[UUID] = mapped_column()
    requested_by: Mapped[UUID] = mapped_column()
    request_id: Mapped[UUID] = mapped_column()
    question: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "incident_id"],
            ["incidents.organization_id", "incidents.id"]
        ),
        ForeignKeyConstraint(
            ["organization_id", "requested_by"],
            ["users.organization_id", "users.id"]
        ),
        UniqueConstraint("organization_id", "incident_id", "id"),
        UniqueConstraint("organization_id", "requested_by", "request_id"),
    )


class PersonalAccount(Base):
    __tablename__ = "personal_accounts"
    email: Mapped[str] = mapped_column(String(255), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(100))
    owner_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), unique=True)
    digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    expires: Mapped[int]
    pending_hash: Mapped[str | None] = mapped_column(String(512))


class InvestigationSlot(BaseFields, Base):
    __tablename__ = "investigation_slots"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    started: Mapped[int]
    active: Mapped[bool]


class ProviderBudget(Base):
    __tablename__ = "provider_budget"
    day: Mapped[int] = mapped_column(primary_key=True)
    tokens: Mapped[int]
    micro_usd: Mapped[int]


class EvidenceFile(BaseFields, Base):
    __tablename__ = "evidence_files"
    organization_id: Mapped[UUID]
    incident_id: Mapped[UUID]
    uploader: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    digest: Mapped[str | None] = mapped_column(String(64))
    original: Mapped[bytes] = mapped_column(deferred=True)
    size: Mapped[int]
    uploaded: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    records: Mapped[list] = mapped_column(JSON)
    __table_args__ = (
        ForeignKeyConstraint(["organization_id", "incident_id"], ["incidents.organization_id", "incidents.id"]),
        UniqueConstraint("organization_id", "incident_id", "digest"),
    )


class LoginSession(BaseFields, Base):
    __tablename__ = "login_sessions"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[int]
    revoked: Mapped[bool]


class Membership(Base):
    __tablename__ = "memberships"
    member_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), primary_key=True)
    principal: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    owner: Mapped[bool]
    active: Mapped[bool]


class Invitation(BaseFields, Base):
    __tablename__ = "invitations"
    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    email: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    expires: Mapped[int]
