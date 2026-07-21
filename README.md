# My Cookie Shop

E-commerce mock app for **security testing practice**.

Stack: Python / Flask / Jinja2 / SQLite

## Branches

| Branch | Purpose |
|--------|---------|
| `vulnerable` | Intentionally insecure baseline for local practice only |
| `patched` | Hardened teaching baseline (this branch) |

`patched` is a learning reference, **not** a claim of production certification.

```bash
git checkout vulnerable   # practice target
git checkout patched      # hardened version
git diff vulnerable...patched
```

## Setup (patched)

```bash
python -m venv .venv

# Windows
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env      # Windows
# cp .env.example .env      # macOS / Linux
```

Edit `.env` and set a strong `SECRET_KEY`, for example:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Then:

```bash
python seed.py
python app.py
```

Open http://127.0.0.1:5000

### Local HTTP vs HTTPS cookies

- Default: `SESSION_COOKIE_SECURE=0` so the session cookie works on local HTTP.
- Behind HTTPS, set `SESSION_COOKIE_SECURE=1` in `.env`.

## Sample accounts

| Username | Password     | Role     |
|----------|--------------|----------|
| admin    | admin123     | admin    |
| alice    | password123  | customer |
| bob      | password123  | customer |
| carol    | password123  | customer |
| dave     | letmein12    | customer |

Passwords are stored as Werkzeug hashes (not plaintext).

## Security controls on `patched`

- Opaque server-side sessions (SQLite via Flask-Session)
- HttpOnly + SameSite=Lax cookies, bounded lifetime
- CSRF protection on all state-changing forms
- Password hashing + generic login errors
- Login/register rate limiting
- Safe redirect validation
- Input validation / allowlists for business fields
- Checkout totals from database prices + stock checks
- Security response headers (CSP, frame denial, nosniff, etc.)
- Mock card fields are never persisted

## Tests

```bash
pytest -q
```

## Project layout

```
app.py              Flask app factory + routes
models.py           SQLAlchemy models
seed.py             Reset DB + sample data (hashed passwords)
tests/              Security regression tests
templates/          Jinja2 templates (CSRF-aware)
static/             CSS + placeholder images
.env.example        Non-secret configuration template
instance/           SQLite DB (created at runtime)
```

Re-run `python seed.py` anytime to wipe and reseed the database.
