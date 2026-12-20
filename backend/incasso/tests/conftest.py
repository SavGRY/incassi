import pytest
from sqlalchemy import delete, select

from auth.services import give_token_to_user, get_password_hash
from core.db.database import SessionLocal
from core.db.models import Client, Incasso, Payment, User

__all__ = ["auth_headers", "db_session", "test_client", "test_user"]

TEST_CLIENT_CODE = 991_001
TEST_EMAIL = "incasso-tests@example.com"


@pytest.fixture
def db_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def generated_dir(tmp_path, monkeypatch):
    """The PDFs of the tests go to a temporary folder, never to `generated`"""
    monkeypatch.setattr("incasso.services.PDF_BASE_PATH", str(tmp_path))
    return tmp_path


def _wipe(db_session) -> None:
    """Remove what a test may leave behind, even one that crashed midway"""
    user = db_session.scalar(select(User).where(User.email == TEST_EMAIL))
    if user:
        # The ORM cascade removes the payments and the media of each incasso.
        for incasso in db_session.scalars(
            select(Incasso).where(Incasso.user_id == user.id)
        ):
            db_session.delete(incasso)
        db_session.delete(user)
    db_session.execute(delete(Payment).where(Payment.client_code == TEST_CLIENT_CODE))
    db_session.execute(delete(Client).where(Client.code == TEST_CLIENT_CODE))
    db_session.commit()


@pytest.fixture(autouse=True)
def test_user(db_session):
    """
    A logged in user with a valid token, deleted on teardown.

    :param db_session: The session used to create and delete the user
    :return: The logged in user
    """
    _wipe(db_session)

    user = User(
        email=TEST_EMAIL,
        password=get_password_hash("testpassword123"),
        is_active=True,
    )
    give_token_to_user(user)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    yield user

    db_session.rollback()
    _wipe(db_session)


@pytest.fixture(autouse=True)
def test_client(db_session, test_user):
    client = Client(
        code=TEST_CLIENT_CODE, name="Rossi S.r.l.", city="Milano", province="MI"
    )
    db_session.add(client)
    db_session.commit()
    return client


@pytest.fixture
def auth_headers(test_user):
    return {"Authorization": f"Token {test_user.token}"}
