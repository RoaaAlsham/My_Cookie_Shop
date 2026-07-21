import re

import pytest

from app import create_app
from models import Order, Product, User, db


@pytest.fixture
def app(tmp_path):
    db_path = tmp_path / "test.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret-key-for-pytest",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "WTF_CSRF_ENABLED": True,
            "RATELIMIT_ENABLED": False,
            "SESSION_COOKIE_SECURE": False,
            "SESSION_TYPE": "sqlalchemy",
        }
    )
    with application.app_context():
        db.drop_all()
        db.create_all()
        admin = User(
            username="admin",
            email="admin@example.com",
            role="admin",
            full_name="Admin",
        )
        admin.set_password("adminpass1")
        alice = User(
            username="alice",
            email="alice@example.com",
            role="customer",
            full_name="Alice",
            address="12 Sweet Street",
        )
        alice.set_password("password123")
        bob = User(
            username="bob",
            email="bob@example.com",
            role="customer",
            full_name="Bob",
        )
        bob.set_password("password123")
        product = Product(
            name="Test Cookie",
            description="A tasty test cookie.",
            price=3.50,
            stock=10,
            category="Classics",
            image_url="/static/images/placeholder.svg",
        )
        db.session.add_all([admin, alice, bob, product])
        db.session.commit()
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


def csrf_token(client, path="/login"):
    response = client.get(path)
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True))
    assert match, f"CSRF token not found on {path}"
    return match.group(1)


def login(client, username="alice", password="password123"):
    token = csrf_token(client, "/login")
    return client.post(
        "/login",
        data={"username": username, "password": password, "csrf_token": token},
        follow_redirects=True,
    )


def test_passwords_are_hashed(app):
    with app.app_context():
        alice = User.query.filter_by(username="alice").first()
        assert alice.password_hash != "password123"
        assert alice.check_password("password123")
        assert not alice.check_password("wrong")


def test_login_failure_is_generic(client):
    token = csrf_token(client, "/login")
    response = client.post(
        "/login",
        data={"username": "alice", "password": "nope", "csrf_token": token},
        follow_redirects=True,
    )
    body = response.get_data(as_text=True)
    assert "Invalid username or password." in body
    assert "password_hash" not in body


def test_csrf_rejects_post_without_token(client):
    response = client.post(
        "/login",
        data={"username": "alice", "password": "password123"},
    )
    assert response.status_code == 400


def test_csrf_accepts_valid_token(client):
    response = login(client)
    assert response.status_code == 200
    assert b"Welcome back, alice!" in response.data


def test_session_cookie_is_opaque_and_httponly(client):
    login(client)
    profile = client.get("/profile")
    assert profile.status_code == 200
    assert b"Account details" in profile.data

    cookie = client.get_cookie("mcs_session")
    assert cookie is not None
    assert "user_id" not in (cookie.value or "")
    assert "password" not in (cookie.value or "")
    # Flask sets HttpOnly on the session cookie via SESSION_COOKIE_HTTPONLY
    assert client.application.config["SESSION_COOKIE_HTTPONLY"] is True
    assert client.application.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert client.application.config["SESSION_TYPE"] == "sqlalchemy"


def test_logout_clears_session(client):
    login(client)
    token = csrf_token(client, "/profile")
    response = client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
    assert response.status_code == 200
    profile = client.get("/profile", follow_redirects=True)
    assert b"Please log in" in profile.data or b"Login" in profile.data


def test_logout_get_not_allowed(client):
    login(client)
    response = client.get("/logout")
    assert response.status_code == 405


def test_open_redirect_blocked(client):
    token = csrf_token(client, "/login")
    response = client.post(
        "/login?next=https://evil.example/phish",
        data={"username": "alice", "password": "password123", "csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    assert "evil.example" not in response.headers["Location"]


def test_customer_cannot_access_admin(client):
    login(client, "alice", "password123")
    response = client.get("/admin", follow_redirects=True)
    assert b"Admin access required" in response.data


def test_admin_can_access_admin(client):
    login(client, "admin", "adminpass1")
    response = client.get("/admin")
    assert response.status_code == 200
    assert b"Admin dashboard" in response.data


def test_order_ownership_enforced(app, client):
    with app.app_context():
        alice = User.query.filter_by(username="alice").first()
        bob = User.query.filter_by(username="bob").first()
        product = Product.query.first()
        order = Order(
            user_id=alice.id,
            total=product.price,
            status="completed",
            shipping_name="Alice",
            shipping_address="A",
            shipping_city="C",
            shipping_zip="10001",
            payment_method="mock_card",
        )
        db.session.add(order)
        db.session.commit()
        order_id = order.id

    login(client, "bob", "password123")
    response = client.get(f"/order/{order_id}", follow_redirects=True)
    assert b"You cannot view this order." in response.data


def test_checkout_uses_db_price_and_reduces_stock(app, client):
    login(client, "alice", "password123")
    with app.app_context():
        product = Product.query.first()
        product_id = product.id
        start_stock = product.stock
        expected_price = product.price

    add_token = csrf_token(client, f"/product/{product_id}")
    client.post(
        f"/cart/add/{product_id}",
        data={"quantity": "2", "csrf_token": add_token, "next": "/cart"},
        follow_redirects=True,
    )

    checkout_page = client.get("/checkout")
    token = re.search(
        r'name="csrf_token" value="([^"]+)"',
        checkout_page.get_data(as_text=True),
    ).group(1)
    response = client.post(
        "/checkout",
        data={
            "csrf_token": token,
            "shipping_name": "Alice Baker",
            "shipping_address": "12 Sweet Street",
            "shipping_city": "Cookietown",
            "shipping_zip": "10001",
            "payment_method": "mock_card",
            "card_number": "4111111111111111",
            "card_expiry": "12/30",
            "card_cvc": "123",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"placed successfully" in response.data

    with app.app_context():
        product = db.session.get(Product, product_id)
        assert product.stock == start_stock - 2
        order = Order.query.order_by(Order.id.desc()).first()
        assert order.total == round(expected_price * 2, 2)
        assert "4111111111111111" not in (order.shipping_name + order.shipping_address)
        # Ensure card data was not stored on order fields
        for column in Order.__table__.columns:
            value = getattr(order, column.name)
            if isinstance(value, str):
                assert "4111" not in value
                assert "123" != value or column.name == "shipping_zip"


def test_security_headers_present(client):
    response = client.get("/")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"


def test_invalid_image_url_rejected(client):
    login(client, "admin", "adminpass1")
    token = csrf_token(client, "/admin/products")
    response = client.post(
        "/admin/products",
        data={
            "csrf_token": token,
            "name": "Bad Image Cookie",
            "description": "Should fail",
            "price": "3.00",
            "stock": "5",
            "category": "Classics",
            "image_url": "https://evil.example/x.png",
        },
        follow_redirects=True,
    )
    assert b"Invalid product data" in response.data
    with client.application.app_context():
        assert Product.query.filter_by(name="Bad Image Cookie").first() is None


def test_rate_limit_on_login(tmp_path):
    db_path = tmp_path / "ratelimit.db"
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "rate-limit-secret",
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{db_path}",
            "WTF_CSRF_ENABLED": False,
            "RATELIMIT_ENABLED": True,
            "RATELIMIT_STORAGE_URI": "memory://",
        }
    )
    with application.app_context():
        db.create_all()
        user = User(username="alice", email="a@example.com", role="customer")
        user.set_password("password123")
        db.session.add(user)
        db.session.commit()

    client = application.test_client()
    statuses = []
    for _ in range(12):
        response = client.post(
            "/login",
            data={"username": "alice", "password": "wrong-password"},
        )
        statuses.append(response.status_code)
    assert 429 in statuses
