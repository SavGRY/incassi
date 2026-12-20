import pytest
from sqlalchemy import delete

from auth.services import give_token_to_user, get_password_hash
from core.db.database import SessionLocal
from core.db.models import User

__all__ = ["active_user", "auth_headers", "db_session", "TEST_EMAIL", "TEST_PASSWORD"]

TEST_EMAIL = "auth-tests@example.com"
TEST_PASSWORD = "testpassword123"


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _wipe(db_session):
    db_session.execute(delete(User).where(User.email == TEST_EMAIL))
    db_session.commit()


@pytest.fixture
def active_user(db_session):
    """
    A user already logged in, with a valid token: ``logout`` is the only
    thing it can do. The user is deleted on teardown.

    :param db_session: The session used to create and delete the user
    :return: The logged in user
    """
    _wipe(db_session)

    user = User(
        email=TEST_EMAIL,
        password=get_password_hash(TEST_PASSWORD),
        is_active=True,
    )
    give_token_to_user(user)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    yield user

    _wipe(db_session)


@pytest.fixture
def auth_headers(active_user):
    return {"Authorization": f"Token {active_user.token}"}
