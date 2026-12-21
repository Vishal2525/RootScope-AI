from uuid import uuid4

from database import SessionLocal

from repositories import (
    OrganizationRepository,
    IncidentRepository
)


# TRANSACTION 1: Create sample organizations and incident
with SessionLocal.begin() as db:

    org_repo = OrganizationRepository(db)

    company_a = org_repo.create(
        name="Company A",
        slug=f"demo-a-{uuid4().hex[:8]}"
    )

    company_b = org_repo.create(
        name="Company B",
        slug=f"demo-b-{uuid4().hex[:8]}"
    )

    company_a_id = company_a.id
    company_b_id = company_b.id

    incident_repo = IncidentRepository(
        db,
        company_a_id
    )

    incident = incident_repo.create(
        title="Payment API failure",
        service="payment-service",
        description="Payment API returns HTTP 500",
        severity="high"
    )

    incident_id = incident.id

    print("PASS: Organization created")
    print("PASS: Incident created")


# TRANSACTION 2: Read committed data
with SessionLocal.begin() as db:

    repo_a = IncidentRepository(db, company_a_id)
    repo_b = IncidentRepository(db, company_b_id)

    # Verify persistence across sessions
    incident = repo_a.get(incident_id)

    assert incident is not None

    print("PASS: Incident retrieved from database")

    # Verify organization isolation
    assert repo_b.get(incident_id) is None

    print("PASS: Cross-tenant access blocked")

    # Update description
    repo_a.update_description(
        incident_id,
        "Database connection timeout suspected"
    )

    print("PASS: Incident updated")


# TRANSACTION 3: Verify the updated data was committed
with SessionLocal.begin() as db:

    repo_a = IncidentRepository(db, company_a_id)

    incident = repo_a.get(incident_id)

    assert incident.description == (
        "Database connection timeout suspected"
    )

    print("PASS: Updated data persisted")
    print("ALL REPOSITORY CHECKS PASSED")