# My Cookie Shop

Basic e-commerce mock app for **security testing practice**.

Stack: Python / Flask / Jinja2 / SQLite

> Intentionally simple. Do not treat this as a production application.

## Setup

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python seed.py
python app.py
```

Open http://127.0.0.1:5000

## Sample accounts

| Username | Password     | Role     |
|----------|--------------|----------|
| admin    | admin123     | admin    |
| alice    | password123  | customer |
| bob      | password123  | customer |
| carol    | password123  | customer |
| dave     | letmein      | customer |

## Pages

- `/` — product listing
- `/product/<id>` — product detail
- `/cart` — shopping cart
- `/checkout` — mock checkout (login required)
- `/login`, `/register` — authentication
- `/profile` — profile + order history
- `/admin` — admin dashboard (admin role only)

## Project layout

```
app.py              Flask routes
models.py           SQLAlchemy models
seed.py             Reset DB + sample data
templates/          Jinja2 templates
static/             CSS + placeholder images
instance/           SQLite DB (created at runtime)
```

Re-run `python seed.py` anytime to wipe and reseed the database.
