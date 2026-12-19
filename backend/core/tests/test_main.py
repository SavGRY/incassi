from core.domain import API_PREFIX
from core.main import app
from fastapi.testclient import TestClient

client = TestClient(app)

PROTECTED_URL = f"{API_PREFIX}/client/list"


def test_missing_token_is_rejected():
    response = client.get(PROTECTED_URL)
    assert response.status_code == 401
    assert response.json()["detail"] == "Missing token"


def test_wrong_token_format_is_rejected():
    response = client.get(PROTECTED_URL, headers={"Authorization": "wrong!"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token format"


def test_unknown_token_is_rejected():
    response = client.get(PROTECTED_URL, headers={"Authorization": "Token nope"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid token"


def test_known_token_is_accepted(test_user):
    response = client.get(
        PROTECTED_URL, headers={"Authorization": f"Token {test_user.token}"}
    )
    assert response.status_code == 200


def test_every_router_but_auth_requires_a_token():
    """A route added without the dependency would silently be public."""
    public = {f"{API_PREFIX}/auth/login", f"{API_PREFIX}/auth/register"}
    for route in app.routes:
        if not route.path.startswith(API_PREFIX) or route.path in public:
            continue
        for method in route.methods - {"HEAD"}:
            response = client.request(method, route.path)
            assert response.status_code == 401, (method, route.path)
