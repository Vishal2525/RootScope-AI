from uuid import uuid4
from secrets import token_urlsafe

from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient

from database import SessionLocal
from db_models import Organization, User
from auth_security import hash_password
from auth_api import router
from permissions import Permission, require_permission


app = FastAPI()
app.include_router(router)


@app.get("/demo/read")
def read_incident(
    user=Depends(
        require_permission(Permission.READ_INCIDENT)
    )
):
    return {"allowed": True}


@app.post("/demo/investigate")
def investigate(
    user=Depends(
        require_permission(
            Permission.START_INVESTIGATION
        )
    )
):
    return {"allowed": True}


@app.post("/demo/approve")
def approve(
    user=Depends(
        require_permission(
            Permission.APPROVE_REMEDIATION
        )
    )
):
    return {"allowed": True}


client = TestClient(app)

slug = f"rbac-demo-{uuid4().hex[:8]}"
password = token_urlsafe(24)


# Create three test users
with SessionLocal.begin() as db:

    org = Organization(
        name="RBAC Demo",
        slug=slug
    )

    db.add(org)
    db.flush()

    for role in ["viewer", "engineer", "admin"]:

        db.add(User(
            organization_id=org.id,
            email=f"{role}@example.com",
            password_hash=hash_password(password),
            role=role
        ))


# Expected HTTP status codes
expected = {
    "viewer": [200, 403, 403],
    "engineer": [200, 200, 403],
    "admin": [200, 200, 200]
}


for role in expected:

    login = client.post(
        "/auth/login",
        json={
            "organization_slug": slug,
            "email": f"{role}@example.com",
            "password": password
        }
    )

    assert login.status_code == 200

    token = login.json()["access_token"]

    headers = {
        "Authorization": f"Bearer {token}"
    }

    results = [

        client.get(
            "/demo/read",
            headers=headers
        ).status_code,

        client.post(
            "/demo/investigate",
            headers=headers
        ).status_code,

        client.post(
            "/demo/approve",
            headers=headers
        ).status_code
    ]

    assert results == expected[role]

    print(f"PASS: {role} permissions verified")


assert client.get("/demo/read").status_code == 401

print("PASS: Unauthenticated request rejected")

print("ALL RBAC CHECKS PASSED")