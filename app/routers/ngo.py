import math
from datetime import timezone
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..auth import require_role
from ..database import get_db, utcnow
from ..models import Claim, Listing, User

router = APIRouter(prefix="/ngo", tags=["ngo"])

IST = ZoneInfo("Asia/Kolkata")
TRAVEL_SPEED_KMH = 20  # rough city speed, used to estimate travel time


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance between two points on Earth in km (haversine formula)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def pickup_text(listing: Listing) -> str:
    local = listing.pickup_by.replace(tzinfo=timezone.utc).astimezone(IST)
    return local.strftime("%d %b %Y, %I:%M %p")


@router.get("/nearby")
def nearby(
    radius_km: float = Query(5, gt=0, le=100),
    sort: Literal["distance", "smart"] = "distance",
    db: Session = Depends(get_db),
    user: User = Depends(require_role("ngo")),
):
    """Available, unexpired listings within radius_km.
    sort=distance: closest first.
    sort=smart: hides food you cannot reach before the deadline, then ranks by distance and urgency."""
    now = utcnow()
    rows = db.query(Listing).filter(Listing.status == "available", Listing.pickup_by > now).all()
    items = []
    for listing in rows:
        d = distance_km(user.latitude, user.longitude, listing.latitude, listing.longitude)
        if d > radius_km:
            continue
        minutes_left = int((listing.pickup_by - now).total_seconds() // 60)
        travel_minutes = round(d / TRAVEL_SPEED_KMH * 60)
        items.append((d, minutes_left, travel_minutes, listing))

    if sort == "smart":
        items = [i for i in items if i[2] <= i[1]]               # reachable before the deadline
        items.sort(key=lambda i: i[0] + (i[1] / 60) * 0.5)       # lower score = closer and more urgent
    else:
        items.sort(key=lambda i: i[0])

    result = []
    for d, minutes_left, travel_minutes, listing in items:
        donor = db.get(User, listing.donor_id)
        result.append({
            "id": listing.id, "title": listing.title, "description": listing.description,
            "servings": listing.servings, "donor": donor.name if donor else None,
            "address": listing.address, "distance_km": round(d, 2),
            "travel_minutes_estimate": travel_minutes, "minutes_left": minutes_left,
            "pickup_by_ist": pickup_text(listing),
        })
    return result


@router.post("/claims/{listing_id}", status_code=201)
def claim_listing(listing_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_role("ngo"))):
    if not user.verified:
        raise HTTPException(403, "Your NGO account is waiting for admin approval")
    # Lock this listing's row, so a second NGO has to wait until this transaction finishes.
    listing = db.query(Listing).filter(Listing.id == listing_id).with_for_update().first()
    if not listing:
        raise HTTPException(404, "Listing not found")
    if listing.status != "available":
        raise HTTPException(409, "This listing has already been claimed")
    if listing.pickup_by <= utcnow():
        raise HTTPException(409, "This listing has expired")

    listing.status = "claimed"
    db.add(Claim(listing_id=listing.id, ngo_id=user.id))
    try:
        db.commit()
    except IntegrityError:
        # Safety net: the unique rule on claims.listing_id refused a second claim.
        db.rollback()
        raise HTTPException(409, "Someone else claimed this listing first")
    return {"message": "Claimed", "listing_id": listing.id, "title": listing.title,
            "address": listing.address, "pickup_by_ist": pickup_text(listing)}


@router.post("/claims/{listing_id}/picked-up")
def mark_picked_up(listing_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_role("ngo"))):
    listing = (db.query(Listing).join(Claim, Claim.listing_id == Listing.id)
               .filter(Listing.id == listing_id, Claim.ngo_id == user.id).first())
    if not listing:
        raise HTTPException(404, "You have not claimed this listing")
    if listing.status != "claimed":
        raise HTTPException(409, "Only a claimed listing can be marked as picked up")
    listing.status = "picked_up"
    db.commit()
    return {"listing_id": listing.id, "status": listing.status}


@router.get("/claims")
def my_claims(db: Session = Depends(get_db), user: User = Depends(require_role("ngo"))):
    rows = (db.query(Claim, Listing)
            .join(Listing, Claim.listing_id == Listing.id)
            .filter(Claim.ngo_id == user.id)
            .order_by(Claim.claimed_at.desc()).all())
    return [{"listing_id": listing.id, "title": listing.title, "servings": listing.servings,
             "address": listing.address, "pickup_by_ist": pickup_text(listing),
             "status": listing.status} for claim, listing in rows]