import pytest
from sqlalchemy import delete

from auth.services import give_token_to_user, get_password_hash
from core.db.database import SessionLocal
from core.db.models import User

__all__ = ["auth_headers", "test_user"]


@pytest.fixture(autouse=True)
def test_user():
    """
    A logged in user with a valid token, deleted on teardown.

    :return: The logged in user
    """
    db = SessionLocal()
    test_email = "scanner-tests@example.com"

    user = User(
        email=test_email,
        password=get_password_hash("testpassword123"),
        is_active=True,
    )
    give_token_to_user(user)
    try:
        db.add(user)
        db.commit()
        db.refresh(user)

        yield user

        db.execute(delete(User).where(User.email == test_email))
        db.commit()
    finally:
        db.close()


@pytest.fixture
def auth_headers(test_user):
    return {"Authorization": f"Token {test_user.token}"}
