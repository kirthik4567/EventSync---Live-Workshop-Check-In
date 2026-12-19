"""Business rules: code issuing, check-in, audit trail, live summary."""
import secrets
from datetime import timedelta

from flask import current_app
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError

from models import (AuditEntry, Checkin, EventSession, ParticipantCode,
                    Registration, db, utcnow)

# No 0/O/1/I so codes are easy to read aloud / type at a kiosk
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def audit(actor, action, entity, entity_id, old, new, result, detail=None):
    """Add an audit row to the current transaction (caller commits)."""
    db.session.add(AuditEntry(
        actor_id=getattr(actor, "id", None),
        actor_name=getattr(actor, "username", "anonymous"),
        action=action, entity=entity, entity_id=entity_id,
        old_state=old, new_state=new, result=result,
        detail=(detail or "")[:200] or None,
    ))


def issue_code(reg, actor):
    """Revoke any active code of this registration and issue a fresh short-lived one."""
    for old in ParticipantCode.query.filter_by(registration_id=reg.id, revoked=False).all():
        old.revoked = True
    for _ in range(10):
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        if not ParticipantCode.query.filter_by(code=code).first():
            break
    pc = ParticipantCode(
        registration_id=reg.id, code=code,
        expires_at=utcnow() + timedelta(seconds=current_app.config["CODE_TTL_SECONDS"]),
    )
    db.session.add(pc)
    db.session.flush()
    audit(actor, "issue_code", "ParticipantCode", pc.id, None, "active", "accepted")
    return pc


def _reject(actor, session_id, result, message, status=400, entity_id=None):
    db.session.rollback()
    audit(actor, "checkin", "Checkin", entity_id or session_id, None, None,
          f"rejected:{result}", message)
    db.session.commit()
    return status, {"ok": False, "result": result, "message": message}


def _duplicate(actor, reg, existing):
    audit(actor, "checkin", "Checkin", existing.id, "checked_in", "checked_in",
          "duplicate", "Repeat scan ignored (idempotent)")
    db.session.commit()
    return 200, {
        "ok": True, "duplicate": True, "result": "already_checked_in",
        "message": f"Already checked in at {existing.checked_in_at:%H:%M:%S} UTC - not counted again",
    }


def perform_checkin(code_str, session_id, actor):
    """Validate and record one check-in. Returns (http_status, json_dict).

    Order matters: an already-checked-in participant gets an idempotent
    success BEFORE expiry/revocation are examined (hidden-challenge rule).
    Capacity is enforced by one atomic UPDATE ... WHERE count < capacity,
    and double counting is blocked by UNIQUE(checkin.registration_id).
    """
    code_str = (code_str or "").strip().upper()
    sess = db.session.get(EventSession, session_id) if isinstance(session_id, int) else None
    if not sess:
        return _reject(actor, None, "invalid_session", "Session does not exist", 404)

    pc = ParticipantCode.query.filter_by(code=code_str).first() if code_str else None
    if not pc:
        return _reject(actor, sess.id, "invalid_code", "Unknown code")

    reg = pc.registration
    if reg.session_id != sess.id:
        return _reject(actor, sess.id, "wrong_session", "Code is for a different session")

    existing = Checkin.query.filter_by(registration_id=reg.id).first()
    if existing:
        return _duplicate(actor, reg, existing)

    if pc.revoked:
        return _reject(actor, sess.id, "revoked", "Code was revoked", 403)
    if pc.expires_at <= utcnow():
        return _reject(actor, sess.id, "expired", "Code expired - participant must request a new one", 410)

    # Atomic seat claim (safe even with many kiosks at once)
    res = db.session.execute(
        update(EventSession)
        .where(EventSession.id == sess.id, EventSession.checked_in_count < EventSession.capacity)
        .values(checked_in_count=EventSession.checked_in_count + 1)
    )
    if res.rowcount == 0:
        db.session.rollback()
        existing = Checkin.query.filter_by(registration_id=reg.id).first()
        if existing:
            return _duplicate(actor, reg, existing)
        return _reject(actor, sess.id, "full", "Session is full", 409)

    try:
        ck = Checkin(registration_id=reg.id, code_id=pc.id, session_id=sess.id, volunteer_id=actor.id)
        db.session.add(ck)
        db.session.flush()
        audit(actor, "checkin", "Checkin", ck.id, "not_checked_in", "checked_in", "accepted",
              f"code {pc.code} session {sess.id}")
        db.session.commit()
    except IntegrityError:
        # Another kiosk won the race for the same participant: undo the seat claim.
        db.session.rollback()
        existing = Checkin.query.filter_by(registration_id=reg.id).first()
        if existing:
            return _duplicate(actor, reg, existing)
        return _reject(actor, sess.id, "conflict", "Conflict, please retry", 409)

    return 200, {"ok": True, "duplicate": False, "result": "accepted",
                 "message": f"Checked in for {sess.title}"}


def summary_data(event_id=None, q=None):
    query = EventSession.query
    if event_id:
        query = query.filter(EventSession.event_id == event_id)
    if q:
        query = query.filter(EventSession.title.ilike(f"%{q}%"))
    sessions = query.order_by(EventSession.starts_at).all()
    counts = dict(db.session.query(Checkin.session_id, func.count(Checkin.id))
                  .group_by(Checkin.session_id).all())
    rows = []
    for s in sessions:
        n = counts.get(s.id, 0)
        rows.append({
            "id": s.id, "event": s.event.name, "title": s.title,
            "starts_at": s.starts_at.strftime("%Y-%m-%d %H:%M"),
            "capacity": s.capacity, "checked_in": n,
            "remaining": s.capacity - n,
            "registered": Registration.query.filter_by(session_id=s.id).count(),
        })
    return {"sessions": rows, "server_time": utcnow().strftime("%H:%M:%S"),
            "total_checked_in": sum(r["checked_in"] for r in rows)}
