import logging
from typing import Annotated

from fastapi import APIRouter, Form
from fastapi import Depends, HTTPException
from fastapi import status
from sqlalchemy.orm import Session

from core.db.database import get_db
from core.deps import CurrentUser, DbSession
from core.db.models import User
from .schema import UserFromForm
from .services import (
    authenticate_user,
    check_user_already_registered,
    get_password_hash,
    give_token_to_user,
    validate_email,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(path="/register", status_code=status.HTTP_201_CREATED)
async def register_user(payload: UserFromForm, db: Session = Depends(get_db)):
    """
    Register a new, not yet active, user.

    No token is given: only login opens a session.

    :param payload: The email and password of the new user
    :param db: The session of the request
    :raise HTTPException: 400 if the email or password is invalid, 409 if the
        email is already registered, 500 if the user cannot be saved
    :return: A confirmation message
    """
    validate_email(payload.email)
    check_user_already_registered(payload.email, db)

    password = payload.password.strip()
    hashed_password: str = get_password_hash(password=password)
    try:
        new_user: User = User(
            email=payload.email,
            password=hashed_password,
            is_active=False,
        )
        db.add(new_user)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Could not register %s", payload.email)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not register the user",
        )
    return {
        "message": f"User with email {new_user.email} has been successfully created"
    }


@router.post(path="/login")
async def login(
    email: Annotated[str, Form()],
    password: Annotated[str, Form()],
    db: Session = Depends(get_db),
) -> dict[str, str]:
    """
    Open a session, even if the db says one is already open.
    ``is_active`` stays ``True`` whenever the client loses its token without a
    logout (cleared storage, another device, a logout that never reached us):
    refusing the login there would lock the user out. A fresh token is issued
    instead, so any token handed out before stops working.

    :param email: The email of the user
    :param password: The password of the user
    :param db: The session of the request
    :raise HTTPException: 401 if the credentials are wrong
    :return: A confirmation message and the new token
    """
    user = authenticate_user(email=email, password=password, db=db)

    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    give_token_to_user(user)
    user.is_active = True
    db.commit()
    return {"message": "Login successful", "token": user.token}


@router.post(path="/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(user: CurrentUser, db: DbSession) -> None:
    """
    Close the session of the user owning the ``Authorization`` token and clear
    the token, so it stops working before its expiry. The token travels in the
    header, never in the query string: a URL ends up in access logs, proxies
    and browser history, so a token put there leaks.

    :param user: The user owning the token
    :param db: The session of the request
    """
    user.is_active = False
    user.token = None
    user.token_expires_at = None
    db.commit()
