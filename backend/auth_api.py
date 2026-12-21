from uuid import UUID
from hashlib import sha256
from rate_limit import get_rate_limiter
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from jwt.exceptions import InvalidTokenError

from database import get_db
from db_models import User, Organization

from auth_security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token
)


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"]
)

bearer = HTTPBearer(auto_error=False)

DUMMY_HASH = hash_password(token_urlsafe(32))


# Login request schema
class LoginRequest(BaseModel):

    organization_slug: str = Field(
        min_length=1, max_length=100
    )

    email: str = Field(
        min_length=1, max_length=255
    )

    password: str = Field(
        min_length=1, max_length=256
    )


# Login response schema
class TokenResponse(BaseModel):

    access_token: str
    token_type: str = "bearer"


# Safe user response without password hash
class CurrentUser(BaseModel):

    id: UUID
    organization_id: UUID
    email: str
    role: str


def unauthorized():

    return HTTPException(
        status_code=401,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"}
    )


# Login endpoint
@router.post("/login", response_model=TokenResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    limiter=Depends(get_rate_limiter)
):

    # Both identity and source limits reduce password-guessing attempts.
    identity = sha256((request.organization_slug.strip().lower() + "\0" +
                       request.email.strip().lower()).encode()).hexdigest()
    host = http_request.client.host if http_request.client else "unknown"
    limiter("login:ip:" + host, 30, 60)
    limiter("login:identity:" + identity, 10, 60)

    query = (
        select(User)
        .join(
            Organization,
            Organization.id == User.organization_id
        )
        .where(
            Organization.slug ==
                request.organization_slug.strip().lower(),

            User.email == request.email.strip().lower()
        )
    )

    user = db.scalar(query)

    # Perform hash verification even if user is missing
    stored_hash = (
        user.password_hash
        if user is not None
        else DUMMY_HASH
    )

    valid_password = verify_password(
        request.password,
        stored_hash
    )

    if user is None or not valid_password:
        raise unauthorized()

    token = create_access_token(
        user.id,
        user.organization_id
    )

    return TokenResponse(access_token=token)


# Verify the authenticated user
def get_current_user(
    credentials: HTTPAuthorizationCredentials | None =
        Depends(bearer),

    db: Session = Depends(get_db)
):

    if credentials is None:
        raise unauthorized()

    try:

        payload = decode_access_token(
            credentials.credentials
        )

        user_id = UUID(payload["sub"])

        organization_id = UUID(
            payload["organization_id"]
        )

    except InvalidTokenError:
        raise unauthorized()

    query = select(User).where(
        User.id == user_id,
        User.organization_id == organization_id
    )

    user = db.scalar(query)

    if user is None:
        raise unauthorized()

    return CurrentUser(
        id=user.id,
        organization_id=user.organization_id,
        email=user.email,
        role=user.role
    )


# Protected endpoint
@router.get("/me", response_model=CurrentUser)
def get_me(
    user: CurrentUser = Depends(get_current_user)
):

    return user