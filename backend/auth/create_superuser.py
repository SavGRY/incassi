"""
Create an administrator, or promote an existing user to administrator.

Run it inside the container, the password is asked on the terminal::

    docker compose exec fastapi python -m auth.create_superuser admin@example.com
"""

import argparse
import getpass
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from auth.services import get_password_hash
from core.db.database import SessionLocal
from core.db.models import User

__all__ = ["create_superuser"]

logger = logging.getLogger(__name__)


def create_superuser(db: Session, email: str, password: str | None) -> User:
    """
    Make ``email`` an administrator. A new user is created with ``password``;
    an existing one keeps their password and is only promoted.

    :param db: The session to write with, committed at the end
    :param email: The email of the administrator
    :param password: The password of a new user, ignored for an existing one
    :raise ValueError: if the user is new and no password is given
    :return: The administrator
    """
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        if not password:
            raise ValueError("A new administrator needs a password")
        user = User(email=email, password=get_password_hash(password))
        db.add(user)
        logger.info("Creating administrator %s", email)
    else:
        logger.info("Promoting %s to administrator", email)
    user.is_superuser = True
    db.commit()
    return user


def main() -> None:
    """
    Command line entry point: read the email from the arguments and, for a
    new user, the password from the terminal.
    """
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser(description="Create or promote an administrator")
    parser.add_argument("email")
    email = parser.parse_args().email

    with SessionLocal() as db:
        exists = db.scalar(select(User.id).where(User.email == email)) is not None
        password = None if exists else getpass.getpass("Password: ")
        try:
            create_superuser(db, email, password)
        except ValueError as e:
            parser.exit(1, f"{e}\n")


if __name__ == "__main__":
    main()
