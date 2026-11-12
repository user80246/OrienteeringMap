from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=128)
    name: str = Field(min_length=1, max_length=40)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserPublic(BaseModel):
    id: str
    email: str
    name: str
    created_at: datetime


class MeOut(UserPublic):
    # /auth/me only: True exclusively in the local single-machine
    # edition (ORIMAP_LOCAL=1), where /me auto-signs-in the seeded
    # demo account when there is no session. The online deployment
    # always reports False and requires a real login.
    local_mode: bool = False
