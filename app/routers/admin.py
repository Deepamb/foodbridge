from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db
from ..models import Listing, User

router = APIRouter(prefix="/admin", tags=["admin"])


def ngo_json(u: User):
    return {"id": u.id, "name": u.name, "email": u.email, "address": u.address, "verified": u.verified}


def get_ngo(db: Session, ngo_id: int) -> User:
    ngo = db.query(User).filter(User.id == ngo_id, User.role == "ngo").first()
    if not ngo:
        raise HTTPException(404, "NGO not found")
    return ngo


@router.get("/ngos")
def list_ngos(status: Literal["pending", "approved", "all"] = "pending",
              db: Session = Depends(get_db), admin: User = Depends(require_role("admin"))):
    query = db.query(User).filter(User.role == "ngo")
    if status == "pending":
        query = query.filter(User.verified == False)  # noqa: E712
    elif status == "approved":
        query = query.filter(User.verified == True)  # noqa: E712
    return [ngo_json(u) for u in query.order_by(User.id).all()]


@router.post("/ngos/{ngo_id}/approve")
def approve_ngo(ngo_id: int, db: Session = Depends(get_db), admin: User = Depends(require_role("admin"))):
    ngo = get_ngo(db, ngo_id)
    ngo.verified = True
    db.commit()
    return ngo_json(ngo)


@router.post("/ngos/{ngo_id}/revoke")
def revoke_ngo(ngo_id: int, db: Session = Depends(get_db), admin: User = Depends(require_role("admin"))):
    ngo = get_ngo(db, ngo_id)
    ngo.verified = False
    db.commit()
    return ngo_json(ngo)


@router.get("/stats")
def stats(db: Session = Depends(get_db), admin: User = Depends(require_role("admin"))):
    by_status = {status: {"listings": count, "servings": int(servings)}
                 for status, count, servings in db.query(
                     Listing.status, func.count(Listing.id), func.coalesce(func.sum(Listing.servings), 0)
                 ).group_by(Listing.status).all()}
    shared = sum(by_status.get(s, {}).get("servings", 0) for s in ("picked_up", "confirmed"))
    users = {role: count for role, count in db.query(User.role, func.count(User.id)).group_by(User.role).all()}
    return {"users_by_role": users, "listings_by_status": by_status, "servings_shared": shared}