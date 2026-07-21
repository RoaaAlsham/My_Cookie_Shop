from functools import wraps

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from models import Order, OrderItem, Product, User, db

app = Flask(__name__)
app.config["SECRET_KEY"] = "dev-secret-key-change-me"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///cookie_shop.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return User.query.get(user_id)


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
    return session.setdefault("cart", {})


def cart_items():
    """Return list of (product, quantity) and cart total."""
    cart = get_cart()
    items = []
    total = 0.0
    for product_id, quantity in cart.items():
        product = Product.query.get(int(product_id))
        if product and quantity > 0:
            items.append((product, quantity))
            total += product.price * quantity
    return items, total


def cart_count():
    return sum(get_cart().values())


@app.context_processor
def inject_globals():
    return {
        "current_user": get_current_user(),
        "cart_count": cart_count(),
    }


# ---------------------------------------------------------------------------
# Shop pages
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    category = request.args.get("category")
    query = Product.query
    if category:
        query = query.filter_by(category=category)
    products = query.order_by(Product.name).all()
    categories = [
        row[0] for row in db.session.query(Product.category).distinct().order_by(Product.category)
    ]
    return render_template(
        "home.html",
        products=products,
        categories=categories,
        selected_category=category,
    )


@app.route("/product/<int:product_id>")
def product_detail(product_id):
    product = Product.query.get_or_404(product_id)
    return render_template("product.html", product=product)


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------

@app.route("/cart")
def cart():
    items, total = cart_items()
    return render_template("cart.html", items=items, total=total)


@app.route("/cart/add/<int:product_id>", methods=["POST"])
def cart_add(product_id):
    product = Product.query.get_or_404(product_id)
    quantity = int(request.form.get("quantity", 1))
    if quantity < 1:
        quantity = 1

    cart = get_cart()
    key = str(product.id)
    cart[key] = cart.get(key, 0) + quantity
    session["cart"] = cart
    session.modified = True

    flash(f"Added {product.name} to cart.", "success")
    next_url = request.form.get("next") or url_for("cart")
    return redirect(next_url)


@app.route("/cart/update", methods=["POST"])
def cart_update():
    cart = get_cart()
    for key, value in request.form.items():
        if key.startswith("qty_"):
            product_id = key.replace("qty_", "")
            try:
                qty = int(value)
            except ValueError:
                continue
            if qty <= 0:
                cart.pop(product_id, None)
            else:
                cart[product_id] = qty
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


# ---------------------------------------------------------------------------
# Checkout (mock payment)
# ---------------------------------------------------------------------------

@app.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    items, total = cart_items()
    if not items:
        flash("Your cart is empty.", "warning")
        return redirect(url_for("cart"))

    user = get_current_user()

    if request.method == "POST":
        shipping_name = request.form.get("shipping_name", "").strip()
        shipping_address = request.form.get("shipping_address", "").strip()
        shipping_city = request.form.get("shipping_city", "").strip()
        shipping_zip = request.form.get("shipping_zip", "").strip()
        payment_method = request.form.get("payment_method", "mock_card")

        if not all([shipping_name, shipping_address, shipping_city, shipping_zip]):
            flash("Please fill in all shipping fields.", "danger")
            return render_template(
                "checkout.html",
                items=items,
                total=total,
                user=user,
            )

        order = Order(
            user_id=user.id,
            total=total,
            status="completed",
            shipping_name=shipping_name,
            shipping_address=shipping_address,
            shipping_city=shipping_city,
            shipping_zip=shipping_zip,
            payment_method=payment_method,
        )
        db.session.add(order)
        db.session.flush()

        for product, quantity in items:
            db.session.add(
                OrderItem(
                    order_id=order.id,
                    product_id=product.id,
                    quantity=quantity,
                    price=product.price,
                )
            )
            product.stock = max(0, product.stock - quantity)

        db.session.commit()
        session["cart"] = {}
        session.modified = True

        flash(f"Order #{order.id} placed successfully! (mock payment accepted)", "success")
        return redirect(url_for("profile"))

    return render_template("checkout.html", items=items, total=total, user=user)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("home"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        full_name = request.form.get("full_name", "").strip()

        if not username or not email or not password:
            flash("Username, email, and password are required.", "danger")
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
            password=password,
            role="customer",
            full_name=full_name or username,
        )
        db.session.add(user)
        db.session.commit()

        session["user_id"] = user.id
        flash("Account created. Welcome!", "success")
        return redirect(url_for("home"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("home"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()
        if user and user.password == password:
            session["user_id"] = user.id
            flash(f"Welcome back, {user.username}!", "success")
            next_url = request.args.get("next") or url_for("home")
            return redirect(next_url)

        flash("Invalid username or password.", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


# ---------------------------------------------------------------------------
# Profile / order history
# ---------------------------------------------------------------------------

@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = get_current_user()

    if request.method == "POST":
        user.full_name = request.form.get("full_name", "").strip()
        user.email = request.form.get("email", "").strip()
        user.address = request.form.get("address", "").strip()
        new_password = request.form.get("password", "")
        if new_password:
            user.password = new_password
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
    order = Order.query.get_or_404(order_id)
    if order.user_id != user.id and not user.is_admin():
        flash("You cannot view this order.", "danger")
        return redirect(url_for("profile"))
    return render_template("order_detail.html", order=order)


# ---------------------------------------------------------------------------
# Admin panel
# ---------------------------------------------------------------------------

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
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price = float(request.form.get("price", 0) or 0)
        stock = int(request.form.get("stock", 0) or 0)
        category = request.form.get("category", "Cookies").strip() or "Cookies"
        image_url = request.form.get("image_url", "/static/images/placeholder.svg").strip()

        if name and description and price > 0:
            db.session.add(
                Product(
                    name=name,
                    description=description,
                    price=price,
                    stock=stock,
                    category=category,
                    image_url=image_url or "/static/images/placeholder.svg",
                )
            )
            db.session.commit()
            flash(f"Product '{name}' added.", "success")
        else:
            flash("Name, description, and a positive price are required.", "danger")
        return redirect(url_for("admin_products"))

    products = Product.query.order_by(Product.id).all()
    return render_template("admin/products.html", products=products)


@app.route("/admin/products/<int:product_id>/edit", methods=["POST"])
@admin_required
def admin_product_edit(product_id):
    product = Product.query.get_or_404(product_id)
    product.name = request.form.get("name", product.name).strip()
    product.description = request.form.get("description", product.description).strip()
    product.price = float(request.form.get("price", product.price) or product.price)
    product.stock = int(request.form.get("stock", product.stock) or product.stock)
    product.category = request.form.get("category", product.category).strip()
    product.image_url = request.form.get("image_url", product.image_url).strip()
    db.session.commit()
    flash(f"Product '{product.name}' updated.", "success")
    return redirect(url_for("admin_products"))


@app.route("/admin/products/<int:product_id>/delete", methods=["POST"])
@admin_required
def admin_product_delete(product_id):
    product = Product.query.get_or_404(product_id)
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
    order = Order.query.get_or_404(order_id)
    status = request.form.get("status", order.status)
    order.status = status
    db.session.commit()
    flash(f"Order #{order.id} status set to {status}.", "success")
    return redirect(url_for("admin_orders"))


@app.route("/admin/users")
@admin_required
def admin_users():
    users = User.query.order_by(User.id).all()
    return render_template("admin/users.html", users=users)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True, port=5000)
