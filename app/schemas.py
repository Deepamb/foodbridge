from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def parse_pickup_time(value):
    """Accepts '2026-12-09 10:30 PM' (12-hour). The older '2026-12-09T22:30:00' still works."""
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        text = " ".join(value.strip().upper().split())
        for fmt in ("%Y-%m-%d %I:%M %p", "%Y-%m-%d %I:%M%p"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                pass
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValueError('Use the format "2026-12-09 10:30 PM"')


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=255)
    password: str = Field(min_length=8, max_length=72)
    role: Literal["donor", "ngo"]  # admins are not created through public sign-up
    address: str = Field(default="", max_length=255)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    telegram_chat_id: str | None = None


class ListingCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=500)
    servings: int = Field(ge=1, le=1000)
    pickup_by: datetime = Field(examples=["2026-12-09 10:30 PM"])
    address: str | None = Field(default=None, max_length=255)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @field_validator("pickup_by", mode="before")
    @classmethod
    def read_pickup(cls, value):
        return parse_pickup_time(value)


class ListingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    servings: int | None = Field(default=None, ge=1, le=1000)
    pickup_by: datetime | None = Field(default=None, examples=["2026-12-09 10:30 PM"])

    @field_validator("pickup_by", mode="before")
    @classmethod
    def read_pickup(cls, value):
        return parse_pickup_time(value)