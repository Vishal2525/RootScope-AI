"""A team member has an organization-local User for existing composite foreign keys."""
from hashlib import sha256
import os
from secrets import token_urlsafe
from time import time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select, update, delete

from auth_api import add_member, get_current_user, issue, deliver, Verification
from auth_security import hash_password, verify_password
from database import get_db
from db_models import Incident, Organization, User, Membership, Invitation, LoginSession, PersonalAccount
from rate_limit import get_rate_limiter

router = APIRouter()


class Name(BaseModel):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


class Role(BaseModel):
    role: Literal["admin", "engineer", "viewer"]


class Invite(Role):
    email: str = Field(max_length=255, pattern=r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+[.][a-zA-Z]{2,}$")


class Code(BaseModel):
    token: str = Field(min_length=32, max_length=128)


class Address(BaseModel):
    email: str = Field(max_length=255)


def personal(user, db):
    result = db.get(PersonalAccount, user.email)
    if not result or result.owner_id != user.principal:
        raise HTTPException(403, "Personal account required")
    return result


def team(org, user, manage=False):
    if org != user.organization_id or user.principal == user.id:
        raise HTTPException(404, "Team unavailable")
    if manage and user.role != "admin":
        raise HTTPException(403, "Administrator required")


@router.get("/workspaces")
def workspaces(user=Depends(get_current_user), db=Depends(get_db)):
    rows = db.execute(select(Organization, Membership, User).select_from(Membership)
        .join(User, Membership.member_id == User.id)
        .join(Organization, User.organization_id == Organization.id)
        .where(Membership.principal == user.principal, Membership.active.is_(True)))
    return [dict(id=o.id, name=o.name, role="owner" if m.owner else u.role) for o, m, u in rows]


@router.post("/workspaces")
def create(body: Name, user=Depends(get_current_user), db=Depends(get_db)):
    personal(user, db)
    db.get(User, user.principal, with_for_update=True)
    org = Organization(name=body.name.strip(), slug="team-" + uuid4().hex)
    db.add(org)
    db.flush()
    add_member(db, db.get(User, user.principal), org.id, "admin", True)
    db.commit()
    return {"id": org.id}


@router.post("/workspaces/{org}/switch")
def switch(org: UUID, response: Response, user=Depends(get_current_user), db=Depends(get_db)):
    target = db.scalar(select(User).join(Membership, Membership.member_id == User.id).where(
        User.organization_id == org, Membership.principal == user.principal, Membership.active.is_(True)))
    if not target:
        raise HTTPException(404, "Workspace unavailable")
    return issue(db, target, response)


def send_code(address, code, purpose):
    result = {"message": "If eligible, check your email."}
    if os.getenv("ROOTSCOPE_ENV") == "development" and os.getenv("DEV_EMAIL") == "1":
        result["development_code"] = code
    else:
        try:
            deliver(address, code, purpose)
        except (KeyError, OSError):
            raise HTTPException(503, "Mail unavailable") from None
    return result


@router.post("/workspaces/{org}/invite")
def invite(org: UUID, body: Invite, user=Depends(get_current_user), db=Depends(get_db),
           limiter=Depends(get_rate_limiter)):
    team(org, user, True)
    if not user.owner and body.role == "admin":
        raise HTTPException(403, "Owner required")
    limiter("invite:" + str(user.principal), 10, 3600)
    token = token_urlsafe(32)
    address = body.email.lower()
    db.execute(delete(Invitation).where(Invitation.organization_id == org, Invitation.email == address))
    db.add(Invitation(organization_id=org, email=address, role=body.role,
                      digest=sha256(token.encode()).hexdigest(), expires=int(time()) + 1800))
    result = send_code(address, token, "Join a RootScope AI team")
    db.commit()
    return result


@router.post("/workspaces/accept")
def accept(body: Code, user=Depends(get_current_user), db=Depends(get_db)):
    personal(user, db)
    invitation = db.scalar(select(Invitation).where(Invitation.email == user.email,
        Invitation.digest == sha256(body.token.encode()).hexdigest(),
        Invitation.expires > int(time())).with_for_update())
    if not invitation:
        raise HTTPException(400, "Invalid invitation")
    org = invitation.organization_id
    existing = db.scalar(select(User).where(User.organization_id == org, User.email == user.email))
    if existing:
        link = db.get(Membership, existing.id)
        if not link or link.active or link.principal != user.principal:
            raise HTTPException(409, "Already a member")
        existing.role = invitation.role
        link.active = True
    else:
        add_member(db, db.get(User, user.principal), org, invitation.role)
    db.delete(invitation)
    db.commit()
    return {"id": org}


@router.get("/workspaces/{org}/members")
def members(org: UUID, user=Depends(get_current_user), db=Depends(get_db)):
    team(org, user)
    rows = db.execute(select(User, Membership).join(Membership, Membership.member_id == User.id)
                      .where(User.organization_id == org, Membership.active.is_(True)))
    return [dict(id=u.id, email=u.email, role="owner" if m.owner else u.role) for u, m in rows]


def edit_member(org, key, role, user, db):
    team(org, user, True)
    target = db.scalar(select(User).where(User.id == key, User.organization_id == org).with_for_update())
    link = db.get(Membership, key) if target else None
    if not link or not link.active:
        raise HTTPException(404, "Member unavailable")
    if link.owner or (not user.owner and "admin" in (target.role, role)):
        raise HTTPException(403, "Protected role")
    if role:
        target.role = role
    else:
        link.active = False
        db.execute(update(LoginSession).where(LoginSession.user_id == key).values(revoked=True))
    db.execute(delete(Invitation).where(Invitation.organization_id == org, Invitation.email == target.email))
    db.commit()
    return {"updated": True}


@router.patch("/workspaces/{org}/members/{key}")
def change(org: UUID, key: UUID, body: Role, user=Depends(get_current_user), db=Depends(get_db)):
    return edit_member(org, key, body.role, user, db)


@router.delete("/workspaces/{org}/members/{key}")
def remove(org: UUID, key: UUID, user=Depends(get_current_user), db=Depends(get_db)):
    return edit_member(org, key, None, user, db)


@router.patch("/users/me")
def profile(body: Name, user=Depends(get_current_user), db=Depends(get_db)):
    account = personal(user, db)
    account.full_name = body.name.strip()
    db.commit()
    return {"name": account.full_name}


@router.post("/auth/forgot-password")
def forgot(body: Address, request: Request, db=Depends(get_db), limiter=Depends(get_rate_limiter)):
    limiter("forgot:" + (request.client.host if request.client else "unknown"), 5, 600)
    account = db.get(PersonalAccount, body.email.strip().lower(), with_for_update=True)
    if not account or not account.owner_id:
        return {"message": "If eligible, check your email."}
    code = token_urlsafe(32)
    account.digest = sha256(code.encode()).hexdigest()
    account.expires = int(time()) + 1800
    result = send_code(account.email, code, "Reset your RootScope AI password")
    db.commit()
    return result


def change_secret(account, password, db):
    if len(password) < 12 or len(set(password)) < 6:
        raise HTTPException(422, "Password too weak")
    db.get(User, account.owner_id).password_hash = hash_password(password)
    account.digest = None
    ids = select(Membership.member_id).where(Membership.principal == account.owner_id)
    db.execute(update(LoginSession).where(LoginSession.user_id.in_(ids)).values(revoked=True))
    db.commit()
    return {"updated": True}


@router.post("/auth/reset-password")
def reset(body: Verification, db=Depends(get_db)):
    account = db.scalar(select(PersonalAccount).where(PersonalAccount.owner_id.is_not(None),
        PersonalAccount.digest == sha256(body.token.encode()).hexdigest(),
        PersonalAccount.expires > int(time())).with_for_update())
    if not account:
        raise HTTPException(400, "Invalid reset code")
    return change_secret(account, body.password, db)


class Password(BaseModel):
    current: str = Field(max_length=128)
    password: str = Field(max_length=128)


@router.post("/users/change-password")
def password(body: Password, user=Depends(get_current_user), db=Depends(get_db)):
    account = personal(user, db)
    if not verify_password(body.current, db.get(User, user.principal).password_hash):
        raise HTTPException(403, "Invalid password")
    return change_secret(account, body.password, db)


class Closure(BaseModel):
    confirmation: str
    password: str = Field(max_length=128)


@router.delete("/users/me")
def close_account(body: Closure, response: Response, user=Depends(get_current_user), db=Depends(get_db)):
    if user.id != user.principal:
        raise HTTPException(409, "Switch to your personal workspace first")
    identity = db.get(User, user.id, with_for_update=True)
    account = personal(user, db)
    if body.confirmation != "DELETE " + user.email or not verify_password(body.password, identity.password_hash):
        raise HTTPException(403, "Confirmation or password invalid")
    links = list(db.scalars(select(Membership).where(Membership.principal == user.id).with_for_update()))
    if any(m.owner and m.member_id != user.id for m in links):
        raise HTTPException(409, "Team owners cannot delete their accounts")
    if db.scalar(select(Incident.id).where(Incident.organization_id == user.organization_id).limit(1)):
        raise HTTPException(409, "Personal incidents require a retention review before account deletion")
    for link in links:
        member = db.get(User, link.member_id)
        member.email = f"closed-{uuid4().hex}@invalid.local"
        member.password_hash = hash_password(token_urlsafe(48))
        link.active = False
    db.get(Organization, user.organization_id).name = "Closed workspace"
    db.execute(delete(Invitation).where(Invitation.email == user.email))
    db.execute(delete(LoginSession).where(LoginSession.user_id.in_([m.member_id for m in links])))
    db.delete(account)
    db.commit()
    response.delete_cookie("rootscope_refresh")
    return {"closed": True}


@router.delete("/auth/sessions/{key}")
def revoke_session(key: UUID, user=Depends(get_current_user), db=Depends(get_db)):
    result = db.execute(update(LoginSession).where(LoginSession.user_id == user.id,
                        LoginSession.id == key).values(revoked=True))
    if not result.rowcount:
        raise HTTPException(404, "Unknown session")
    db.commit()
    return {"revoked": True}


@router.get("/users/me")
def read_profile(user=Depends(get_current_user), db=Depends(get_db)):
    return {"email": user.email, "name": personal(user, db).full_name}
