import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.auth import hash_password
from app.database import SessionLocal
from app.main import app
from app.models import Claim, User

IST = ZoneInfo("Asia/Kolkata")
PASSWORD = "password123"
ANITA = (12.9756, 77.6068)    # donor, MG Road
RAVI = (12.9784, 77.6408)     # NGO, Indiranagar, about 3.7 km from Anita
SECOND = (12.9352, 77.6245)   # second NGO, Koramangala


def when(hours):
    """A pick-up time `hours` from now, in the 12-hour format the API accepts."""
    return (datetime.now(IST) + timedelta(hours=hours)).strftime("%Y-%m-%d %I:%M %p")


def make_user(client, name, email, role, location, verified=True):
    r = client.post("/auth/register", json={
        "name": name, "email": email, "password": PASSWORD, "role": role,
        "address": "Test address", "latitude": location[0], "longitude": location[1]})
    assert r.status_code == 201, r.text
    user_id = r.json()["id"]
    if role == "ngo" and verified:  # approve the NGO directly, as an admin would
        db = SessionLocal()
        try:
            db.get(User, user_id).verified = True
            db.commit()
        finally:
            db.close()
    r = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}, user_id


def make_admin(client, email="admin@example.com"):
    db = SessionLocal()
    try:
        db.add(User(name="Admin", email=email, password_hash=hash_password(PASSWORD), role="admin",
                    verified=True, address="", latitude=0.0, longitude=0.0))
        db.commit()
    finally:
        db.close()
    r = client.post("/auth/login", data={"username": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def post_listing(client, headers, hours=3):
    r = client.post("/listings", headers=headers, json={
        "title": "Rice and dal", "description": "Vegetarian", "servings": 20,
        "pickup_by": when(hours)})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_duplicate_email_and_admin_signup_are_refused(client):
    make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    again = client.post("/auth/register", json={
        "name": "Anita", "email": "anita@example.com", "password": PASSWORD, "role": "donor",
        "latitude": 12.9, "longitude": 77.6})
    assert again.status_code == 409
    admin = client.post("/auth/register", json={
        "name": "Eve", "email": "eve@example.com", "password": PASSWORD, "role": "admin",
        "latitude": 12.9, "longitude": 77.6})
    assert admin.status_code == 422


def test_wrong_password_and_missing_token(client):
    make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    bad = client.post("/auth/login", data={"username": "anita@example.com", "password": "wrong-password"})
    assert bad.status_code == 401
    assert client.get("/auth/me").status_code == 401


def test_roles_are_enforced(client):
    donor, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ngo, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    # an NGO cannot post food
    assert client.post("/listings", headers=ngo, json={
        "title": "x", "servings": 1, "pickup_by": when(2)}).status_code == 403
    # a donor cannot search or claim
    assert client.get("/ngo/nearby", headers=donor).status_code == 403
    assert client.post("/ngo/claims/1", headers=donor).status_code == 403


def test_pickup_time_rules(client):
    donor, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    body = {"title": "Rice", "servings": 10}
    assert client.post("/listings", headers=donor, json={**body, "pickup_by": when(-1)}).status_code == 400
    assert client.post("/listings", headers=donor, json={**body, "pickup_by": when(30)}).status_code == 400
    assert client.post("/listings", headers=donor, json={**body, "pickup_by": "not a time"}).status_code == 422
    assert client.post("/listings", headers=donor, json={**body, "pickup_by": when(3)}).status_code == 201


def test_another_donor_cannot_edit_or_delete_my_listing(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    other, _ = make_user(client, "Other", "other@example.com", "donor", ANITA)
    listing_id = post_listing(client, anita)
    assert client.patch(f"/listings/{listing_id}", headers=other, json={"servings": 5}).status_code == 404
    assert client.delete(f"/listings/{listing_id}", headers=other).status_code == 404
    assert client.patch(f"/listings/{listing_id}", headers=anita, json={"servings": 5}).json()["servings"] == 5


def test_nearby_respects_the_radius_and_sorts_by_distance(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    post_listing(client, anita)
    wide = client.get("/ngo/nearby?radius_km=5", headers=ravi).json()
    assert len(wide) == 1 and 3 < wide[0]["distance_km"] < 4.5
    assert client.get("/ngo/nearby?radius_km=1", headers=ravi).json() == []


def test_a_listing_can_only_be_claimed_once(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    second, _ = make_user(client, "Second", "second@example.com", "ngo", SECOND)
    listing_id = post_listing(client, anita)

    assert client.post(f"/ngo/claims/{listing_id}", headers=ravi).status_code == 201
    assert client.post(f"/ngo/claims/{listing_id}", headers=ravi).status_code == 409
    assert client.post(f"/ngo/claims/{listing_id}", headers=second).status_code == 409
    assert client.get("/ngo/nearby?radius_km=10", headers=second).json() == []

    mine = client.get("/listings/mine", headers=anita).json()[0]
    assert mine["status"] == "claimed" and mine["claimed_by"] == "Ravi"


def test_a_claimed_listing_cannot_be_edited_or_deleted(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    listing_id = post_listing(client, anita)
    client.post(f"/ngo/claims/{listing_id}", headers=ravi)
    assert client.patch(f"/listings/{listing_id}", headers=anita, json={"servings": 5}).status_code == 409
    assert client.delete(f"/listings/{listing_id}", headers=anita).status_code == 409


def test_database_itself_refuses_two_claims_on_one_listing(client):
    """Even if the application code were bypassed, the unique rule on claims.listing_id holds."""
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    _, ravi_id = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    _, second_id = make_user(client, "Second", "second@example.com", "ngo", SECOND)
    listing_id = post_listing(client, anita)

    db = SessionLocal()
    try:
        db.add(Claim(listing_id=listing_id, ngo_id=ravi_id))
        db.commit()
        db.add(Claim(listing_id=listing_id, ngo_id=second_id))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_two_ngos_claiming_at_the_same_moment_only_one_wins(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    second, _ = make_user(client, "Second", "second@example.com", "ngo", SECOND)
    listing_id = post_listing(client, anita)

    barrier = threading.Barrier(2)

    def attempt(headers):
        c = TestClient(app)
        barrier.wait()  # both threads fire at the same moment
        return c.post(f"/ngo/claims/{listing_id}", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, [ravi, second]))

    assert sorted(results) == [201, 409]


def test_unverified_ngo_cannot_claim_until_an_admin_approves(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, ravi_id = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI, verified=False)
    admin = make_admin(client)
    listing_id = post_listing(client, anita)

    assert client.post(f"/ngo/claims/{listing_id}", headers=ravi).status_code == 403
    # only an admin may use the admin endpoints
    assert client.get("/admin/ngos", headers=ravi).status_code == 403
    assert client.get("/admin/ngos", headers=anita).status_code == 403
    assert client.post(f"/admin/ngos/{ravi_id}/approve", headers=ravi).status_code == 403

    pending = client.get("/admin/ngos", headers=admin).json()
    assert [n["email"] for n in pending] == ["ravi@example.com"]
    assert client.post(f"/admin/ngos/{ravi_id}/approve", headers=admin).json()["verified"] is True
    assert client.post(f"/ngo/claims/{listing_id}", headers=ravi).status_code == 201


def test_pickup_must_be_confirmed_by_both_sides_in_order(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    second, _ = make_user(client, "Second", "second@example.com", "ngo", SECOND)
    admin = make_admin(client)
    listing_id = post_listing(client, anita)
    client.post(f"/ngo/claims/{listing_id}", headers=ravi)

    assert client.post(f"/listings/{listing_id}/confirm", headers=anita).status_code == 409   # too early
    assert client.post(f"/ngo/claims/{listing_id}/picked-up", headers=second).status_code == 404  # not their claim
    assert client.post(f"/ngo/claims/{listing_id}/picked-up", headers=ravi).json()["status"] == "picked_up"
    assert client.post(f"/listings/{listing_id}/confirm", headers=anita).json()["status"] == "confirmed"

    stats = client.get("/admin/stats", headers=admin).json()
    assert stats["servings_shared"] == 20


def test_smart_sort_hides_food_that_cannot_be_reached_in_time(client):
    anita, _ = make_user(client, "Anita", "anita@example.com", "donor", ANITA)
    ravi, _ = make_user(client, "Ravi", "ravi@example.com", "ngo", RAVI)
    urgent = post_listing(client, anita, hours=0.1)   # about 6 minutes left, travel is about 11
    later = post_listing(client, anita, hours=5)

    by_distance = [i["id"] for i in client.get("/ngo/nearby?radius_km=10", headers=ravi).json()]
    smart = [i["id"] for i in client.get("/ngo/nearby?radius_km=10&sort=smart", headers=ravi).json()]
    assert set(by_distance) == {urgent, later}
    assert smart == [later]