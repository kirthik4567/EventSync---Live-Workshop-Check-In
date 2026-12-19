import threading

from models import AuditEntry, Checkin, EventSession, ParticipantCode, db
from tests.conftest import expire, login, make_code, post


def count(app, sid=1):
    with app.app_context():
        rows = Checkin.query.filter_by(session_id=sid).count()
        counter = db.session.get(EventSession, sid).checked_in_count
        return rows, counter


def test_valid_checkin(app):
    c = login(app.test_client(), "vol1")
    r = post(c, make_code(app, "p1"))
    assert r.status_code == 200 and r.json["result"] == "accepted"
    assert count(app) == (1, 1)


def test_double_scan_counts_once(app):
    c = login(app.test_client(), "vol1")
    code = make_code(app, "p1")
    assert post(c, code).json["duplicate"] is False
    r = post(c, code)
    assert r.status_code == 200 and r.json["duplicate"] is True
    assert count(app) == (1, 1)


def test_expired_code_rejected(app):
    c = login(app.test_client(), "vol1")
    code = make_code(app, "p1")
    expire(app, code, 5)
    r = post(c, code)
    assert r.status_code == 410 and r.json["result"] == "expired"
    assert count(app) == (0, 0)


def test_hidden_challenge_duplicate_with_code_expired_20s_ago(app):
    """Checked in earlier, code now expired 20s ago, scanned from another kiosk -> idempotent, no recount."""
    k1 = login(app.test_client(), "vol1")
    k2 = login(app.test_client(), "vol2")
    code = make_code(app, "p1")
    assert post(k1, code).status_code == 200
    expire(app, code, 20)
    r = post(k2, code)
    assert r.status_code == 200 and r.json["duplicate"] is True
    assert count(app) == (1, 1)


def test_invalid_code_and_invalid_session(app):
    c = login(app.test_client(), "vol1")
    assert post(c, "ZZZZZZ").json["result"] == "invalid_code"
    r = post(c, make_code(app, "p1"), sid=999)
    assert r.status_code == 404 and r.json["result"] == "invalid_session"


def test_wrong_session(app):
    c = login(app.test_client(), "vol1")
    code = make_code(app, "p1", session_id=1)
    assert post(c, code, sid=3).json["result"] == "wrong_session"
    assert count(app, 1) == (0, 0)


def test_revoked_code(app):
    c = login(app.test_client(), "vol1")
    code = make_code(app, "p1")
    with app.app_context():
        ParticipantCode.query.filter_by(code=code).first().revoked = True
        db.session.commit()
    r = post(c, code)
    assert r.status_code == 403 and r.json["result"] == "revoked"


def test_new_code_revokes_old(app):
    c = login(app.test_client(), "vol1")
    old = make_code(app, "p1")
    new = make_code(app, "p1")
    assert post(c, old).json["result"] == "revoked"
    assert post(c, new).json["result"] == "accepted"


def test_maximum_seats(app):
    c = login(app.test_client(), "vol1")
    a, b = make_code(app, "p1", 2), make_code(app, "p2", 2)  # session 2 has capacity 1
    assert post(c, a, 2).json["result"] == "accepted"
    r = post(c, b, 2)
    assert r.status_code == 409 and r.json["result"] == "full"
    assert count(app, 2) == (1, 1)


def test_participant_cannot_checkin_or_see_organizer(app):
    c = login(app.test_client(), "p1")
    assert post(c, "ABCDEF").status_code == 403
    assert c.get("/audit").status_code == 403
    assert c.get("/organizer").status_code == 403
    with app.app_context():
        assert AuditEntry.query.filter_by(result="rejected:forbidden").count() >= 1


def test_volunteer_cannot_open_organizer_pages(app):
    c = login(app.test_client(), "vol1")
    assert c.get("/organizer").status_code == 403
    assert c.post("/organizer/events", data={"name": "x", "event_date": "2030-01-01"}).status_code == 403


def test_unauthenticated_api_is_401(app):
    r = app.test_client().post("/api/checkin", json={"code": "A", "session_id": 1})
    assert r.status_code == 401


def run_threads(targets):
    errors = []

    def wrap(fn):
        def inner():
            try:
                fn()
            except Exception as e:  # pragma: no cover
                errors.append(e)
        return inner
    ts = [threading.Thread(target=wrap(t)) for t in targets]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors, errors


def test_two_kiosks_same_checkin_one_accepted(app):
    """Two kiosks submit the same check-in at the same moment -> exactly one accepted count."""
    code = make_code(app, "p1")
    results = []
    barrier = threading.Barrier(2)

    def kiosk(name):
        def go():
            c = login(app.test_client(), name)
            barrier.wait()
            results.append(post(c, code).json)
        return go
    run_threads([kiosk("vol1"), kiosk("vol2")])
    assert sorted(r["duplicate"] for r in results) == [False, True]
    assert count(app) == (1, 1)


def test_concurrent_capacity_never_exceeded(app):
    """5 different participants race for 1 seat -> exactly 1 accepted."""
    codes = [make_code(app, f"p{i}", 2) for i in range(1, 6)]
    results = []
    barrier = threading.Barrier(5)

    def kiosk(code):
        def go():
            c = login(app.test_client(), "vol1")
            barrier.wait()
            results.append(post(c, code, 2).json["result"])
        return go
    run_threads([kiosk(cd) for cd in codes])
    assert results.count("accepted") == 1 and results.count("full") == 4
    assert count(app, 2) == (1, 1)


def test_audit_records_actor_states_and_result(app):
    c = login(app.test_client(), "vol1")
    post(c, make_code(app, "p1"))
    with app.app_context():
        e = AuditEntry.query.filter_by(action="checkin", result="accepted").first()
        assert e.actor_name == "vol1" and e.old_state == "not_checked_in" and e.new_state == "checked_in"


def test_summary_api_and_filter(app):
    c = login(app.test_client(), "vol1")
    post(c, make_code(app, "p1"))
    d = c.get("/api/summary").json
    assert d["total_checked_in"] == 1 and "server_time" in d
    assert [s["title"] for s in c.get("/api/summary?q=tiny").json["sessions"]] == ["Tiny"]
    assert c.get("/api/summary?q=nomatch").json["sessions"] == []


def test_participant_register_twice_is_blocked(app):
    c = login(app.test_client(), "p1")
    c.post("/sessions/1/register")
    r = c.post("/sessions/1/register", follow_redirects=True)
    assert b"already registered" in r.data
