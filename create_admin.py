import getpass

from app import models  # noqa: F401
from app.auth import hash_password
from app.database import Base, SessionLocal, engine
from app.models import User


def main():
    Base.metadata.create_all(bind=engine)
    email = input("Admin email: ").strip().lower()
    password = getpass.getpass("Admin password (8+ characters): ")
    if "@" not in email or len(password) < 8:
        print("Enter a valid email and a password of 8 or more characters.")
        return
    db = SessionLocal()
    try:
        if db.query(User).filter(User.email == email).first():
            print("A user with that email already exists.")
            return
        db.add(User(name="Admin", email=email, password_hash=hash_password(password),
                    role="admin", verified=True, address="", latitude=0.0, longitude=0.0))
        db.commit()
        print("Admin created.")
    finally:
        db.close()


if __name__ == "__main__":
    main()