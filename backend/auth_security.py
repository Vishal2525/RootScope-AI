import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import jwt

from jwt.exceptions import InvalidTokenError
from pwdlib import PasswordHash


# JWT configuration
SECRET_KEY = os.environ["ROOTSCOPE_JWT_SECRET"]
if len(SECRET_KEY.encode()) < 32:
    raise RuntimeError("ROOTSCOPE_JWT_SECRET must contain at least 32 bytes")

ALGORITHM = "HS256"

ISSUER = "rootscope"
AUDIENCE = "rootscope-api"

ACCESS_TOKEN_EXPIRE_MINUTES = 15


# Password hashing configuration
password_hasher = PasswordHash.recommended()


# Generate password hash
def hash_password(password: str) -> str:

    return password_hasher.hash(password)


# Verify password against stored hash
def verify_password(
    password: str,
    hashed_password: str
) -> bool:

    return password_hasher.verify(
        password,
        hashed_password
    )


# Generate JWT
def create_access_token(
    user_id: UUID,
    organization_id: UUID,
    expires_in: timedelta = timedelta(minutes=15),
    session_id: UUID | None = None
) -> str:

    now = datetime.now(timezone.utc)

    payload = {
        "sub": str(user_id),
        "organization_id": str(organization_id),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + expires_in,
        "jti": str(uuid4()),
        "token_use": "access"
    }

    if session_id:
        payload["sid"] = str(session_id)
    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM
    )


# Verify and decode JWT
def decode_access_token(token: str) -> dict:

    payload = jwt.decode(
        token,
        SECRET_KEY,
        algorithms=[ALGORITHM],
        issuer=ISSUER,
        audience=AUDIENCE,
        options={
            "require": [
                "sub",
                "organization_id",
                "iss",
                "aud",
                "iat",
                "exp",
                "jti",
                "token_use"
            ]
        }
    )

    if payload["token_use"] != "access":
        raise InvalidTokenError("Invalid token type")

    try:
        UUID(payload["sub"])
        UUID(payload["organization_id"])

    except (ValueError, TypeError, AttributeError):
        raise InvalidTokenError("Invalid identity")

    return payload