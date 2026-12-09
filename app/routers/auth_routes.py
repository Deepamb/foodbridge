from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from ..auth import create_token, get_current_user, hash_password, require_role, verify_password
from ..database import get_db
from ..models import User
from ..schemas import UserCreate

router = APIRouter(prefix="/auth", tags=["auth"])


def user_json(u: User):
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role,
            "verified": u.verified, "address": u.address,
            "latitude": u.latitude, "longitude": u.longitude,
            "telegram_chat_id": u.telegram_chat_id}


@router.post("/register", status_code=201)
def register(data: UserCreate, db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "Email already registered")
    user = User(
        name=data.name, email=email, password_hash=hash_password(data.password),
        role=data.role,
        verified=(data.role == "donor"),  # donors are verified at once; NGOs wait for an admin
        address=data.address, latitude=data.latitude, longitude=data.longitude,
        telegram_chat_id=data.telegram_chat_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user_json(user)


@router.post("/login")
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == form.username.lower()).first()
    if not user or not verify_password(form.password, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"access_token": create_token(user.id), "token_type": "bearer"}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return user_json(user)


@router.get("/donor-check")
def donor_check(user: User = Depends(require_role("donor"))):
    """Temporary endpoint to prove role checks work. We remove it in Stage 3."""
    return {"message": f"Hello donor {user.name}"}