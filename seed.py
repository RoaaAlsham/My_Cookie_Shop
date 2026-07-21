"""Seed the SQLite database with sample users and products."""

import os

from dotenv import load_dotenv

load_dotenv()

# Ensure seed can import the app when .env is present.
if not os.environ.get("SECRET_KEY"):
    raise SystemExit("SECRET_KEY is required. Copy .env.example to .env first.")

from app import app
from models import Order, OrderItem, Product, User, db


SAMPLE_USERS = [
    {
        "username": "admin",
        "email": "admin@mycookieshop.local",
        "password": "admin123",
        "role": "admin",
        "full_name": "Shop Admin",
        "address": "1 Bakery Lane",
    },
    {
        "username": "alice",
        "email": "alice@example.com",
        "password": "password123",
        "role": "customer",
        "full_name": "Alice Baker",
        "address": "12 Sweet Street",
    },
    {
        "username": "bob",
        "email": "bob@example.com",
        "password": "password123",
        "role": "customer",
        "full_name": "Bob Crumble",
        "address": "45 Cookie Ave",
    },
    {
        "username": "carol",
        "email": "carol@example.com",
        "password": "password123",
        "role": "customer",
        "full_name": "Carol Dough",
        "address": "78 Oven Road",
    },
    {
        "username": "dave",
        "email": "dave@example.com",
        "password": "letmein12",
        "role": "customer",
        "full_name": "Dave Sprinkle",
        "address": "3 Flour Court",
    },
]

SAMPLE_PRODUCTS = [
    {
        "name": "Classic Chocolate Chip",
        "description": "Our signature cookie with gooey chocolate chips and a soft center.",
        "price": 3.50,
        "stock": 100,
        "category": "Classics",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Double Chocolate Fudge",
        "description": "Rich cocoa dough loaded with dark chocolate chunks.",
        "price": 4.00,
        "stock": 80,
        "category": "Chocolate",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Oatmeal Raisin",
        "description": "Chewy oats, plump raisins, and a hint of cinnamon.",
        "price": 3.25,
        "stock": 90,
        "category": "Classics",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Peanut Butter Bliss",
        "description": "Creamy peanut butter cookie with a classic criss-cross top.",
        "price": 3.75,
        "stock": 70,
        "category": "Nutty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Snickerdoodle",
        "description": "Buttery cookie rolled in cinnamon sugar.",
        "price": 3.25,
        "stock": 85,
        "category": "Classics",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "White Chocolate Macadamia",
        "description": "White chocolate chips and roasted macadamia nuts.",
        "price": 4.50,
        "stock": 60,
        "category": "Nutty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Lemon Shortbread",
        "description": "Crisp shortbread with bright lemon zest.",
        "price": 3.00,
        "stock": 75,
        "category": "Citrus",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Salted Caramel Cookie",
        "description": "Soft caramel pockets finished with sea salt flakes.",
        "price": 4.25,
        "stock": 55,
        "category": "Specialty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Mint Chocolate Chip",
        "description": "Cool mint dough studded with dark chocolate chips.",
        "price": 3.75,
        "stock": 65,
        "category": "Chocolate",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Ginger Snap",
        "description": "Spicy ginger cookie with a satisfying crunch.",
        "price": 3.00,
        "stock": 95,
        "category": "Spiced",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Red Velvet Cookie",
        "description": "Velvet-red cocoa cookie with cream cheese chips.",
        "price": 4.00,
        "stock": 50,
        "category": "Specialty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Almond Biscotti",
        "description": "Twice-baked almond biscotti, perfect with coffee.",
        "price": 3.50,
        "stock": 40,
        "category": "Nutty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Matcha White Chip",
        "description": "Earthy matcha cookie with white chocolate chips.",
        "price": 4.25,
        "stock": 45,
        "category": "Specialty",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Coconut Lime",
        "description": "Toasted coconut and zesty lime in a soft cookie.",
        "price": 3.75,
        "stock": 50,
        "category": "Citrus",
        "image_url": "/static/images/placeholder.svg",
    },
    {
        "name": "Birthday Cake Cookie",
        "description": "Vanilla cake-batter cookie with colorful sprinkles.",
        "price": 3.50,
        "stock": 70,
        "category": "Specialty",
        "image_url": "/static/images/placeholder.svg",
    },
]


def seed():
    with app.app_context():
        db.drop_all()
        db.create_all()

        for user_data in SAMPLE_USERS:
            password = user_data.pop("password")
            user = User(**user_data)
            user.set_password(password)
            db.session.add(user)

        for product_data in SAMPLE_PRODUCTS:
            db.session.add(Product(**product_data))

        db.session.commit()

        alice = User.query.filter_by(username="alice").first()
        cookie = Product.query.filter_by(name="Classic Chocolate Chip").first()
        fudge = Product.query.filter_by(name="Double Chocolate Fudge").first()

        order = Order(
            user_id=alice.id,
            total=cookie.price * 2 + fudge.price,
            status="completed",
            shipping_name=alice.full_name,
            shipping_address=alice.address,
            shipping_city="Cookietown",
            shipping_zip="10001",
            payment_method="mock_card",
        )
        db.session.add(order)
        db.session.flush()

        db.session.add(
            OrderItem(order_id=order.id, product_id=cookie.id, quantity=2, price=cookie.price)
        )
        db.session.add(
            OrderItem(order_id=order.id, product_id=fudge.id, quantity=1, price=fudge.price)
        )
        db.session.commit()

        print("Database seeded successfully (passwords hashed).")
        print(f"  Users: {User.query.count()}")
        print(f"  Products: {Product.query.count()}")
        print(f"  Orders: {Order.query.count()}")
        print()
        print("Sample logins:")
        print("  admin / admin123  (admin)")
        print("  alice / password123  (customer)")
        print("  bob / password123  (customer)")
        print("  carol / password123  (customer)")
        print("  dave / letmein12  (customer)")


if __name__ == "__main__":
    seed()
