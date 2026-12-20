import pytest
from sqlalchemy import delete

from auth.services import get_password_hash, give_token_to_user
from core.db.database import SessionLocal
from core.db.models import User

__all__ = ["test_user"]


@pytest.fixture(autouse=True)
def test_user():
    """
    A logged in user with a valid token, deleted on teardown.

    :return: The logged in user
    """
    # Create a database session
    db = SessionLocal()

    try:
        test_email = "test@example.com"
        test_password = "testpassword123"
        hashed_password = get_password_hash(test_password)

        test_user = User(
            email=test_email,
            password=hashed_password,
            is_active=True,
        )
        give_token_to_user(test_user)

        db.add(test_user)
        db.commit()
        db.refresh(test_user)

        yield test_user

        # Cleanup: delete test user
        db.execute(delete(User).where(User.email == test_email))
        db.commit()

    finally:
        db.close()
