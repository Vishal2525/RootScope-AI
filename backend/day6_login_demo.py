from uuid import uuid4
from secrets import token_urlsafe

from fastapi import FastAPI
from fastapi.testclient import TestClient

from database import SessionLocal
from db_models import Organization, User

from auth_security import hash_password
from auth_api import router


# Create a sample account
slug = f"auth-demo-{uuid4().hex[:8]}"
password = token_urlsafe(24)
email = "engineer@example.com"


with SessionLocal.begin() as db:

    organization = Organization(
        name="Authentication Demo",
        slug=slug
    )

    db.add(organization)
    db.flush()

    user = User(
        organization_id=organization.id,
        email=email,
        password_hash=hash_password(password),
        role="engineer"
    )

    db.add(user)

    print("PASS: Test user created")


# Create an isolated FastAPI application
app = FastAPI()

app.include_router(router)

client = TestClient(app)


# TEST 1: Valid login
response = client.post(
    "/auth/login",
    json={
        "organization_slug": slug,
        "email": email,
        "password": password
    }
)

assert response.status_code == 200

token = response.json()["access_token"]

print("PASS: Login successful")


# TEST 2: Access protected endpoint
response = client.get(
    "/auth/me",
    headers={
        "Authorization": f"Bearer {token}"
    }
)

assert response.status_code == 200
assert response.json()["role"] == "engineer"
assert "password_hash" not in response.json()

print("PASS: Authenticated user retrieved")


# TEST 3: Wrong password
response = client.post(
    "/auth/login",
    json={
        "organization_slug": slug,
        "email": email,
        "password": "wrong-password"
    }
)

assert response.status_code == 401

print("PASS: Wrong password rejected")


# TEST 4: Missing token
response = client.get("/auth/me")

assert response.status_code == 401

print("PASS: Missing token rejected")


# TEST 5: Invalid token
response = client.get(
    "/auth/me",
    headers={
        "Authorization": "Bearer invalid-token"
    }
)

assert response.status_code == 401

print("PASS: Invalid token rejected")


print("ALL LOGIN API CHECKS PASSED")