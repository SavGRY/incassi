from datetime import UTC, datetime, timedelta

from auth.tests.conftest import TEST_EMAIL, TEST_PASSWORD
from core.db.database import SessionLocal, get_db
from core.db.models import User
from core.domain import API_PREFIX
from core.main import app
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

client = TestClient(app)

LOGOUT_URL = f"{API_PREFIX}/auth/logout"
LOGIN_URL = f"{API_PREFIX}/auth/login"
REGISTER_URL = f"{API_PREFIX}/auth/register"
REGISTER_EMAIL = "auth-register-tests@example.com"
PROTECTED_URL = f"{API_PREFIX}/client/list"
CREDENTIALS = {"email": TEST_EMAIL, "password": TEST_PASSWORD}


def test_logout_requires_authentication():
    response = client.post(LOGOUT_URL)

    assert response.status_code == 401


def test_logout_rejects_a_malformed_authorization_header():
    response = client.post(LOGOUT_URL, headers={"Authorization": "Bearer whatever"})

    assert response.status_code == 401


def test_logout_rejects_an_unknown_token():
    response = client.post(LOGOUT_URL, headers={"Authorization": "Token not-a-token"})

    assert response.status_code == 401


def test_logout_deactivates_the_user(auth_headers, active_user, db_session):
    """
    Logout deactivates the user and clears the token, which stops working.

    :param auth_headers: The headers carrying the user's token
    :param active_user: The logged in user
    :param db_session: The session used to read the user again
    """
    response = client.post(LOGOUT_URL, headers=auth_headers)

    assert response.status_code == 204
    assert response.content == b""

    db_session.refresh(active_user)
    assert active_user.is_active is False
    assert active_user.token is None
    assert client.post(LOGOUT_URL, headers=auth_headers).status_code == 401


def test_an_expired_token_is_rejected(auth_headers, active_user, db_session):
    """
    A token past its expiry is answered with 401, like an unknown one.

    :param auth_headers: The headers carrying the user's token
    :param active_user: The logged in user
    :param db_session: The session used to expire the token
    """
    active_user.token_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db_session.commit()

    response = client.get(PROTECTED_URL, headers=auth_headers)

    assert response.status_code == 401


def test_login_opens_the_session_of_a_logged_out_user(active_user, db_session):
    active_user.is_active = False
    db_session.commit()

    response = client.post(LOGIN_URL, data=CREDENTIALS)

    assert response.status_code == 200
    db_session.refresh(active_user)
    assert active_user.is_active is True
    assert response.json()["token"] == active_user.token


def test_login_works_when_the_session_was_lost_on_the_client(active_user):
    """The db still says "active", but the client no longer has the token:
    refusing the login would lock the user out until someone fixes the db."""
    response = client.post(LOGIN_URL, data=CREDENTIALS)

    assert response.status_code == 200


def test_login_works_with_a_stale_authorization_header(active_user, auth_headers):
    response = client.post(LOGIN_URL, data=CREDENTIALS, headers=auth_headers)

    assert response.status_code == 200


def test_login_issues_a_fresh_token_and_revokes_the_old_one(active_user, db_session):
    old_token = active_user.token

    response = client.post(LOGIN_URL, data=CREDENTIALS)

    new_token = response.json()["token"]
    assert new_token != old_token
    db_session.refresh(active_user)
    assert active_user.token == new_token
    assert (
        client.get(
            PROTECTED_URL, headers={"Authorization": f"Token {old_token}"}
        ).status_code
        == 401
    )
    assert (
        client.get(
            PROTECTED_URL, headers={"Authorization": f"Token {new_token}"}
        ).status_code
        == 200
    )


def test_login_with_an_unknown_email_is_rejected_like_a_wrong_password(active_user):
    """
    An unknown email and a wrong password get the same 401, so the API never
    reveals which emails are registered.

    :param active_user: The registered user
    """
    unknown = client.post(
        LOGIN_URL, data={"email": "nobody@example.com", "password": TEST_PASSWORD}
    )
    wrong = client.post(LOGIN_URL, data={"email": TEST_EMAIL, "password": "wrong"})

    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json() == {"detail": "Invalid credentials"}


def test_register_gives_no_token(db_session):
    """
    A user who has only registered gets no token: only login opens a session.

    :param db_session: The session used to read and delete the new user
    """
    try:
        response = client.post(
            REGISTER_URL, json={"email": REGISTER_EMAIL, "password": TEST_PASSWORD}
        )

        assert response.status_code == 201
        assert "token_info" not in response.json()
        user = db_session.scalar(select(User).where(User.email == REGISTER_EMAIL))
        assert user.token is None
    finally:
        db_session.execute(delete(User).where(User.email == REGISTER_EMAIL))
        db_session.commit()


def test_register_hides_internal_errors():
    """
    A failure while saving the user answers 500 with a short message, never the
    exception text.
    """

    def broken_commit():
        raise RuntimeError("secret internals")

    def broken_db():
        db = SessionLocal()
        db.commit = broken_commit
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = broken_db
    try:
        response = client.post(
            REGISTER_URL, json={"email": REGISTER_EMAIL, "password": TEST_PASSWORD}
        )
    finally:
        app.dependency_overrides.pop(get_db)

    assert response.status_code == 500
    assert "secret internals" not in response.text
