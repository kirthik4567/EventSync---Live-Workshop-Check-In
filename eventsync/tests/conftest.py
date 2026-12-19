import os
import sys
import tempfile
from datetime import timedelta

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app
from models import Event, EventSession, ParticipantCode, Registration, User, db, utcnow
from services import issue_code


@pytest.fixture()
def app():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})
    with app.app_context():
        db.create_all()
        for name, role in [("org", "organizer"), ("vol1", "volunteer"), ("vol2", "volunteer")] + \
                          [(f"p{i}", "participant") for i in range(1, 7)]:
            u = User(username=name, role=role)
            u.set_password("Passw0rd!")
            db.session.add(u)
        ev = Event(name="E", event_date=utcnow().date())
        db.session.add(ev)
        db.session.flush()
        db.session.add(EventSession(event_id=ev.id, title="Big", capacity=5, starts_at=utcnow()))
        db.session.add(EventSession(event_id=ev.id, title="Tiny", capacity=1, starts_at=utcnow()))
        db.session.add(EventSession(event_id=ev.id, title="Other", capacity=5, starts_at=utcnow()))
        db.session.commit()
    yield app
    os.remove(path)


def login(client, name):
    r = client.post("/login", data={"username": name, "password": "Passw0rd!"})
    assert r.status_code == 302
    return client


def make_code(app, participant, session_id=1):
    """Register participant in a session and issue a code. Returns code string."""
    with app.app_context():
        u = User.query.filter_by(username=participant).first()
        reg = Registration.query.filter_by(user_id=u.id, session_id=session_id).first()
        if not reg:
            reg = Registration(user_id=u.id, session_id=session_id)
            db.session.add(reg)
            db.session.flush()
        pc = issue_code(reg, u)
        db.session.commit()
        return pc.code


def expire(app, code, seconds=20):
    with app.app_context():
        pc = ParticipantCode.query.filter_by(code=code).first()
        pc.expires_at = utcnow() - timedelta(seconds=seconds)
        db.session.commit()


def post(client, code, sid=1):
    return client.post("/api/checkin", json={"code": code, "session_id": sid})
