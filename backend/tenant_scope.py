from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import select
from db_models import Incident

from qdrant_client import models

from auth_api import CurrentUser


@dataclass(frozen=True)
class TenantScope:

    organization_id: UUID
    incident_id: UUID


    # Generate a tenant-scoped Qdrant filter
    def qdrant_filter(self):

        return models.Filter(
            must=[

                models.FieldCondition(
                    key="organization_id",
                    match=models.MatchValue(
                        value=str(self.organization_id)
                    )
                ),

                models.FieldCondition(
                    key="incident_id",
                    match=models.MatchValue(
                        value=str(self.incident_id)
                    )
                )
            ]
        )


    # Create metadata for new log evidence
    def evidence_payload(self, text: str):

        return {
            "organization_id": str(self.organization_id),
            "incident_id": str(self.incident_id),
            "text": text
        }


    # Filter documents before BM25 retrieval
    def filter_documents(self, documents):

        return [
            document
            for document in documents

            if document.get("organization_id") ==
                str(self.organization_id)

            and document.get("incident_id") ==
                str(self.incident_id)
        ]


    # Create a scoped LangGraph thread identifier
    def thread_id(self, run_id: UUID):

        return (
            f"{self.organization_id}:"
            f"{self.incident_id}:"
            f"{run_id}"
        )


# Verify that the incident belongs to the user
def resolve_incident_scope(
    db: Session,
    user: CurrentUser,
    incident_id: UUID
):

    # Always consult PostgreSQL for ownership; fetch only the primary key.
    owned_id = db.scalar(select(Incident.id).where(
        Incident.id == incident_id,
        Incident.organization_id == user.organization_id
    ))
    if owned_id is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return TenantScope(organization_id=user.organization_id, incident_id=owned_id)
