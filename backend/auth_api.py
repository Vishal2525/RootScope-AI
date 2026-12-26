import os
import re
import ssl
import smtplib
from email.message import EmailMessage
from time import time
from uuid import UUID, uuid4
from sqlalchemy.exc import IntegrityError
from sqlalchemy import update
from hashlib import sha256
from rate_limit import get_rate_limiter
from secrets import token_urlsafe

from fastapi import Response, APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from jwt.exceptions import InvalidTokenError

from database import get_db
from db_models import User, Organization, PersonalAccount, LoginSession, Membership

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
        default="", max_length=100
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
    principal: UUID | None = None
    owner: bool = False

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
    response: Response,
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

    if not request.organization_slug.strip():
        query = select(User).join(PersonalAccount, PersonalAccount.owner_id == User.id).where(
            PersonalAccount.email == request.email.strip().lower())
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

    return issue(db, user, response)


def issue(db, user, response):
    secret = token_urlsafe(48)
    session = LoginSession(user_id=user.id, digest=sha256(secret.encode()).hexdigest(),
                           expires=int(time()) + 604800, revoked=False)
    db.add(session)
    db.flush()
    token = create_access_token(user.id, user.organization_id, session_id=session.id)
    db.commit()
    response.set_cookie("rootscope_refresh", secret, max_age=604800, httponly=True,
                        secure=os.getenv("ROOTSCOPE_ENV") != "development", samesite="strict")
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=token)


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)):
    if request.headers.get("X-RootScope") != "browser":
        raise HTTPException(403, "Browser header required")
    secret = request.cookies.get("rootscope_refresh", "")
    digest = sha256(secret.encode()).hexdigest()
    session = db.scalar(select(LoginSession).where(LoginSession.digest == digest).with_for_update())
    if not session or session.expires <= time():
        raise unauthorized()
    if session.revoked:
        db.execute(update(LoginSession).where(LoginSession.user_id == session.user_id).values(revoked=True))
        db.commit()
        raise unauthorized()
    session.revoked = True
    return issue(db, db.get(User, session.user_id), response)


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

    if "sid" in payload:
        session = db.get(LoginSession, UUID(payload["sid"]))
        if not session or session.user_id != user.id or session.revoked or session.expires <= time():
            raise unauthorized()
    link = db.get(Membership, user.id)
    if link and not link.active:
        raise unauthorized()
    return CurrentUser(
        principal=link.principal if link else user.id,
        owner=link.owner if link else False,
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

class Signup(BaseModel):
    organization: str = Field(default="", max_length=100)
    full_name: str = Field(max_length=100)
    email: str = Field(max_length=255)
    password: str = Field(min_length=12, max_length=128)
    confirmation: str = Field(max_length=128)


class Verification(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    password: str = Field(max_length=128)


def deliver(address, token, purpose='Verify your RootScope AI account'):
    msg = EmailMessage()
    msg["From"] = os.environ["SMTP_FROM"]
    msg["To"] = address
    msg["Subject"] = purpose
    msg.set_content(f"Enter this verification code within 30 minutes: {token}")
    with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "465")),
                          timeout=10, context=ssl.create_default_context()) as smtp:
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)


def add_member(db, principal, org, role, owner=False):
    member = User(organization_id=org, email=principal.email, role=role,
                  password_hash=hash_password(token_urlsafe(48)))
    db.add(member)
    db.flush()
    db.add(Membership(member_id=member.id, principal=principal.id, active=True, owner=owner))
    return member


@router.post("/signup", status_code=201, response_model=TokenResponse)
def signup(data: Signup, request: Request, response: Response, db: Session = Depends(get_db),
           limiter=Depends(get_rate_limiter)):
    address = data.email.strip().lower()
    limiter("signup:ip:" + (request.client.host if request.client else "unknown"), 10, 600)
    limiter("signup:email:" + sha256(address.encode()).hexdigest(), 3, 1800)
    name, team_name = data.full_name.strip(), data.organization.strip()
    if not name or not re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9.-]+[.][a-z]{2,}", address):
        raise HTTPException(422, "Enter your full name and a valid email address.")
    if data.password != data.confirmation:
        raise HTTPException(422, "Passwords do not match.")
    if len(set(data.password)) < 6:
        raise HTTPException(422, "Use at least six different characters in your password.")
    conflict = HTTPException(409, "Unable to create this account. Try signing in or resetting your password.")
    password_hash = hash_password(data.password)
    try:
        account = db.get(PersonalAccount, address, with_for_update=True)
        if account and account.owner_id:
            raise conflict
        if not account:
            account = PersonalAccount(email=address)
            db.add(account)
        # Discard any pending pre-upgrade registration, including its password.
        account.full_name = name
        account.digest = account.pending_hash = None
        account.expires = 0
        home = Organization(name=name, slug="personal-" + uuid4().hex)
        db.add(home)
        db.flush()
        owner = User(email=address, password_hash=password_hash, organization_id=home.id, role="admin")
        db.add(owner)
        db.flush()
        account.owner_id = owner.id
        db.add(Membership(member_id=owner.id, principal=owner.id, active=True, owner=True))
        target = owner
        if team_name:
            team = Organization(name=team_name, slug="team-" + uuid4().hex)
            db.add(team)
            db.flush()
            target = add_member(db, owner, team.id, "admin", owner=True)
        return issue(db, target, response)
    except IntegrityError:
        db.rollback()
        raise conflict from None


@router.get("/usage")
def usage(user=Depends(get_current_user), db: Session = Depends(get_db)):
    from quotas import remaining
    from db_models import EvidenceFile
    from sqlalchemy import func
    today = int(time()) // 86400 * 86400
    count = db.scalar(select(func.count()).select_from(EvidenceFile).where(
        EvidenceFile.uploader == user.principal, EvidenceFile.uploaded >= today))
    size = db.scalar(select(func.sum(EvidenceFile.size)).where(EvidenceFile.uploader == user.principal)) or 0
    return {**remaining(db, user.principal),
            "uploads": max(0, int(os.getenv("DAILY_UPLOADS", "20")) - count),
            "storage_bytes": max(0, int(os.getenv("STORAGE_MB", "100")) * 1024**2 - size)}


@router.post("/logout")
def logout(response: Response, everywhere: bool = False, user=Depends(get_current_user),
           credentials=Depends(bearer), db: Session = Depends(get_db)):
    sid = decode_access_token(credentials.credentials).get("sid")
    ids = select(Membership.member_id).where(Membership.principal == user.principal)
    revoke = update(LoginSession).where((LoginSession.user_id == user.id) | LoginSession.user_id.in_(ids))
    if not everywhere:
        if not sid:
            raise unauthorized()
        revoke = revoke.where(LoginSession.id == UUID(sid))
    db.execute(revoke.values(revoked=True))
    db.commit()
    response.delete_cookie("rootscope_refresh")
    return {"signed_out": True}


@router.get("/sessions")
def sessions(user=Depends(get_current_user), db: Session = Depends(get_db)):
    return [{"id": row.id, "created": row.created_at, "expires": row.expires}
            for row in db.scalars(select(LoginSession).where(LoginSession.user_id == user.id,
                LoginSession.revoked.is_(False), LoginSession.expires > int(time())))]
