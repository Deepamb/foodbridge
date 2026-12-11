from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db, utcnow
from ..models import Claim, Listing, User
from ..schemas import ListingCreate, ListingUpdate

router = APIRouter(prefix="/listings", tags=["listings"])

IST = ZoneInfo("Asia/Kolkata")
MAX_WINDOW = timedelta(hours=24)  # food can only be listed up to 24 hours ahead


def to_utc_naive(dt: datetime) -> datetime:
    """A time without a time zone is read as India time, then stored in UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=IST)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def check_pickup(pickup_utc: datetime):
    now = utcnow()
    if pickup_utc <= now:
        raise HTTPException(400, "Pick-up time must be in the future")
    if pickup_utc > now + MAX_WINDOW:
        raise HTTPException(400, "Pick-up time must be within the next 24 hours")


def effective_status(listing: Listing) -> str:
    """An unclaimed listing counts as expired once its pick-up time has passed."""
    if listing.status == "available" and listing.pickup_by <= utcnow():
        return "expired"
    return listing.status


def listing_json(listing: Listing, db: Session):
    claim = db.query(Claim).filter(Claim.listing_id == listing.id).first()
    ngo = db.get(User, claim.ngo_id) if claim else None
    local = listing.pickup_by.replace(tzinfo=timezone.utc).astimezone(IST)
    return {
        "id": listing.id, "title": listing.title, "description": listing.description,
        "servings": listing.servings, "address": listing.address,
        "latitude": listing.latitude, "longitude": listing.longitude,
        "pickup_by_ist": local.strftime("%d %b %Y, %I:%M %p"),
        "status": effective_status(listing),
        "claimed_by": ngo.name if ngo else None,
    }


def get_own_listing(db: Session, user: User, listing_id: int) -> Listing:
    """Return the listing only if this donor owns it, otherwise 404."""
    listing = db.query(Listing).filter(Listing.id == listing_id, Listing.donor_id == user.id).first()
    if not listing:
        raise HTTPException(404, "Listing not found")
    return listing


@router.post("", status_code=201)
def create_listing(data: ListingCreate, db: Session = Depends(get_db),
                   user: User = Depends(require_role("donor"))):
    pickup = to_utc_naive(data.pickup_by)
    check_pickup(pickup)
    if (data.latitude is None) != (data.longitude is None):
        raise HTTPException(400, "Give both latitude and longitude, or neither")
    listing = Listing(
        donor_id=user.id, title=data.title, description=data.description,
        servings=data.servings, pickup_by=pickup,
        address=data.address if data.address is not None else user.address,
        latitude=data.latitude if data.latitude is not None else user.latitude,
        longitude=data.longitude if data.longitude is not None else user.longitude,
    )
    db.add(listing)
    db.commit()
    db.refresh(listing)
    return listing_json(listing, db)


@router.get("/mine")
def my_listings(db: Session = Depends(get_db), user: User = Depends(require_role("donor"))):
    rows = db.query(Listing).filter(Listing.donor_id == user.id).order_by(Listing.created_at.desc()).all()
    return [listing_json(row, db) for row in rows]


@router.patch("/{listing_id}")
def update_listing(listing_id: int, data: ListingUpdate, db: Session = Depends(get_db),
                   user: User = Depends(require_role("donor"))):
    listing = get_own_listing(db, user, listing_id)
    if effective_status(listing) != "available":
        raise HTTPException(409, "Only available listings can be edited")
    changes = data.model_dump(exclude_unset=True)
    if "pickup_by" in changes:
        if changes["pickup_by"] is None:
            del changes["pickup_by"]
        else:
            pickup = to_utc_naive(changes["pickup_by"])
            check_pickup(pickup)
            changes["pickup_by"] = pickup
    for key, value in changes.items():
        if value is not None:
            setattr(listing, key, value)
    db.commit()
    return listing_json(listing, db)


@router.delete("/{listing_id}", status_code=204)
def delete_listing(listing_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_role("donor"))):
    listing = get_own_listing(db, user, listing_id)
    if listing.status != "available":
        raise HTTPException(409, "A claimed listing cannot be deleted")
    db.delete(listing)
    db.commit()
    return Response(status_code=204)


@router.post("/{listing_id}/confirm")
def confirm_pickup(listing_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_role("donor"))):
    listing = get_own_listing(db, user, listing_id)
    if listing.status != "picked_up":
        raise HTTPException(409, "The NGO has not marked this listing as picked up yet")
    listing.status = "confirmed"
    db.commit()
    return listing_json(listing, db)