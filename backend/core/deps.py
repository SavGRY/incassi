from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from core.db.database import get_db
from core.db.models import User

__all__ = ["CurrentUser", "DbSession", "get_current_user"]

DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(
    db: DbSession, authorization: Annotated[str | None, Header()] = None
) -> User:
    """Return the user owning the `Authorization: Token <token>` header, or 401.

    The user comes from the request's own session, so an endpoint can change it
    and commit without reading it again.
    """
    if authorization is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing token")
    if not authorization.startswith("Token "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token format")
    token = authorization.removeprefix("Token ")
    user = db.scalar(select(User).where(User.token == token))
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
