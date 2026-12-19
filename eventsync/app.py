import re
from datetime import datetime
from functools import wraps

from flask import (Flask, abort, flash, jsonify, redirect, render_template,
                   request, url_for)
from flask_login import (LoginManager, current_user, login_required,
                         login_user, logout_user)
from flask_wtf.csrf import CSRFError, CSRFProtect
from sqlalchemy.exc import IntegrityError

from config import Config
from models import (AuditEntry, Checkin, Event, EventSession, ParticipantCode,
                    Registration, User, db, utcnow)
from services import audit, issue_code, perform_checkin, summary_data

csrf = CSRFProtect()
login_manager = LoginManager()
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,30}$")


def roles_required(*roles):
    """Server-side authorization (never rely on hidden buttons)."""
    def deco(fn):
        @wraps(fn)
        @login_required
        def wrapper(*a, **kw):
            if current_user.role not in roles:
                audit(current_user, "access", "Route", None, None, None,
                      "rejected:forbidden", request.path)
                db.session.commit()
                abort(403)
            return fn(*a, **kw)
        return wrapper
    return deco


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


@login_manager.unauthorized_handler
def unauthorized():
    if request.path.startswith("/api/"):
        return jsonify(ok=False, result="unauthenticated", message="Login required"), 401
    return redirect(url_for("login"))


def create_app(config=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    if config:
        app.config.update(config)
    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    with app.app_context():
        db.create_all()

    register_routes(app)
    register_errors(app)
    return app


def register_errors(app):
    @app.errorhandler(403)
    def e403(_):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, result="forbidden", message="Permission denied"), 403
        return render_template("error.html", code=403, msg="Permission denied for your role."), 403

    @app.errorhandler(404)
    def e404(_):
        return render_template("error.html", code=404, msg="Page not found."), 404

    @app.errorhandler(CSRFError)
    def ecsrf(_):
        if request.path.startswith("/api/"):
            return jsonify(ok=False, result="csrf", message="Session expired, reload page"), 400
        return render_template("error.html", code=400, msg="Form expired. Reload and try again."), 400

    @app.errorhandler(500)
    def e500(err):
        app.logger.error("Server error on %s: %s", request.path, type(err).__name__)  # no secrets logged
        db.session.rollback()
        return render_template("error.html", code=500, msg="Something went wrong."), 500


def register_routes(app):
    @app.route("/")
    def index():
        return redirect(url_for("dashboard" if current_user.is_authenticated else "login"))

    # ---------- auth ----------
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if request.method == "POST":
            u = request.form.get("username", "").strip()
            p = request.form.get("password", "")
            if not USERNAME_RE.match(u):
                flash("Username: 3-30 letters, digits or underscore.", "error")
            elif len(p) < 8:
                flash("Password must be at least 8 characters.", "error")
            else:
                user = User(username=u, role="participant")  # self-signup = participant only
                user.set_password(p)
                db.session.add(user)
                try:
                    db.session.commit()
                except IntegrityError:
                    db.session.rollback()
                    flash("Username already taken.", "error")
                    return render_template("register.html")
                flash("Account created. Please log in.", "ok")
                return redirect(url_for("login"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            user = User.query.filter_by(username=request.form.get("username", "").strip()).first()
            if user and user.check_password(request.form.get("password", "")):
                login_user(user)
                audit(user, "login", "User", user.id, None, None, "accepted")
                db.session.commit()
                return redirect(url_for("dashboard"))
            audit(None, "login", "User", None, None, None, "rejected:bad_credentials")
            db.session.commit()
            flash("Invalid username or password.", "error")
        return render_template("login.html")

    @app.route("/logout", methods=["POST"])
    @login_required
    def logout():
        logout_user()
        return redirect(url_for("login"))

    # ---------- dashboard (role based) ----------
    @app.route("/dashboard")
    @login_required
    def dashboard():
        events = Event.query.order_by(Event.event_date).all()
        if current_user.role == "participant":
            regs = {r.session_id: r for r in Registration.query.filter_by(user_id=current_user.id)}
            codes, checked = {}, set()
            for sid, r in regs.items():
                if Checkin.query.filter_by(registration_id=r.id).first():
                    checked.add(sid)
                pc = (ParticipantCode.query.filter_by(registration_id=r.id, revoked=False)
                      .order_by(ParticipantCode.id.desc()).first())
                if pc:
                    codes[sid] = pc
            return render_template("participant.html", events=events, regs=regs,
                                   codes=codes, checked=checked, now=utcnow())
        event_id = request.args.get("event_id", type=int)
        q = request.args.get("q", "").strip()
        return render_template("live.html", events=events, event_id=event_id, q=q,
                               data=summary_data(event_id, q))

    # ---------- participant actions ----------
    @app.route("/sessions/<int:sid>/register", methods=["POST"])
    @roles_required("participant")
    def register_session(sid):
        sess = db.get_or_404(EventSession, sid)
        reg = Registration(user_id=current_user.id, session_id=sess.id)
        db.session.add(reg)
        try:
            db.session.flush()
            audit(current_user, "register", "Registration", reg.id, None, "registered", "accepted")
            db.session.commit()
            flash(f"Registered for {sess.title}.", "ok")
        except IntegrityError:
            db.session.rollback()
            flash("You are already registered for this session.", "error")
        return redirect(url_for("dashboard"))

    @app.route("/sessions/<int:sid>/code", methods=["POST"])
    @roles_required("participant")
    def new_code(sid):
        reg = Registration.query.filter_by(user_id=current_user.id, session_id=sid).first()
        if not reg:
            abort(403)
        if Checkin.query.filter_by(registration_id=reg.id).first():
            flash("You are already checked in.", "error")
        else:
            issue_code(reg, current_user)
            db.session.commit()
            flash("New check-in code issued. Old codes no longer work.", "ok")
        return redirect(url_for("dashboard"))

    # ---------- volunteer / organizer ----------
    @app.route("/checkin")
    @roles_required("volunteer", "organizer")
    def checkin_page():
        sessions = EventSession.query.order_by(EventSession.starts_at).all()
        return render_template("checkin.html", sessions=sessions)

    @app.route("/api/checkin", methods=["POST"])
    @roles_required("volunteer", "organizer")
    def api_checkin():
        data = request.get_json(silent=True) or {}
        sid = data.get("session_id")
        sid = int(sid) if str(sid).isdigit() else None
        status, body = perform_checkin(data.get("code"), sid, current_user)
        return jsonify(body), status

    @app.route("/api/summary")
    @roles_required("volunteer", "organizer")
    def api_summary():
        return jsonify(summary_data(request.args.get("event_id", type=int),
                                    request.args.get("q", "").strip()))

    # ---------- organizer ----------
    @app.route("/organizer")
    @roles_required("organizer")
    def organizer():
        events = Event.query.order_by(Event.event_date).all()
        active = (ParticipantCode.query.filter_by(revoked=False)
                  .order_by(ParticipantCode.id.desc()).limit(50).all())
        return render_template("organizer.html", events=events, codes=active, now=utcnow())

    @app.route("/organizer/events", methods=["POST"])
    @roles_required("organizer")
    def create_event():
        name = request.form.get("name", "").strip()
        try:
            d = datetime.strptime(request.form.get("event_date", ""), "%Y-%m-%d").date()
        except ValueError:
            d = None
        if not name or len(name) > 100 or not d:
            flash("Valid event name and date required.", "error")
        else:
            ev = Event(name=name, event_date=d)
            db.session.add(ev)
            db.session.flush()
            audit(current_user, "create_event", "Event", ev.id, None, "created", "accepted")
            db.session.commit()
            flash("Event created.", "ok")
        return redirect(url_for("organizer"))

    @app.route("/organizer/sessions", methods=["POST"])
    @roles_required("organizer")
    def create_session():
        try:
            ev = db.session.get(Event, int(request.form.get("event_id", "")))
            cap = int(request.form.get("capacity", ""))
            start = datetime.strptime(request.form.get("starts_at", ""), "%Y-%m-%dT%H:%M")
            title = request.form.get("title", "").strip()
            if not ev or not title or len(title) > 100 or not (1 <= cap <= 500):
                raise ValueError
        except ValueError:
            flash("Valid event, title, start time and capacity (1-500) required.", "error")
            return redirect(url_for("organizer"))
        s = EventSession(event_id=ev.id, title=title, starts_at=start, capacity=cap)
        db.session.add(s)
        db.session.flush()
        audit(current_user, "create_session", "EventSession", s.id, None, f"capacity={cap}", "accepted")
        db.session.commit()
        flash("Session created.", "ok")
        return redirect(url_for("organizer"))

    @app.route("/organizer/codes/<int:cid>/revoke", methods=["POST"])
    @roles_required("organizer")
    def revoke_code(cid):
        pc = db.get_or_404(ParticipantCode, cid)
        old = "revoked" if pc.revoked else "active"
        pc.revoked = True
        audit(current_user, "revoke_code", "ParticipantCode", pc.id, old, "revoked", "accepted")
        db.session.commit()
        flash("Code revoked.", "ok")
        return redirect(url_for("organizer"))

    @app.route("/audit")
    @roles_required("organizer")
    def audit_page():
        q = AuditEntry.query
        result = request.args.get("result", "").strip()
        action = request.args.get("action", "").strip()
        actor = request.args.get("actor", "").strip()
        if result:
            q = q.filter(AuditEntry.result.like(f"{result}%"))
        if action:
            q = q.filter(AuditEntry.action == action)
        if actor:
            q = q.filter(AuditEntry.actor_name.ilike(f"%{actor}%"))
        rows = q.order_by(AuditEntry.id.desc()).limit(200).all()
        return render_template("audit.html", rows=rows, result=result, action=action, actor=actor)
