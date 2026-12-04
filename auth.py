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
from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, create_engine, func, inspect, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, declarative_base, sessionmaker

Base = declarative_base()


def _build_engine():
    raw = os.getenv("DATABASE_URL")
    host = os.getenv("DB_HOST")
    if raw:
        url = make_url(raw)
        if url.drivername == "mysql":
            url = url.set(drivername="mysql+pymysql")
    elif host:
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
    role = Column(String(20), nullable=False, default="user", server_default="user")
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
    probabilities = Column(Text)
    details = Column(Text)
    note = Column(String(500), nullable=True)
    created_at = Column(DateTime, server_default=func.now())


_ready = False


def _ensure_columns(eng):
    """Safely add new columns to existing tables without dropping data."""
    insp = inspect(eng)
    with eng.begin() as conn:
        if "users" in insp.get_table_names():
            cols = {c["name"] for c in insp.get_columns("users")}
            if "role" not in cols:
                conn.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'user'"))
        if "predictions" in insp.get_table_names():
            cols = {c["name"] for c in insp.get_columns("predictions")}
            if "note" not in cols:
                conn.execute(text("ALTER TABLE predictions ADD COLUMN note VARCHAR(500) NULL"))


def get_db():
    global _ready
    if engine is None:
        raise HTTPException(503, "Database is not configured (DATABASE_URL is missing).")
    if not _ready:
        try:
            Base.metadata.create_all(engine)
            _ensure_columns(engine)
            _ready = True
        except Exception as exc:
            print("Database error:", exc)
            raise HTTPException(503, "Database is unavailable. Please try again shortly.")
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ---------------------------------------------------------------- security
JWT_SECRET = os.getenv("JWT_SECRET") or secrets.token_hex(32)
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_EMAILS = {e.strip().lower() for e in ADMIN_EMAIL.split(",") if e.strip()}  # one or more, comma-separated


def is_admin(user) -> bool:
    """Admin if the database says so, or if the email is listed in ADMIN_EMAIL (works for existing accounts too)."""
    return user.role == "admin" or user.email in ADMIN_EMAILS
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


def require_admin(user: User = Depends(current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(403, "Admin access required.")
    return user


def _public(user: User) -> dict:
    return {"id": user.id, "name": user.name, "email": user.email, "role": "admin" if is_admin(user) else user.role}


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
    note: Optional[str] = None


class NoteUpdateIn(BaseModel):
    note: str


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
    role = "admin" if email in ADMIN_EMAILS else "user"
    user = User(name=name, email=email, password_hash=hash_password(body.password), role=role)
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
        note=(body.note or "").strip()[:500] or None,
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
            "note": r.note or "",
            "saved_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.put("/history/{record_id}")
def update_history_note(
    record_id: int,
    body: NoteUpdateIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rec = db.get(PredictionRecord, record_id)
    if not rec:
        raise HTTPException(404, "Prediction not found.")
    if rec.user_id != user.id and not is_admin(user):
        raise HTTPException(403, "Not allowed to edit this prediction.")
    rec.note = body.note.strip()[:500] or None
    db.commit()
    return {"id": rec.id, "note": rec.note or ""}


@router.delete("/history/{record_id}")
def delete_history(
    record_id: int,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    rec = db.get(PredictionRecord, record_id)
    if not rec:
        raise HTTPException(404, "Prediction not found.")
    if rec.user_id != user.id and not is_admin(user):
        raise HTTPException(403, "Not allowed to delete this prediction.")
    db.delete(rec)
    db.commit()
    return {"deleted": record_id}


@router.get("/admin/stats")
def admin_stats(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    total_users = db.query(func.count(User.id)).scalar()
    total_predictions = db.query(func.count(PredictionRecord.id)).scalar()
    counts = (
        db.query(PredictionRecord.severity, func.count(PredictionRecord.id))
        .group_by(PredictionRecord.severity)
        .all()
    )
    severity_breakdown = {f"S{s}": c for s, c in counts}
    recent = db.query(PredictionRecord).order_by(PredictionRecord.id.desc()).limit(10).all()
    return {
        "total_users": total_users,
        "total_predictions": total_predictions,
        "severity_breakdown": severity_breakdown,
        "recent_predictions": [
            {"id": r.id, "user_id": r.user_id, "city": r.city, "severity": r.severity, "note": r.note or ""}
            for r in recent
        ],
    }
