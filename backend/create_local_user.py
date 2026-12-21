"""Trusted local provisioning CLI. Never expose this as a public endpoint."""
import argparse
import getpass
from sqlalchemy import select
from database import SessionLocal
from db_models import Organization, User
from auth_security import hash_password


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--org", required=True, help="Organization slug")
    parser.add_argument("--name", help="Organization name for a new organization")
    parser.add_argument("--email", required=True)
    parser.add_argument("--role", choices=["admin", "engineer", "viewer"], required=True)
    args = parser.parse_args()
    slug, email = args.org.strip().lower(), args.email.strip().lower()
    if not slug or len(slug) > 100 or "@" not in email or len(email) > 255:
        parser.error("Invalid organization slug or email")
    password = getpass.getpass("New password (at least 12 characters): ")
    if not 12 <= len(password) <= 256 or password != getpass.getpass("Confirm password: "):
        parser.error("Invalid password length or passwords do not match")
    with SessionLocal.begin() as db:
        org = db.scalar(select(Organization).where(Organization.slug == slug))
        if org is None:
            if not args.name or len(args.name) > 100:
                parser.error("Use --name to create a new organization")
            org = Organization(name=args.name, slug=slug)
            db.add(org)
            db.flush()
        if db.scalar(select(User).where(User.organization_id == org.id, User.email == email)):
            parser.error("User already exists; this command does not reset passwords")
        db.add(User(organization_id=org.id, email=email, role=args.role,
                    password_hash=hash_password(password)))
    print("User created successfully.")


if __name__ == "__main__":
    main()
