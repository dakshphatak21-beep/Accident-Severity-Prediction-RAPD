"""
Login + history for the Severity AI API (FastAPI + MySQL).

Add to your existing main.py:

    from auth import router as auth_router
    app.include_router(auth_router)

Environment variables (set them on Render, never put them in code):
    DATABASE_URL   mysql+pymysql://USER:PASSWORD@HOST:3306/DBNAME
      or, instead of DATABASE_URL, these separate settings (easier, no escaping needed):
    DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
    JWT_SECRET     a long random string (python -c "import secrets; print(secrets.token_hex(32))")
Optional:
    DB_SSL=1       force an encrypted connection (needed by Aiven, TiDB Cloud, etc.)
    DB_SSL_CA      path to the provider's CA certificate, to also verify the server
"""
import os
import re
import json
import secrets
import datetime as dt
from typing import List, Optional

import bcrypt
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, create_engine, func
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base, sessionmaker

# ---------------------------------------------------------------- database
Base = declarative_base()


def _build_engine():
    raw = os.getenv("DATABASE_URL")
    host = os.getenv("DB_HOST")
    if raw:
        url = make_url(raw)
        if url.drivername == "mysql":  # many providers hand out mysql://...
            url = url.set(drivername="mysql+pymysql")
    elif host:
        # Separate settings: no need to escape special characters in the password.
        url = URL.create(
            "mysql+pymysql",
            username=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD"),
            host=host,
            port=int(os.getenv("DB_PORT", "3306")),
            database=os.getenv("DB_NAME"),
        )
    else:
        return None
    query = dict(url.query)
    wants_ssl = os.getenv("DB_SSL") == "1" or any(k in query for k in ("ssl-mode", "ssl_mode", "ssl"))
    for k in ("ssl-mode", "ssl_mode", "ssl"):
        query.pop(k, None)
    url = url.set(query=query)
    connect_args = {}
    if url.drivername.startswith("mysql") and wants_ssl:
        ca = os.getenv("DB_SSL_CA")
        connect_args["ssl"] = {"ca": ca} if ca else {"check_hostname": False}
    return create_engine(url, pool_pre_ping=True, pool_recycle=280, connect_args=connect_args)


engine = _build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False) if engine else None


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    created_at = Column(DateTime, server_default=func.now())


class PredictionRecord(Base):
    __tablename__ = "predictions"
    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    city = Column(String(120), nullable=False)
    location = Column(String(255))
    pred_date = Column(String(10))
    pred_hour = Column(Integer)
    severity = Column(Integer, nullable=False)
    probabilities = Column(Text)  # JSON list of 4 numbers
    details = Column(Text)        # JSON: weather + road features
    created_at = Column(DateTime, server_default=func.now())


_ready = False


def get_db():
    """Creates the tables on first use, then hands out a session."""
    global _ready
    if engine is None:
        raise HTTPException(503, "Database is not configured (DATABASE_URL is missing).")
    if not _ready:
        try:
            Base.metadata.create_all(engine)
            _ready = True
        except Exception as exc:  # noqa: BLE001
            print("Database error:", exc)
            raise HTTPException(503, "Database is unavailable. Please try again shortly.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------- security
JWT_SECRET = os.getenv("JWT_SECRET")
if not JWT_SECRET:
    print("WARNING: JWT_SECRET is not set. Using a temporary key, so logins reset on every restart.")
    JWT_SECRET = secrets.token_hex(32)
TOKEN_DAYS = 7
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt()).decode("utf-8")


def check_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:72], hashed.encode("utf-8"))
    except ValueError:
        return False


def make_token(user_id: int) -> str:
    exp = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=TOKEN_DAYS)
    return jwt.encode({"sub": str(user_id), "exp": exp}, JWT_SECRET, algorithm="HS256")


def current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Please log in.")
    try:
        data = jwt.decode(authorization.split(" ", 1)[1], JWT_SECRET, algorithms=["HS256"])
        user = db.get(User, int(data["sub"]))
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Your session has expired. Please log in again.")
    if not user:
        raise HTTPException(401, "Account not found. Please log in again.")
    return user


def _public(user: User) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email}


# ---------------------------------------------------------------- routes
router = APIRouter()


class SignupIn(BaseModel):
    name: str
    email: str
    password: str


class LoginIn(BaseModel):
    email: str
    password: str


class HistoryIn(BaseModel):
    city: str
    location: Optional[str] = None
    date: Optional[str] = None
    hour: Optional[int] = None
    severity: int
    probabilities: Optional[List[float]] = None
    details: Optional[dict] = None


@router.post("/auth/signup")
def signup(body: SignupIn, db: Session = Depends(get_db)):
    name, email = body.name.strip(), body.email.strip().lower()
    if not name or len(name) > 100:
        raise HTTPException(400, "Please enter your name (up to 100 characters).")
    if not EMAIL_RE.match(email) or len(email) > 255:
        raise HTTPException(400, "Please enter a valid email address.")
    if len(body.password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(409, "An account with this email already exists. Try logging in.")
    user = User(name=name, email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "An account with this email already exists. Try logging in.")
    return {"token": make_token(user.id), "user": _public(user)}


@router.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == body.email.strip().lower()).first()
    if not user or not check_password(body.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password.")
    return {"token": make_token(user.id), "user": _public(user)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    return _public(user)


@router.post("/history")
def save_history(body: HistoryIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.severity not in (1, 2, 3, 4):
        raise HTTPException(400, "Severity must be between 1 and 4.")
    details = json.dumps(body.details or {})
    if len(details) > 4000:
        raise HTTPException(400, "Details are too large.")
    rec = PredictionRecord(
        user_id=user.id,
        city=body.city.strip()[:120],
        location=(body.location or "")[:255] or None,
        pred_date=(body.date or "")[:10] or None,
        pred_hour=body.hour,
        severity=body.severity,
        probabilities=json.dumps(body.probabilities or []),
        details=details,
    )
    db.add(rec)
    db.commit()
    return {"id": rec.id}


@router.get("/history")
def list_history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(PredictionRecord)
        .filter(PredictionRecord.user_id == user.id)
        .order_by(PredictionRecord.id.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": r.id,
            "city": r.city,
            "location": r.location,
            "date": r.pred_date,
            "hour": r.pred_hour,
            "severity": r.severity,
            "probabilities": json.loads(r.probabilities or "[]"),
            "details": json.loads(r.details or "{}"),
            "saved_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]
