import pytest
from sqlalchemy import delete

from auth.create_superuser import create_superuser
from auth.services import verify_password
from auth.tests.conftest import TEST_EMAIL, TEST_PASSWORD
from core.db.models import User

NEW_ADMIN_EMAIL = "auth-superuser-tests@example.com"


@pytest.fixture
def new_admin_email(db_session):
    """The email of an administrator created by the test, deleted on teardown"""
    yield NEW_ADMIN_EMAIL
    db_session.rollback()
    db_session.execute(delete(User).where(User.email == NEW_ADMIN_EMAIL))
    db_session.commit()


def test_create_superuser_creates_an_administrator(db_session, new_admin_email):
    user = create_superuser(db_session, new_admin_email, "secret123")

    assert user.is_superuser
    assert verify_password("secret123", user.password)


def test_create_superuser_promotes_an_existing_user(db_session, active_user):
    user = create_superuser(db_session, TEST_EMAIL, None)

    assert user.id == active_user.id
    assert user.is_superuser
    assert verify_password(TEST_PASSWORD, user.password)


def test_create_superuser_needs_a_password_for_a_new_user(db_session, new_admin_email):
    with pytest.raises(ValueError):
        create_superuser(db_session, new_admin_email, None)
