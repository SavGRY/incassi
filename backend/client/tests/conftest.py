import pytest

from auth.services import give_token_to_user, get_password_hash
from core.db.database import SessionLocal
from core.db.models import Client, User

__all__ = ["auth_headers", "db_session", "test_user"]

# Codes reserved for the tests: every client in this range is wiped after each
# test, so a leftover row can never make the next run fail.
TEST_CODE_RANGE = range(990_000, 991_000)


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def clean_test_clients(db_session):
    def wipe():
        db_session.query(Client).filter(
            Client.code >= TEST_CODE_RANGE.start,
            Client.code < TEST_CODE_RANGE.stop,
        ).delete()
        db_session.commit()

    wipe()
    yield
    wipe()


@pytest.fixture(autouse=True)
def test_user(db_session):
    """
    A logged in user with a valid token, deleted on teardown.

    :param db_session: The session used to create and delete the user
    :return: The logged in user
    """
    test_email = "client-tests@example.com"

    user = User(
        email=test_email,
        password=get_password_hash("testpassword123"),
        is_active=True,
    )
    give_token_to_user(user)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    yield user

    db_session.query(User).filter(User.email == test_email).delete()
    db_session.commit()


@pytest.fixture
def auth_headers(test_user):
    return {"Authorization": f"Token {test_user.token}"}
