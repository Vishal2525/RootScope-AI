"""Reserve against UTC calendar days. Count attempted investigations."""
from contextlib import contextmanager
import os
from time import time
from fastapi import HTTPException
from sqlalchemy import func, select, update
from db_models import InvestigationSlot as Slot, User


def remaining(db, user_id):
    now = int(time())
    count = select(func.count()).select_from(Slot).where(Slot.user_id == user_id)
    today = db.scalar(count.where(Slot.started >= now - now % 86400))
    running = db.scalar(count.where(Slot.active.is_(True)))
    return {
        "investigations": max(0, int(os.getenv("DAILY_INVESTIGATIONS", "5")) - today),
        "simultaneous": max(0, int(os.getenv("MAX_SIMULTANEOUS", "2")) - running),
    }


@contextmanager
def reserve(db, user_id):
    # Serialize admissions on the user row before counting, including on SQLite.
    db.execute(update(User).where(User.id == user_id).values(role=User.role))
    if not all(remaining(db, user_id).values()):
        db.rollback()
        raise HTTPException(429, "Investigation quota exhausted")
    slot = Slot(user_id=user_id, started=int(time()), active=True)
    db.add(slot)
    db.flush()
    key = slot.id
    db.commit()
    try:
        yield
    finally:
        db.rollback()
        db.execute(update(Slot).where(Slot.id == key).values(active=False))
        db.commit()
