import re
import secrets
from datetime import datetime, timedelta, UTC

import bcrypt
from passlib.context import CryptContext

from core.db.models import User
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ponytail: fixed lifetime, move to core/config.py settings when that exists
TOKEN_LIFETIME = timedelta(weeks=1)

__all__ = [
    "authenticate_user",
    "give_token_to_user",
    "check_user_already_registered",
    "validate_email",
    "verify_password",
    "get_password_hash",
]


def get_password_hash(password):
    if not password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Password is required"
        )
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    hashed_password = bcrypt.hashpw(password=pwd_bytes, salt=salt)
    return hashed_password


# Check if the provided password matches the stored password (hashed)
def verify_password(plain_password: str, hashed_password: str) -> bool:
    password_byte_enc = plain_password.encode("utf-8")
    clean_hex = hashed_password.replace(r"\x", "")
    try:
        real_hash_bytes = bytes.fromhex(clean_hex)
    except ValueError:
        # Fallback: se per caso il DB restituisce l'hash già pulito ($2b$...), lo codifichiamo normalmente
        real_hash_bytes = hashed_password.encode("utf-8")
    return bcrypt.checkpw(password=password_byte_enc, hashed_password=real_hash_bytes)


def authenticate_user(email: str, password: str, db: Session):
    # Todo: si ma c'è un  constraint sulla mail? Se si registrano + utenti con la stessa email?
    stmt = select(User).where(User.email == email)
    user = db.scalar(stmt)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="User not found"
        )
    # `user.password` is the hashed password stored in the db
    # `hashed_password_from_form` is the hashed password from the form
    # if they are not equal, the password is wrong
    if not verify_password(plain_password=password, hashed_password=user.password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Wrong password, try again"
        )
    return user


def give_token_to_user(user: User) -> None:
    """
    Give the user a fresh opaque token that expires after ``TOKEN_LIFETIME``.
    Any token handed out before stops working. Nothing is committed: the
    caller does it.

    :param user: The user that receives the token
    """
    user.token = secrets.token_urlsafe(32)
    user.token_expires_at = datetime.now(UTC) + TOKEN_LIFETIME


def check_user_already_registered(email: str, db: Session):
    user_in_db = db.scalar(select(User).where(User.email == email))

    if user_in_db:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User {email} already exists, please login",
        )


def validate_email(email: str):
    if not re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid email"
        )
