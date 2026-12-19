"""Synthetic seed data (no real personal data). Run: python seed.py"""
from datetime import datetime, timedelta

from app import create_app
from models import Event, EventSession, User, db

DEMO_PASSWORD = "Passw0rd!"  # demo only - synthetic accounts


def seed():
    db.drop_all()
    db.create_all()
    users = [("organizer1", "organizer"), ("volunteer1", "volunteer"), ("volunteer2", "volunteer")]
    users += [(f"participant{i:02d}", "participant") for i in range(1, 11)]
    for name, role in users:
        u = User(username=name, role=role)
        u.set_password(DEMO_PASSWORD)
        db.session.add(u)
    ev = Event(name="Student Tech Workshop Day", event_date=(datetime.utcnow() + timedelta(days=1)).date())
    db.session.add(ev)
    db.session.flush()
    base = datetime.utcnow().replace(minute=0, second=0, microsecond=0) + timedelta(days=1)
    for title, cap, off in [("Intro to Flask", 5, 0), ("Git & GitHub Basics", 3, 2), ("Tiny Seats Lab (cap 2)", 2, 4)]:
        db.session.add(EventSession(event_id=ev.id, title=title, capacity=cap,
                                    starts_at=base + timedelta(hours=off)))
    db.session.commit()
    print("Seeded. Logins (password for all: %s): organizer1, volunteer1, volunteer2, participant01..10" % DEMO_PASSWORD)


if __name__ == "__main__":
    with create_app().app_context():
        seed()
