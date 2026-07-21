import os
import re
from functools import wraps
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_session import Session
from flask_wtf.csrf import CSRFProtect

from models import Order, OrderItem, Product, User, db

load_dotenv()

csrf = CSRFProtect()
limiter = Limiter(key_func=get_remote_address, default_limits=[])
server_session = Session()

ALLOWED_PAYMENT_METHODS = frozenset({"mock_card", "mock_paypal"})
ALLOWED_ORDER_STATUSES = frozenset({"pending", "completed", "shipped", "cancelled"})
USERNAME_RE = re.compile(r"^[a-zA-Z0-9_]{3,80}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
ZIP_RE = re.compile(r"^[A-Za-z0-9\-\s]{3,20}$")


def create_app(test_config=None):
    app = Flask(__name__)

    secret_key = os.environ.get("SECRET_KEY")
    if test_config and test_config.get("SECRET_KEY"):
        secret_key = test_config["SECRET_KEY"]
    if not secret_key and not test_config:
        raise RuntimeError(
            "SECRET_KEY is required. Copy .env.example to .env and set a strong secret."
        )
    if not secret_key:
        secret_key = "test-only-secret-key"

    secure_cookies = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    database_url = os.environ.get("DATABASE_URL", "sqlite:///cookie_shop.db")
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"

    app.config.update(
        SECRET_KEY=secret_key,
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_TYPE="sqlalchemy",
        SESSION_PERMANENT=True,
        PERMANENT_SESSION_LIFETIME=int(os.environ.get("SESSION_LIFETIME_SECONDS", 3600)),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=secure_cookies,
        SESSION_COOKIE_NAME="mcs_session",
        WTF_CSRF_TIME_LIMIT=None,
        WTF_CSRF_SSL_STRICT=secure_cookies,
        RATELIMIT_ENABLED=os.environ.get("RATELIMIT_ENABLED", "1") != "0",
        RATELIMIT_STORAGE_URI="memory://",
        DEBUG=debug,
    )

    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    app.config["SESSION_SQLALCHEMY"] = db

    # Flask-Session registers a sessions table on shared MetaData; allow re-init in tests.
    if "sessions" in db.Model.metadata.tables:
        db.Model.metadata.remove(db.Model.metadata.tables["sessions"])

    csrf.init_app(app)
    limiter.init_app(app)
    server_session.init_app(app)

    with app.app_context():
        db.create_all()

    register_helpers(app)
    register_routes(app)
    register_security_headers(app)

    return app


def register_helpers(app):
    @app.context_processor
    def inject_globals():
        return {
            "current_user": get_current_user(),
            "cart_count": cart_count(),
        }


def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return db.session.get(User, user_id)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = get_current_user()
        if not user:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        if not user.is_admin():
            flash("Admin access required.", "danger")
            return redirect(url_for("home"))
        return view(*args, **kwargs)

    return wrapped


def get_cart():
    cart = session.get("cart")
    if not isinstance(cart, dict):
        cart = {}
        session["cart"] = cart
    return cart


def cart_items():
    cart = get_cart()
    items = []
    total = 0.0
    for product_id, quantity in cart.items():
        try:
            pid = int(product_id)
            qty = int(quantity)
        except (TypeError, ValueError):
            continue
        if qty <= 0:
            continue
        product = db.session.get(Product, pid)
        if product:
            items.append((product, qty))
            total += product.price * qty
    return items, round(total, 2)


def cart_count():
    total = 0
    for quantity in get_cart().values():
        try:
            total += max(0, int(quantity))
        except (TypeError, ValueError):
            continue
    return total


def is_safe_redirect(target: str) -> bool:
    if not target:
        return False
    if not target.startswith("/") or target.startswith("//"):
        return False
    parsed = urlparse(target)
    return parsed.scheme == "" and parsed.netloc == ""


def parse_positive_int(value, default=1, minimum=1, maximum=99):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def parse_non_negative_int(value, default=0, maximum=100000):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(maximum, number))


def parse_price(value):
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price <= 0 or price > 10000:
        return None
    return round(price, 2)


def validate_image_url(url: str) -> str | None:
    url = (url or "").strip()
    if not url:
        return "/static/images/placeholder.svg"
    if url.startswith("/static/") and len(url) <= 255 and ".." not in url:
        return url
    return None


def truncate(text: str, limit: int) -> str:
    return (text or "").strip()[:limit]


def regenerate_session(preserve_cart=True):
    cart = dict(get_cart()) if preserve_cart else {}
    session.clear()
    session["cart"] = cart


def register_security_headers(app):
    @app.after_request
    def set_security_headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "script-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if session.get("user_id"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response.headers["Pragma"] = "no-cache"
        return response


def register_routes(app):
    @app.route("/")
    def home():
        category = request.args.get("category")
        query = Product.query
        if category:
            category = truncate(category, 80)
            query = query.filter_by(category=category)
        products = query.order_by(Product.name).all()
        categories = [
            row[0]
            for row in db.session.query(Product.category).distinct().order_by(Product.category)
        ]
        return render_template(
            "home.html",
            products=products,
            categories=categories,
            selected_category=category,
        )

    @app.route("/product/<int:product_id>")
    def product_detail(product_id):
        product = db.get_or_404(Product, product_id)
        return render_template("product.html", product=product)

    @app.route("/cart")
    def cart():
        items, total = cart_items()
        return render_template("cart.html", items=items, total=total)

    @app.route("/cart/add/<int:product_id>", methods=["POST"])
    def cart_add(product_id):
        product = db.get_or_404(Product, product_id)
        quantity = parse_positive_int(request.form.get("quantity", 1), default=1, maximum=99)
        if product.stock < 1:
            flash("That product is out of stock.", "danger")
            return redirect(url_for("product_detail", product_id=product.id))

        quantity = min(quantity, product.stock)
        cart = get_cart()
        key = str(product.id)
        cart[key] = min(cart.get(key, 0) + quantity, product.stock)
        session["cart"] = cart
        session.modified = True

        flash(f"Added {product.name} to cart.", "success")
        next_url = request.form.get("next") or url_for("cart")
        if not is_safe_redirect(next_url):
            next_url = url_for("cart")
        return redirect(next_url)

    @app.route("/cart/update", methods=["POST"])
    def cart_update():
        cart = get_cart()
        for key, value in request.form.items():
            if not key.startswith("qty_"):
                continue
            product_id = key.replace("qty_", "", 1)
            if not product_id.isdigit():
                continue
            product = db.session.get(Product, int(product_id))
            qty = parse_non_negative_int(value, default=0, maximum=99)
            if qty <= 0 or not product:
                cart.pop(product_id, None)
            else:
                cart[product_id] = min(qty, product.stock)
        session["cart"] = cart
        session.modified = True
        flash("Cart updated.", "success")
        return redirect(url_for("cart"))

    @app.route("/cart/remove/<int:product_id>", methods=["POST"])
    def cart_remove(product_id):
        cart = get_cart()
        cart.pop(str(product_id), None)
        session["cart"] = cart
        session.modified = True
        flash("Item removed from cart.", "success")
        return redirect(url_for("cart"))

    @app.route("/checkout", methods=["GET", "POST"])
    @login_required
    def checkout():
        items, total = cart_items()
        if not items:
            flash("Your cart is empty.", "warning")
            return redirect(url_for("cart"))

        user = get_current_user()

        if request.method == "POST":
            # Mock card fields are intentionally ignored and never stored.
            shipping_name = truncate(request.form.get("shipping_name", ""), 120)
            shipping_address = truncate(request.form.get("shipping_address", ""), 255)
            shipping_city = truncate(request.form.get("shipping_city", ""), 80)
            shipping_zip = truncate(request.form.get("shipping_zip", ""), 20)
            payment_method = request.form.get("payment_method", "mock_card")

            if payment_method not in ALLOWED_PAYMENT_METHODS:
                payment_method = "mock_card"

            if not all([shipping_name, shipping_address, shipping_city, shipping_zip]):
                flash("Please fill in all shipping fields.", "danger")
                return render_template("checkout.html", items=items, total=total, user=user)

            if not ZIP_RE.match(shipping_zip):
                flash("Please enter a valid ZIP / postal code.", "danger")
                return render_template("checkout.html", items=items, total=total, user=user)

            try:
                order_total = 0.0
                order_lines = []
                for product, quantity in items:
                    locked = db.session.get(Product, product.id)
                    if not locked or locked.stock < quantity:
                        raise ValueError(f"Insufficient stock for {product.name}.")
                    order_lines.append((locked, quantity, locked.price))
                    order_total += locked.price * quantity
                    locked.stock -= quantity

                order = Order(
                    user_id=user.id,
                    total=round(order_total, 2),
                    status="completed",
                    shipping_name=shipping_name,
                    shipping_address=shipping_address,
                    shipping_city=shipping_city,
                    shipping_zip=shipping_zip,
                    payment_method=payment_method,
                )
                db.session.add(order)
                db.session.flush()

                for product, quantity, price in order_lines:
                    db.session.add(
                        OrderItem(
                            order_id=order.id,
                            product_id=product.id,
                            quantity=quantity,
                            price=price,
                        )
                    )

                db.session.commit()
            except ValueError as exc:
                db.session.rollback()
                flash(str(exc), "danger")
                return redirect(url_for("cart"))
            except Exception:
                db.session.rollback()
                flash("Could not place the order. Please try again.", "danger")
                return redirect(url_for("cart"))

            session["cart"] = {}
            session.modified = True
            flash(f"Order #{order.id} placed successfully! (mock payment accepted)", "success")
            return redirect(url_for("profile"))

        return render_template("checkout.html", items=items, total=total, user=user)

    @app.route("/register", methods=["GET", "POST"])
    @limiter.limit("10 per minute")
    def register():
        if session.get("user_id"):
            return redirect(url_for("home"))

        if request.method == "POST":
            username = truncate(request.form.get("username", ""), 80)
            email = truncate(request.form.get("email", ""), 120).lower()
            password = request.form.get("password", "")
            full_name = truncate(request.form.get("full_name", ""), 120)

            if not username or not email or not password:
                flash("Username, email, and password are required.", "danger")
                return render_template("register.html")

            if not USERNAME_RE.match(username):
                flash("Username must be 3-80 characters: letters, numbers, underscore.", "danger")
                return render_template("register.html")

            if not EMAIL_RE.match(email) or len(email) > 120:
                flash("Please enter a valid email address.", "danger")
                return render_template("register.html")

            if len(password) < 8 or len(password) > 128:
                flash("Password must be between 8 and 128 characters.", "danger")
                return render_template("register.html")

            if User.query.filter_by(username=username).first():
                flash("Username already taken.", "danger")
                return render_template("register.html")

            if User.query.filter_by(email=email).first():
                flash("Email already registered.", "danger")
                return render_template("register.html")

            user = User(
                username=username,
                email=email,
                role="customer",
                full_name=full_name or username,
            )
            user.set_password(password)
            db.session.add(user)
            db.session.commit()

            regenerate_session(preserve_cart=True)
            session["user_id"] = user.id
            flash("Account created. Welcome!", "success")
            return redirect(url_for("home"))

        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    @limiter.limit("10 per minute")
    def login():
        if session.get("user_id"):
            return redirect(url_for("home"))

        if request.method == "POST":
            username = truncate(request.form.get("username", ""), 80)
            password = request.form.get("password", "")

            user = User.query.filter_by(username=username).first()
            if user and user.check_password(password):
                regenerate_session(preserve_cart=True)
                session["user_id"] = user.id
                flash(f"Welcome back, {user.username}!", "success")
                next_url = request.args.get("next") or url_for("home")
                if not is_safe_redirect(next_url):
                    next_url = url_for("home")
                return redirect(next_url)

            flash("Invalid username or password.", "danger")

        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("You have been logged out.", "success")
        return redirect(url_for("home"))

    @app.route("/profile", methods=["GET", "POST"])
    @login_required
    def profile():
        user = get_current_user()

        if request.method == "POST":
            full_name = truncate(request.form.get("full_name", ""), 120)
            email = truncate(request.form.get("email", ""), 120).lower()
            address = truncate(request.form.get("address", ""), 255)
            new_password = request.form.get("password", "")

            if not EMAIL_RE.match(email):
                flash("Please enter a valid email address.", "danger")
                return redirect(url_for("profile"))

            existing = User.query.filter(User.email == email, User.id != user.id).first()
            if existing:
                flash("Email already registered.", "danger")
                return redirect(url_for("profile"))

            if new_password:
                if len(new_password) < 8 or len(new_password) > 128:
                    flash("Password must be between 8 and 128 characters.", "danger")
                    return redirect(url_for("profile"))
                user.set_password(new_password)

            user.full_name = full_name
            user.email = email
            user.address = address
            db.session.commit()
            flash("Profile updated.", "success")
            return redirect(url_for("profile"))

        orders = (
            Order.query.filter_by(user_id=user.id)
            .order_by(Order.created_at.desc())
            .all()
        )
        return render_template("profile.html", user=user, orders=orders)

    @app.route("/order/<int:order_id>")
    @login_required
    def order_detail(order_id):
        user = get_current_user()
        order = db.get_or_404(Order, order_id)
        if order.user_id != user.id and not user.is_admin():
            flash("You cannot view this order.", "danger")
            return redirect(url_for("profile"))
        return render_template("order_detail.html", order=order)

    @app.route("/admin")
    @admin_required
    def admin_index():
        stats = {
            "users": User.query.count(),
            "products": Product.query.count(),
            "orders": Order.query.count(),
            "revenue": db.session.query(db.func.coalesce(db.func.sum(Order.total), 0)).scalar(),
        }
        recent_orders = Order.query.order_by(Order.created_at.desc()).limit(5).all()
        return render_template("admin/index.html", stats=stats, recent_orders=recent_orders)

    @app.route("/admin/products", methods=["GET", "POST"])
    @admin_required
    def admin_products():
        if request.method == "POST":
            name = truncate(request.form.get("name", ""), 120)
            description = truncate(request.form.get("description", ""), 2000)
            price = parse_price(request.form.get("price"))
            stock = parse_non_negative_int(request.form.get("stock", 0), default=0, maximum=100000)
            category = truncate(request.form.get("category", "Cookies"), 80) or "Cookies"
            image_url = validate_image_url(request.form.get("image_url", ""))

            if name and description and price is not None and image_url is not None:
                db.session.add(
                    Product(
                        name=name,
                        description=description,
                        price=price,
                        stock=stock,
                        category=category,
                        image_url=image_url,
                    )
                )
                db.session.commit()
                flash(f"Product '{name}' added.", "success")
            else:
                flash("Invalid product data. Check name, description, price, and image URL.", "danger")
            return redirect(url_for("admin_products"))

        products = Product.query.order_by(Product.id).all()
        return render_template("admin/products.html", products=products)

    @app.route("/admin/products/<int:product_id>/edit", methods=["POST"])
    @admin_required
    def admin_product_edit(product_id):
        product = db.get_or_404(Product, product_id)
        name = truncate(request.form.get("name", product.name), 120)
        description = truncate(request.form.get("description", product.description), 2000)
        price = parse_price(request.form.get("price", product.price))
        stock = parse_non_negative_int(
            request.form.get("stock", product.stock),
            default=product.stock,
            maximum=100000,
        )
        category = truncate(request.form.get("category", product.category), 80) or product.category
        image_url = validate_image_url(request.form.get("image_url", product.image_url))

        if not name or not description or price is None or image_url is None:
            flash("Invalid product update.", "danger")
            return redirect(url_for("admin_products"))

        product.name = name
        product.description = description
        product.price = price
        product.stock = stock
        product.category = category
        product.image_url = image_url
        db.session.commit()
        flash(f"Product '{product.name}' updated.", "success")
        return redirect(url_for("admin_products"))

    @app.route("/admin/products/<int:product_id>/delete", methods=["POST"])
    @admin_required
    def admin_product_delete(product_id):
        product = db.get_or_404(Product, product_id)
        name = product.name
        db.session.delete(product)
        db.session.commit()
        flash(f"Product '{name}' deleted.", "success")
        return redirect(url_for("admin_products"))

    @app.route("/admin/orders")
    @admin_required
    def admin_orders():
        orders = Order.query.order_by(Order.created_at.desc()).all()
        return render_template("admin/orders.html", orders=orders)

    @app.route("/admin/orders/<int:order_id>/status", methods=["POST"])
    @admin_required
    def admin_order_status(order_id):
        order = db.get_or_404(Order, order_id)
        status = request.form.get("status", order.status)
        if status not in ALLOWED_ORDER_STATUSES:
            flash("Invalid order status.", "danger")
            return redirect(url_for("admin_orders"))
        order.status = status
        db.session.commit()
        flash(f"Order #{order.id} status set to {status}.", "success")
        return redirect(url_for("admin_orders"))

    @app.route("/admin/users")
    @admin_required
    def admin_users():
        users = User.query.order_by(User.id).all()
        return render_template("admin/users.html", users=users)


# Construct the default app only when SECRET_KEY is available (seed / run).
# Tests should call create_app(test_config=...).
app = create_app() if os.environ.get("SECRET_KEY") else None


if __name__ == "__main__":
    application = app or create_app()
    application.run(debug=application.config.get("DEBUG", False), port=5000)
