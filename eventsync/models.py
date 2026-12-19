import sqlite3
from datetime import datetime, timezone

from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, UniqueConstraint, event
from sqlalchemy.engine import Engine
from werkzeug.security import check_password_hash, generate_password_hash

db = SQLAlchemy()


def utcnow():
    """Naive UTC timestamp (all times in the DB are UTC)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    if isinstance(dbapi_conn, sqlite3.Connection):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


class User(UserMixin, db.Model):
    __tablename__ = "user"
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(30), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False)  # participant | volunteer | organizer
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint("role IN ('participant','volunteer','organizer')", name="ck_user_role"),
    )

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)


class Event(db.Model):
    __tablename__ = "event"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    event_date = db.Column(db.Date, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    sessions = db.relationship("EventSession", backref="event", cascade="all, delete-orphan")


class EventSession(db.Model):
    """A workshop session inside an event. Holds the seat capacity."""
    __tablename__ = "event_session"
    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("event.id"), nullable=False)
    title = db.Column(db.String(100), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False)
    capacity = db.Column(db.Integer, nullable=False)
    checked_in_count = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    __table_args__ = (
        CheckConstraint("capacity > 0", name="ck_capacity_pos"),
        CheckConstraint("checked_in_count >= 0 AND checked_in_count <= capacity", name="ck_count_range"),
    )


class Registration(db.Model):
    __tablename__ = "registration"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("event_session.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    user = db.relationship("User")
    session = db.relationship("EventSession")
    __table_args__ = (UniqueConstraint("user_id", "session_id", name="uq_registration"),)


class ParticipantCode(db.Model):
    """Short-lived check-in token issued to a registration."""
    __tablename__ = "participant_code"
    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(db.Integer, db.ForeignKey("registration.id"), nullable=False)
    code = db.Column(db.String(12), unique=True, nullable=False)
    issued_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    revoked = db.Column(db.Boolean, nullable=False, default=False)
    registration = db.relationship("Registration")


class Checkin(db.Model):
    """One row per registration -> a participant can never be counted twice."""
    __tablename__ = "checkin"
    id = db.Column(db.Integer, primary_key=True)
    registration_id = db.Column(db.Integer, db.ForeignKey("registration.id"), nullable=False, unique=True)
    code_id = db.Column(db.Integer, db.ForeignKey("participant_code.id"), nullable=False)
    session_id = db.Column(db.Integer, db.ForeignKey("event_session.id"), nullable=False)
    volunteer_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    checked_in_at = db.Column(db.DateTime, nullable=False, default=utcnow)


class AuditEntry(db.Model):
    __tablename__ = "audit_entry"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    actor_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=True)
    actor_name = db.Column(db.String(30), nullable=False, default="anonymous")
    action = db.Column(db.String(40), nullable=False)
    entity = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.Integer)
    old_state = db.Column(db.String(60))
    new_state = db.Column(db.String(60))
    result = db.Column(db.String(30), nullable=False)  # accepted | duplicate | rejected:<reason>
    detail = db.Column(db.String(200))
