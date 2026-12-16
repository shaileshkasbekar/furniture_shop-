from app.models import User
from app.utils.tokens import generate_reset_token
from tests.conftest import login


def test_register_creates_hashed_user_and_logs_in(client, db):
    resp = client.post("/auth/register", data={
        "first_name": "Bob", "last_name": "B", "email": "Bob@Example.com",
        "password": "Secret123", "confirm": "Secret123"})
    assert resp.status_code == 302
    user = db.session.execute(db.select(User).where(User.email == "bob@example.com")).scalar_one()
    assert user.password_hash != "Secret123"
    assert user.check_password("Secret123")
    assert client.get("/account/").status_code == 200


def test_register_rejects_weak_password_and_duplicates(client, customer):
    resp = client.post("/auth/register", data={"first_name": "X", "email": "x@example.com",
                                               "password": "short", "confirm": "short"})
    assert resp.status_code == 200 and b"at least 8 characters" in resp.data
    resp = client.post("/auth/register", data={"first_name": "X", "email": "alice@example.com",
                                               "password": "Password123", "confirm": "Password123"})
    assert b"already exists" in resp.data


def test_login_logout(client, customer):
    resp = login(client, password="wrong-password1")
    assert resp.status_code == 200 and b"Incorrect email or password" in resp.data
    assert login(client).status_code == 302
    assert client.get("/account/").status_code == 200
    client.post("/auth/logout")
    assert client.get("/account/").status_code == 302


def test_disabled_account_cannot_login(client, customer, db):
    customer.is_active_account = False
    db.session.commit()
    resp = login(client)
    assert b"disabled" in resp.data


def test_open_redirect_is_blocked(client, customer):
    resp = client.post("/auth/login?next=https://evil.example/x",
                       data={"email": "alice@example.com", "password": "Password123"})
    assert resp.status_code == 302
    assert "evil.example" not in resp.headers["Location"]


def test_password_reset_flow_is_single_use(client, customer, app):
    token = generate_reset_token(customer)
    resp = client.post(f"/auth/reset-password/{token}", data={"password": "NewPass456", "confirm": "NewPass456"})
    assert resp.status_code == 302
    assert login(client, password="NewPass456").status_code == 302
    client.post("/auth/logout")
    # Same token cannot be used again (password hash changed)
    resp = client.get(f"/auth/reset-password/{token}")
    assert resp.status_code == 302 and "forgot-password" in resp.headers["Location"]


def test_forgot_password_does_not_reveal_accounts(client, customer):
    a = client.post("/auth/forgot-password", data={"email": "alice@example.com"}, follow_redirects=True)
    b = client.post("/auth/forgot-password", data={"email": "nobody@example.com"}, follow_redirects=True)
    assert b"If an account exists" in a.data and b"If an account exists" in b.data


def test_change_password(logged_in):
    resp = logged_in.post("/account/password", data={
        "pw-current_password": "Password123", "pw-password": "Changed789", "pw-confirm": "Changed789"})
    assert resp.status_code == 302
