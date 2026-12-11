# FoodBridge: Surplus Food Sharing

FoodBridge connects people with surplus cooked food (hostel messes, restaurants, event organisers)
to nearby NGOs that can collect it before it spoils. It is a learning project: a FastAPI backend with a
PostgreSQL database and a simple web page.

> FoodBridge only connects people. It does not check food quality or safety, and it is not a replacement
> for food-safety rules. NGO approval by an admin reduces fake accounts but does not guarantee anything.

## Features
- Three roles: **donor**, **NGO** and **admin**, with permissions enforced on every endpoint
- Donors post listings (pick-up time within the next 24 hours), edit or delete them while available
- NGOs search nearby listings by distance (haversine formula), or use **smart ordering**, which hides food they cannot reach before the deadline and ranks the rest by distance and urgency
- **One claim per listing**, enforced two ways: a row lock while claiming, and a unique constraint in the database. If two NGOs claim at the same moment, exactly one wins
- NGOs must be **approved by an admin** before they can claim
- Pick-up flow: available, claimed, picked up (NGO), confirmed (donor)
- Unclaimed listings expire automatically (worked out when read, no background job)
- Admin totals: users by role, listings by status, servings shared
- Passwords hashed with bcrypt, login with JWT, times stored in UTC and shown in India time

## Tech stack
Python, FastAPI, Pydantic, SQLAlchemy, PostgreSQL, JWT, bcrypt, pytest, HTML/CSS/JavaScript

## Run locally
1. Create a PostgreSQL database (for example a free one on Neon) and a second one for tests.
2. Create a `.env` file in the project folder with three settings: SECRET_KEY, DATABASE_URL and TEST_DATABASE_URL.
3. Install and start:

        python -m venv venv
        venv\Scripts\activate
        pip install -r requirements.txt
        uvicorn app.main:app --reload

4. Create an admin (admins cannot register through the public API):

        python create_admin.py

Open http://127.0.0.1:8000 for the app and http://127.0.0.1:8000/docs for the API.

## Tests
The tests wipe and rebuild their tables, so they refuse to run unless `TEST_DATABASE_URL` is set, is
different from `DATABASE_URL`, and has a name containing "test".

        python -m pytest -v

They cover role checks, ownership, pick-up time rules, nearby search, the one-claim rule at both the
application and database level, a concurrent double-claim race, admin approval and the pick-up flow.

## Project structure
- `app/` : models, authentication, routers (`auth_routes`, `listings`, `ngo`, `admin`)
- `static/index.html` : the web page
- `tests/` : pytest tests
- `create_admin.py` : creates an admin account

## Design decisions
- **Claim safety:** the listing row is locked (`SELECT ... FOR UPDATE`) while it is claimed, and `claims.listing_id` is unique, so the database refuses a second claim even if the application code were bypassed.
- **Ownership:** a donor asking for another donor's listing gets 404, not 403, so listing ids are not revealed.
- **Expiry:** status is derived from the pick-up time when read, so nothing needs to run in the background.

## Limitations and possible improvements
- No real-world verification of NGOs beyond admin approval, and no food-safety checks
- Smart ordering is a simple heuristic (20 km/h travel speed, distance plus urgency)
- Nearby search computes distances in Python; PostGIS would scale better
- Ideas: notifications, a map view, rate limiting, Docker, a hosted demo, CI