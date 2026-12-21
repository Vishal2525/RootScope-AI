from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from db_models import Organization, Incident, LogRecord, Investigation


class OrganizationRepository:

    def __init__(self, db: Session):
        self.db = db

    def create(self, name: str, slug: str):

        organization = Organization(
            name=name,
            slug=slug
        )

        self.db.add(organization)
        self.db.flush()

        return organization


class IncidentRepository:

    def __init__(
        self,
        db: Session,
        organization_id: UUID
    ):
        self.db = db
        self.organization_id = organization_id

    # CREATE
    def create(
        self,
        title: str,
        service: str,
        description: str = "",
        severity: str = "medium"
    ):

        incident = Incident(
            organization_id=self.organization_id,
            title=title,
            service=service,
            description=description,
            severity=severity,
            status="open"
        )

        self.db.add(incident)
        self.db.flush()

        return incident

    # READ ONE
    def get(self, incident_id: UUID):

        query = select(Incident).where(
            Incident.id == incident_id,
            Incident.organization_id == self.organization_id
        )

        return self.db.scalar(query)

    # READ ALL
    def list_all(self):

        query = select(Incident).where(
            Incident.organization_id == self.organization_id
        ).order_by(
            Incident.created_at.desc()
        )

        return list(self.db.scalars(query).all())

    # UPDATE
    def update_description(
        self,
        incident_id: UUID,
        description: str
    ):

        incident = self.get(incident_id)

        if incident is None:
            return None

        incident.description = description

        self.db.flush()

        return incident

class LogRepository:
    """Both IDs are mandatory; never query logs by incident ID alone."""
    def __init__(self, db, organization_id, incident_id):
        self.db, self.organization_id, self.incident_id = db, organization_id, incident_id

    def add(self, **fields):
        row = LogRecord(organization_id=self.organization_id, incident_id=self.incident_id, **fields)
        self.db.add(row)
        self.db.flush()
        return row

    def list_all(self):
        return list(self.db.scalars(select(LogRecord).where(
            LogRecord.organization_id == self.organization_id,
            LogRecord.incident_id == self.incident_id
        ).order_by(LogRecord.timestamp, LogRecord.id)))


class InvestigationRepository:
    def __init__(self, db, organization_id, incident_id):
        self.db, self.organization_id, self.incident_id = db, organization_id, incident_id

    def save(self, result):
        self.db.add(Investigation(organization_id=self.organization_id,
                                  incident_id=self.incident_id, result=result))

    def latest(self):
        return self.db.scalar(select(Investigation).where(
            Investigation.organization_id == self.organization_id,
            Investigation.incident_id == self.incident_id
        ).order_by(Investigation.created_at.desc(), Investigation.id.desc()).limit(1))
