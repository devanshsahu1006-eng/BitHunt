from flask import Flask, render_template, redirect, flash, abort, url_for, request, jsonify, session
from flask_bootstrap import Bootstrap5
from flask_cors import CORS
from flask_wtf.csrf import CSRFProtect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy import Integer, String, Text, ForeignKey, Boolean, Float, UniqueConstraint, inspect, text, func, TypeDecorator
from flask_login import LoginManager, login_user, logout_user, login_required, current_user, UserMixin
from flask_sqlalchemy import SQLAlchemy
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from itsdangerous import URLSafeTimedSerializer
import os
import sys
import json
import random
import datetime
from time import time
from dotenv import load_dotenv

# ---------------------------------------------------------------
# Load env from same directory as this file regardless of cwd
# ---------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

DEVELOPER_EMAILS = [
    email.strip().lower()
    for email in os.environ.get("DEVELOPER_EMAILS", "").split(",") if email.strip()
]

ROUND_DURATION_SECONDS = int(os.environ.get("ROUND_DURATION_SECONDS", 1800))

# Allow form.py import from the Backend directory
sys.path.insert(0, BASE_DIR)
import hunt
import teams
from form import SignUpForm, LoginForm, DevLoginForm, AddQuestionForm, JoinTeamForm

# ------ Defining Database ------ #
class Base(DeclarativeBase):
    pass

db = SQLAlchemy(model_class=Base)

# ------ Database Models -------- #
class EventConfig(Base):
    """Global master switches controlled by the developer."""
    __tablename__ = "event_config"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    round_1_active: Mapped[bool] = mapped_column(Boolean, default=False)
    round_2_active: Mapped[bool] = mapped_column(Boolean, default=False)
    round_duration_seconds: Mapped[int] = mapped_column(Integer, default=1800)
    switching_policy: Mapped[str] = mapped_column(String, default="RESTRICT")
    require_venue_check: Mapped[bool] = mapped_column(Boolean, default=False)
    teams_locked: Mapped[bool] = mapped_column(Boolean, default=False)

class Score(TypeDecorator):
    """Marks in quarters (a dropped hunt clue is worth 75%); whole numbers read back as int."""
    impl = Float
    cache_ok = True

    def process_result_value(self, value, dialect):
        return int(value) if value is not None and value == int(value) else value


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True)
    leader_id: Mapped[int] = mapped_column(Integer, nullable=True)

    # Venue Attendance Flag
    is_present: Mapped[bool] = mapped_column(Boolean, default=False)

    # Progression, selection and elimination flags
    is_eliminated: Mapped[bool] = mapped_column(Boolean, default=False)
    eliminated_reason: Mapped[str] = mapped_column(String, nullable=True)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False)
    selection_status: Mapped[str] = mapped_column(String, default="ACTIVE") # ACTIVE, SELECTED, ELIMINATED

    round_1_score: Mapped[float] = mapped_column(Score, default=0)
    hunt_drop_used: Mapped[bool] = mapped_column(Boolean, default=False)
    round_2_score: Mapped[float] = mapped_column(Score, default=0)

    current_round: Mapped[int] = mapped_column(Integer, default=1)
    r1_question_order: Mapped[str] = mapped_column(Text, default="[]")
    r2_question_order: Mapped[str] = mapped_column(Text, default="[]")
    current_question_index: Mapped[int] = mapped_column(Integer, default=0)
    round_start_time: Mapped[float] = mapped_column(Float, nullable=True)

    # Attempt state & anti-cheat counters
    attempt_status: Mapped[str] = mapped_column(String, default="NOT_STARTED")
    switch_count: Mapped[int] = mapped_column(Integer, default=0)

    members: Mapped[list["User"]] = relationship(back_populates="team")
    submissions: Mapped[list["TeamSubmission"]] = relationship(back_populates="team", cascade="all, delete-orphan")

    @property
    def total_score(self):
        return self.round_1_score + self.round_2_score

class User(Base, UserMixin):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    email: Mapped[str] = mapped_column(String, unique=True)
    password: Mapped[str] = mapped_column(String)
    phone: Mapped[str] = mapped_column(String, unique=True)
    role: Mapped[str] = mapped_column(String, default="participant")
    is_disqualified: Mapped[bool] = mapped_column(Boolean, default=False)

    # Attempt state & anti-cheat tracking
    attempt_status: Mapped[str] = mapped_column(String, default="NOT_STARTED")
    switch_count: Mapped[int] = mapped_column(Integer, default=0)
    last_switch_at: Mapped[float] = mapped_column(Float, nullable=True)
    switch_reason: Mapped[str] = mapped_column(String, nullable=True)

    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=True)
    team_joined_at: Mapped[float] = mapped_column(Float, nullable=True)
    team: Mapped["Team"] = relationship(back_populates="members")

class Question(Base):
    __tablename__ = "questions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    option_a: Mapped[str] = mapped_column(String)
    option_b: Mapped[str] = mapped_column(String)
    option_c: Mapped[str] = mapped_column(String)
    option_d: Mapped[str] = mapped_column(String)
    correct_option: Mapped[str] = mapped_column(String(1))
    points: Mapped[int] = mapped_column(Integer, default=10)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=True)

class TeamSubmission(Base):
    __tablename__ = "team_submissions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"))
    submitted_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=True)
    chosen_option: Mapped[str] = mapped_column(String(1))
    is_correct: Mapped[bool] = mapped_column(Boolean)

    team: Mapped["Team"] = relationship(back_populates="submissions")

class SwitchEvent(Base):
    """Timestamped log of participant window/tab switching incidents."""
    __tablename__ = "switch_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=True)
    round_number: Mapped[int] = mapped_column(Integer, default=1)
    event_type: Mapped[str] = mapped_column(String, default="visibilitychange")
    details: Mapped[str] = mapped_column(Text, nullable=True)
    created_at: Mapped[float] = mapped_column(Float, default=time)

    user: Mapped["User"] = relationship()
    team: Mapped["Team"] = relationship()

class TeamRequest(Base):
    """A pending join request (to a leader) or invite (to a participant)."""
    __tablename__ = "team_requests"
    __table_args__ = (UniqueConstraint("team_id", "user_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String)  # "join" or "invite"

# ------ QR Clue Hunt Models ---- #
class HuntStation(Base):
    """A physical checkpoint: a clue that leads to it and the QR code placed there."""
    __tablename__ = "hunt_stations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    round_number: Mapped[int] = mapped_column(Integer, default=1)
    location: Mapped[str] = mapped_column(String)          # organizers only
    clue: Mapped[str] = mapped_column(Text)
    topic: Mapped[str] = mapped_column(String)
    code: Mapped[str] = mapped_column(String, unique=True)  # value inside the QR
    # Each team is asked this many, picked at random from the station's pool.
    questions_per_team: Mapped[int] = mapped_column(Integer, default=3)

    questions: Mapped[list["HuntQuestion"]] = relationship(cascade="all, delete-orphan", order_by="HuntQuestion.id")

class HuntQuestion(Base):
    """Bonus MCQ revealed only after the station's QR is scanned."""
    __tablename__ = "hunt_questions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    station_id: Mapped[int] = mapped_column(ForeignKey("hunt_stations.id"))
    content: Mapped[str] = mapped_column(Text)
    option_a: Mapped[str] = mapped_column(String)
    option_b: Mapped[str] = mapped_column(String)
    option_c: Mapped[str] = mapped_column(String)
    option_d: Mapped[str] = mapped_column(String)
    correct_option: Mapped[str] = mapped_column(String(1))
    points: Mapped[int] = mapped_column(Integer, default=5)

class TeamClue(Base):
    __tablename__ = "team_clues"
    __table_args__ = (UniqueConstraint("team_id", "station_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    station_id: Mapped[int] = mapped_column(ForeignKey("hunt_stations.id"))
    unlocked_by_user_id: Mapped[int] = mapped_column(Integer, nullable=True)
    unlocked_at: Mapped[float] = mapped_column(Float, default=time)
    release_label: Mapped[str] = mapped_column(String, nullable=True)  # which coding question
    question_ids: Mapped[str] = mapped_column(Text, default="[]")      # this team's random pick
    scanned_by_user_id: Mapped[int] = mapped_column(Integer, nullable=True)
    scanned_at: Mapped[float] = mapped_column(Float, nullable=True)
    dropped_at: Mapped[float] = mapped_column(Float, nullable=True)
    reduced: Mapped[bool] = mapped_column(Boolean, default=False)      # replacement after a drop

    station: Mapped["HuntStation"] = relationship()

class HuntSubmission(Base):
    __tablename__ = "hunt_submissions"
    __table_args__ = (UniqueConstraint("team_id", "question_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    question_id: Mapped[int] = mapped_column(ForeignKey("hunt_questions.id"))
    user_id: Mapped[int] = mapped_column(Integer, nullable=True)
    chosen_option: Mapped[str] = mapped_column(String(1))
    is_correct: Mapped[bool] = mapped_column(Boolean)

# ------ App Configuration ------ #
app = Flask(__name__, template_folder=os.path.join(BASE_DIR, "templates"))
Bootstrap5(app)

# CORS: allow the React dev server and any production origin
cors_origins = [
    "http://localhost:5173",
    "http://localhost:4173",
    "http://127.0.0.1:5173",
    "http://127.0.0.1:4173",
]
frontend_url_env = os.environ.get("FRONTEND_URL", "")
if frontend_url_env:
    for o in frontend_url_env.split(","):
        if o.strip():
            cors_origins.append(o.strip())

CORS(
    app,
    supports_credentials=True,
    origins=cors_origins,
    origin_regex=r"^https:\/\/.*\.vercel\.app$"
)

app.config['SECRET_KEY'] = os.environ.get("SECRET_KEY", "fallback_secret_key")

# Database URI configuration: supports DATABASE_URL (e.g. Postgres in production) or local SQLite
database_url = os.environ.get("DATABASE_URL")
if database_url:
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)
    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
else:
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'bithunt.db')}"

# Production cookie configuration for cross-site fetch with credentials
is_production = os.environ.get("FLASK_ENV") == "production" or os.environ.get("VERCEL") == "1"
if is_production:
    app.config["SESSION_COOKIE_SAMESITE"] = os.environ.get("SESSION_COOKIE_SAMESITE", "None")
    app.config["SESSION_COOKIE_SECURE"] = os.environ.get("SESSION_COOKIE_SECURE", "True").lower() == "true"

db.init_app(app)

# CSRF: forms carry a token; /api/* accepts only requests another website cannot forge.
app.config["WTF_CSRF_CHECK_DEFAULT"] = False
csrf = CSRFProtect(app)

@app.before_request
def csrf_guard():
    if request.method in ("GET", "HEAD", "OPTIONS", "TRACE"):
        return None
    if request.path.startswith("/api/"):
        # Both of these force a CORS preflight, which unlisted origins fail.
        if request.is_json or request.headers.get("Authorization", "").startswith("Bearer "):
            return None
        return jsonify({"error": "Send this request as JSON."}), 403
    if app.config.get("WTF_CSRF_ENABLED", True):
        csrf.protect()

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

token_serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

@app.before_request
def check_bearer_token():
    """Authenticates request via Authorization: Bearer <token> for robust cross-origin / refresh auth."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        if token and token not in ("null", "undefined"):
            try:
                data = token_serializer.loads(token, max_age=86400 * 7) # 7-day token validity
                uid = data.get("user_id")
                if uid and (not current_user.is_authenticated or current_user.id != uid):
                    user = db.session.get(User, uid)
                    if user and not user.is_disqualified:
                        login_user(user, remember=True)
            except Exception:
                pass

# ------ Jinja Template Filters ------ #
@app.template_filter('datetimeformat')
def datetimeformat(value, format='%b %d, %H:%M:%S'):
    if value is None:
        return "—"
    try:
        dt = datetime.datetime.fromtimestamp(float(value))
        return dt.strftime(format)
    except Exception:
        return "—"

# ------ Helper Functions ------ #
def get_event_config() -> EventConfig:
    """Retrieves or initializes the singleton EventConfig row."""
    config = db.session.get(EventConfig, 1)
    if not config:
        config = EventConfig(
            id=1,
            round_1_active=False,
            round_2_active=False,
            round_duration_seconds=ROUND_DURATION_SECONDS,
            switching_policy="RESTRICT",
        )
        db.session.add(config)
        db.session.commit()
    return config

def migrate_db():
    """Ensures database schema contains latest anti-cheat, question selection, and contest progression columns."""
    try:
        inspector = inspect(db.engine)
        existing_tables = inspector.get_table_names()

        # Create any missing tables (e.g. switch_events)
        Base.metadata.create_all(db.engine)

        with db.engine.connect() as conn:
            if "users" in existing_tables:
                user_cols = {col["name"] for col in inspector.get_columns("users")}
                if "attempt_status" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN attempt_status VARCHAR DEFAULT 'NOT_STARTED'"))
                if "switch_count" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN switch_count INTEGER DEFAULT 0"))
                if "last_switch_at" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN last_switch_at REAL"))
                if "switch_reason" not in user_cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN switch_reason VARCHAR"))

            if "teams" in existing_tables:
                team_cols = {col["name"] for col in inspector.get_columns("teams")}
                if "attempt_status" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN attempt_status VARCHAR DEFAULT 'NOT_STARTED'"))
                if "switch_count" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN switch_count INTEGER DEFAULT 0"))
                if "is_eliminated" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN is_eliminated BOOLEAN DEFAULT 0"))
                if "eliminated_reason" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN eliminated_reason VARCHAR"))
                if "is_selected" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN is_selected BOOLEAN DEFAULT 0"))
                if "selection_status" not in team_cols:
                    conn.execute(text("ALTER TABLE teams ADD COLUMN selection_status VARCHAR DEFAULT 'ACTIVE'"))

            if "questions" in existing_tables:
                q_cols = {col["name"] for col in inspector.get_columns("questions")}
                if "is_selected" not in q_cols:
                    conn.execute(text("ALTER TABLE questions ADD COLUMN is_selected BOOLEAN DEFAULT 1"))

            if "event_config" in existing_tables:
                config_cols = {col["name"] for col in inspector.get_columns("event_config")}
                if "round_duration_seconds" not in config_cols:
                    conn.execute(text("ALTER TABLE event_config ADD COLUMN round_duration_seconds INTEGER DEFAULT 1800"))
                if "switching_policy" not in config_cols:
                    conn.execute(text("ALTER TABLE event_config ADD COLUMN switching_policy VARCHAR DEFAULT 'RESTRICT'"))
                if "require_venue_check" not in config_cols:
                    conn.execute(text("ALTER TABLE event_config ADD COLUMN require_venue_check BOOLEAN DEFAULT 0"))
                if "teams_locked" not in config_cols:
                    conn.execute(text("ALTER TABLE event_config ADD COLUMN teams_locked BOOLEAN DEFAULT FALSE"))

            for table, column, ddl in (
                ("users", "team_joined_at", "REAL"),
                ("hunt_stations", "questions_per_team", "INTEGER DEFAULT 3"),
                ("team_clues", "release_label", "VARCHAR"),
                ("team_clues", "question_ids", "TEXT DEFAULT '[]'"),
                ("team_clues", "dropped_at", "REAL"),
                ("team_clues", "reduced", "BOOLEAN DEFAULT FALSE"),
                ("teams", "hunt_drop_used", "BOOLEAN DEFAULT FALSE"),
            ):
                if table in existing_tables and column not in {c["name"] for c in inspector.get_columns(table)}:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))

            # SQLite keeps fractions in an INTEGER column; Postgres needs the type changed.
            if db.engine.dialect.name == "postgresql" and "teams" in existing_tables:
                for col in inspector.get_columns("teams"):
                    if col["name"] in ("round_1_score", "round_2_score") and "INT" in str(col["type"]):
                        conn.execute(text(f"ALTER TABLE teams ALTER COLUMN {col['name']} TYPE DOUBLE PRECISION"))

            conn.commit()
    except Exception as e:
        app.logger.warning(f"Schema migration warning: {e}")

with app.app_context():
    os.makedirs(os.path.join(BASE_DIR, 'instance'), exist_ok=True)
    db.create_all()
    migrate_db()
    get_event_config()

def role_required(*roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if not current_user.is_authenticated:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Not authenticated"}), 401
                return redirect(url_for('login'))
            if current_user.role not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Forbidden: unauthorized role"}), 403
                abort(403)
            return f(*args, **kwargs)
        return decorated_function
    return decorator

def api_login_required(f):
    """JSON-returning equivalent of @login_required for /api/* routes."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if not current_user.is_authenticated:
            return jsonify({"error": "Not authenticated"}), 401
        return f(*args, **kwargs)
    return decorated

def start_team_round_session(team: Team, round_num: int):
    """Called when a team starts their round. Shuffles selected questions and starts their timer if not already running."""
    questions = db.session.execute(
        db.select(Question.id).where(
            Question.round_number == round_num,
            Question.is_selected == True
        )
    ).scalars().all()

    shuffled_ids = list(questions)
    random.shuffle(shuffled_ids)

    if round_num == 1:
        team.r1_question_order = json.dumps(shuffled_ids)
    elif round_num == 2:
        team.r2_question_order = json.dumps(shuffled_ids)

    team.current_question_index = 0
    team.current_round = round_num

    # Preserve start time if session already began
    if not team.round_start_time and shuffled_ids:
        team.round_start_time = time()

    team.attempt_status = "IN_PROGRESS"
    for member in team.members:
        if member.attempt_status != "DISQUALIFIED":
            member.attempt_status = "IN_PROGRESS"

    db.session.commit()

def promote_team_to_round_2(team: Team):
    """Moves a team to Round 2 WITHOUT starting their timer or shuffling questions yet."""
    team.current_round = 2
    team.r2_question_order = "[]"
    team.current_question_index = 0
    team.round_start_time = None
    config = get_event_config()
    if config.require_venue_check:
        team.is_present = False  # Requires venue attendance re-verification if enabled
    else:
        team.is_present = True
    team.is_selected = True
    team.is_eliminated = False
    team.selection_status = "SELECTED"
    team.attempt_status = "NOT_STARTED"

def cleanup_team_after_member_leaves(team: Team, leaving_user_id: int):
    hunt.forget_user(leaving_user_id)
    remaining_members = [m for m in team.members if m.id != leaving_user_id]
    if not remaining_members:
        # Delete team's submissions and switch events
        db.session.execute(db.delete(TeamSubmission).where(TeamSubmission.team_id == team.id))
        db.session.execute(db.delete(SwitchEvent).where(SwitchEvent.team_id == team.id))
        hunt.forget_team(team.id)
        teams.forget_team(team.id)
        db.session.delete(team)
    elif team.leader_id == leaving_user_id:
        team.leader_id = teams.next_leader(remaining_members).id

# ================================================================
# JSON HELPER
# ================================================================
def user_to_dict(user: User) -> dict:
    team = user.team
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "phone": user.phone,
        "role": user.role,
        "is_disqualified": user.is_disqualified,
        "attemptStatus": user.attempt_status or "NOT_STARTED",
        "switchCount": user.switch_count or 0,
        "lastSwitchAt": user.last_switch_at,
        "switchReason": user.switch_reason,
        "teamId": user.team_id,
        "teamName": team.name if team else None,
        "isLeader": (team.leader_id == user.id) if (team and team.leader_id) else False,
        "isTeamEliminated": bool(team.is_eliminated) if team else False,
        "eliminatedReason": team.eliminated_reason if team else None,
        "isTeamSelected": bool(team.is_selected) if team else False,
        "teamSelectionStatus": (team.selection_status or "ACTIVE") if team else "ACTIVE",
        "isTeamPresent": bool(team.is_present) if team else False,
        "college": "IIT Dharwad",
    }

# ================================================================
# REST JSON API (/api/*)
# ================================================================

# ---- Auth -------------------------------------------------------
@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(force=True, silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = db.session.execute(db.select(User).where(User.email == email)).scalar()
    if not user or not check_password_hash(user.password, password):
        return jsonify({"error": "Invalid email or password."}), 401

    login_user(user, remember=True)
    token = token_serializer.dumps({"user_id": user.id})
    return jsonify({
        "message": "Login successful.",
        "user": user_to_dict(user),
        "token": token
    }), 200


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(force=True, silent=True) or {}

    name      = (data.get("name") or "").strip()
    email     = (data.get("email") or "").strip().lower()
    password  = data.get("password") or ""
    phone     = (data.get("phone") or "").strip()
    team_name = (data.get("teamName") or data.get("team_name") or "").strip()

    # Basic validation
    if not all([name, email, password, phone]):
        return jsonify({"error": "Name, email, password and phone are required."}), 400
    if len(phone) != 10 or not phone.isdigit():
        return jsonify({"error": "Phone must be exactly 10 digits."}), 400
    if len(password) <= 8:
        return jsonify({"error": "Password must be more than 8 characters."}), 400

    existing = db.session.execute(
        db.select(User).where((User.email == email) | (User.phone == phone))
    ).scalar()
    if existing:
        return jsonify({"error": "Email or phone already registered."}), 409

    hashed_password = generate_password_hash(password, method="pbkdf2:sha256", salt_length=8)
    assigned_role = "developer" if email in DEVELOPER_EMAILS else "participant"

    if assigned_role == "participant":
        try:
            teams.check_can_register(team_name)
        except teams.TeamError as error:
            return jsonify({"error": str(error)}), error.status

    new_user = User(name=name, email=email, password=hashed_password, phone=phone, role=assigned_role)
    db.session.add(new_user)
    db.session.flush()

    team_message = ""
    if assigned_role == "participant" and team_name:
        try:
            team_message = " " + teams.create_or_request(new_user, team_name)
        except teams.TeamError as error:
            db.session.rollback()
            return jsonify({"error": str(error)}), error.status
    db.session.commit()

    login_user(new_user, remember=True)
    token = token_serializer.dumps({"user_id": new_user.id})
    return jsonify({
        "message": "Registration successful." + team_message,
        "user": user_to_dict(new_user),
        "token": token
    }), 201


@app.route("/api/auth/me", methods=["GET"])
def api_me():
    if not current_user.is_authenticated:
        return jsonify({"user": None}), 200
    return jsonify({"user": user_to_dict(current_user)}), 200


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    logout_user()
    session.clear()
    resp = jsonify({"message": "Logged out."})
    resp.delete_cookie(app.config.get("SESSION_COOKIE_NAME", "session"))
    return resp, 200


# ---- Dashboard --------------------------------------------------
@app.route("/api/dashboard", methods=["GET"])
@api_login_required
def api_dashboard():
    config = get_event_config()
    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    members = []
    if team:
        members = [
            {
                "id": m.id,
                "name": m.name,
                "email": m.email,
                "isDisqualified": m.is_disqualified,
                "attemptStatus": m.attempt_status
            } for m in team.members
        ]

    round_num = team.current_round if team else 1
    selected_q_count = db.session.execute(
        db.select(func.count(Question.id)).where(
            Question.round_number == round_num,
            Question.is_selected == True
        )
    ).scalar() or 0

    return jsonify({
        "user": user_to_dict(current_user),
        "team": {
            "id": team.id,
            "name": team.name,
            "leaderId": team.leader_id,
            "isLeader": (team.leader_id == current_user.id),
            "isPresent": team.is_present,
            "isEliminated": bool(team.is_eliminated),
            "eliminatedReason": team.eliminated_reason,
            "isSelected": bool(team.is_selected),
            "selectionStatus": team.selection_status or "ACTIVE",
            "round1Score": team.round_1_score,
            "round2Score": team.round_2_score,
            "totalScore": team.total_score,
            "currentRound": team.current_round,
            "attemptStatus": team.attempt_status or "NOT_STARTED",
            "members": members,
            "selectedQuestionCount": selected_q_count,
        } if team else None,
        "config": {
            "round1Active": config.round_1_active,
            "round2Active": config.round_2_active,
            "requireVenueCheck": config.require_venue_check,
        }
    }), 200


# ---- Contest ----------------------------------------------------
@app.route("/api/contest/overview", methods=["GET"])
@api_login_required
def api_contest_overview():
    config = get_event_config()
    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None

    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    remaining_seconds = None
    if team and team.round_start_time:
        elapsed = int(time() - team.round_start_time)
        remaining_seconds = max(0, duration - elapsed)

    is_restricted = (
        current_user.attempt_status == "RESTRICTED"
        or (team is not None and team.attempt_status == "RESTRICTED")
    )
    is_disqualified = (
        current_user.is_disqualified
        or current_user.attempt_status == "DISQUALIFIED"
        or (team is not None and team.attempt_status == "DISQUALIFIED")
    )
    is_time_expired = (remaining_seconds == 0) if remaining_seconds is not None else False

    round_active = (config.round_2_active if (team and team.current_round == 2) else config.round_1_active)

    round_num = team.current_round if team else 1
    selected_q_count = db.session.execute(
        db.select(func.count(Question.id)).where(
            Question.round_number == round_num,
            Question.is_selected == True
        )
    ).scalar() or 0

    return jsonify({
        "title": "BitHunt: The Doomsday Arena",
        "round1Active": config.round_1_active,
        "round2Active": config.round_2_active,
        "isContestActive": round_active,
        "currentRound": round_num,
        "isPresent": team.is_present if team else False,
        "requireVenueCheck": bool(config.require_venue_check),
        "isEliminated": bool(team.is_eliminated) if team else False,
        "eliminatedReason": team.eliminated_reason if team else None,
        "isSelected": bool(team.is_selected) if team else False,
        "selectionStatus": (team.selection_status or "ACTIVE") if team else "ACTIVE",
        "selectedQuestionCount": selected_q_count,
        "roundStartTime": team.round_start_time if team else None,
        "remainingSeconds": remaining_seconds,
        "roundDurationSeconds": duration,
        "attemptStatus": current_user.attempt_status or (team.attempt_status if team else "NOT_STARTED"),
        "isRestricted": is_restricted,
        "isDisqualified": is_disqualified,
        "isTimeExpired": is_time_expired,
        "switchCount": current_user.switch_count or 0,
        "switchReason": current_user.switch_reason,
        "teamScore": team.total_score if team else 0,
    }), 200


@app.route("/api/contest/start", methods=["POST"])
@api_login_required
def api_contest_start():
    if current_user.is_disqualified or current_user.attempt_status == "DISQUALIFIED":
        return jsonify({"error": "You are disqualified from the competition.", "isDisqualified": True}), 403

    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    if not team:
        return jsonify({"error": "No team assigned. Join or create a team first."}), 400

    if team.is_eliminated:
        return jsonify({
            "error": "Your team has been eliminated from the competition.",
            "isEliminated": True,
            "reason": team.eliminated_reason
        }), 403

    config = get_event_config()
    if config.require_venue_check and not team.is_present:
        return jsonify({"error": "Team attendance not verified at the venue.", "isPresent": False}), 403

    round_num = team.current_round
    if round_num == 1 and not config.round_1_active:
        return jsonify({"error": "Round 1 is locked by organizers.", "isActive": False}), 403
    if round_num == 2 and not config.round_2_active:
        return jsonify({"error": "Round 2 is locked by organizers.", "isActive": False}), 403

    if current_user.attempt_status == "RESTRICTED" or team.attempt_status == "RESTRICTED":
        return jsonify({
            "error": "Quiz attempt is restricted due to tab/window switch. Organizer review required.",
            "isRestricted": True,
            "switchCount": current_user.switch_count,
        }), 403

    # Check that questions have been selected by organizers
    selected_count = db.session.execute(
        db.select(func.count(Question.id)).where(
            Question.round_number == round_num,
            Question.is_selected == True
        )
    ).scalar() or 0
    if selected_count == 0:
        return jsonify({
            "error": "No questions have been selected for this round yet by the organizers.",
            "noQuestions": True
        }), 400

    # If round not started yet, start session
    if not team.round_start_time:
        start_team_round_session(team, round_num)
    else:
        team.attempt_status = "IN_PROGRESS"
        current_user.attempt_status = "IN_PROGRESS"
        db.session.commit()

    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    elapsed = int(time() - team.round_start_time)
    remaining_seconds = max(0, duration - elapsed)

    return jsonify({
        "message": "Round started successfully.",
        "currentRound": round_num,
        "roundStartTime": team.round_start_time,
        "remainingSeconds": remaining_seconds,
        "roundDurationSeconds": duration,
        "attemptStatus": "IN_PROGRESS",
    }), 200


@app.route("/api/contest/switch_event", methods=["POST"])
@api_login_required
def api_contest_switch_event():
    data = request.get_json(force=True, silent=True) or {}
    event_type = data.get("eventType") or "visibilitychange"
    details = data.get("details") or f"Detected focus shift ({event_type})"

    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    round_num = team.current_round if team else 1

    # Log SwitchEvent
    ev = SwitchEvent(
        user_id=current_user.id,
        team_id=team.id if team else None,
        round_number=round_num,
        event_type=event_type,
        details=details,
        created_at=time(),
    )
    db.session.add(ev)

    current_user.switch_count = (current_user.switch_count or 0) + 1
    current_user.last_switch_at = time()
    current_user.switch_reason = details
    current_user.attempt_status = "RESTRICTED"

    if team:
        team.switch_count = (team.switch_count or 0) + 1
        team.attempt_status = "RESTRICTED"

    db.session.commit()

    return jsonify({
        "status": "RESTRICTED",
        "message": "Tab/window switch detected. Attempt is restricted pending organizer review.",
        "switchCount": current_user.switch_count,
        "lastSwitchAt": current_user.last_switch_at,
        "switchReason": current_user.switch_reason,
    }), 200


@app.route("/api/contest/problems", methods=["GET"])
@api_login_required
def api_contest_problems():
    if current_user.is_disqualified or current_user.attempt_status == "DISQUALIFIED":
        return jsonify({"error": "You are disqualified.", "isDisqualified": True}), 403

    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    if not team:
        return jsonify({"error": "No team assigned."}), 400

    if team.is_eliminated:
        return jsonify({
            "error": "Your team has been eliminated from the competition.",
            "isEliminated": True,
            "reason": team.eliminated_reason
        }), 403

    config = get_event_config()
    if config.require_venue_check and not team.is_present:
        return jsonify({"error": "Team attendance not verified at the venue.", "isPresent": False}), 403

    if current_user.attempt_status == "RESTRICTED" or team.attempt_status == "RESTRICTED":
        return jsonify({
            "error": "Quiz attempt is locked due to tab/window switch. Organizer review required.",
            "isRestricted": True,
            "switchCount": current_user.switch_count,
        }), 403

    round_num = team.current_round

    if round_num == 1 and not config.round_1_active:
        return jsonify({"error": "Round 1 is not active yet.", "isActive": False}), 403
    if round_num == 2 and not config.round_2_active:
        return jsonify({"error": "Round 2 is not active yet.", "isActive": False}), 403

    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    if not team.round_start_time:
        start_team_round_session(team, round_num)
    else:
        elapsed = int(time() - team.round_start_time)
        if elapsed >= duration:
            current_user.attempt_status = "EXPIRED"
            team.attempt_status = "EXPIRED"
            db.session.commit()
            return jsonify({"error": "Time limit exceeded. Round has ended.", "timeExpired": True}), 403

    # Query only explicitly SELECTED questions for this round
    questions = db.session.execute(
        db.select(Question).where(
            Question.round_number == round_num,
            Question.is_selected == True
        )
    ).scalars().all()

    # Order according to team question order if available
    order_str = team.r1_question_order if round_num == 1 else team.r2_question_order
    ordered_questions = questions
    try:
        order_ids = json.loads(order_str) if order_str else []
        if order_ids:
            q_map = {q.id: q for q in questions}
            ordered = [q_map[qid] for qid in order_ids if qid in q_map]
            # append any remaining selected questions not yet in order
            for q in questions:
                if q not in ordered:
                    ordered.append(q)
            ordered_questions = ordered
    except Exception:
        pass

    return jsonify([{
        "id": q.id,
        "code": f"BH-R{q.round_number}-{q.id:02d}",
        "title": q.content[:60] + ("..." if len(q.content) > 60 else ""),
        "content": q.content,
        "optionA": q.option_a,
        "optionB": q.option_b,
        "optionC": q.option_c,
        "optionD": q.option_d,
        "points": q.points,
        "roundNumber": q.round_number,
        "difficulty": "Alpha" if q.points <= 10 else "Gamma" if q.points <= 20 else "Omega",
    } for q in ordered_questions]), 200


@app.route("/api/contest/problems/<int:q_id>", methods=["GET"])
@api_login_required
def api_contest_problem_detail(q_id):
    if current_user.is_disqualified or current_user.attempt_status == "DISQUALIFIED":
        return jsonify({"error": "You are disqualified.", "isDisqualified": True}), 403

    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    if not team:
        return jsonify({"error": "No team assigned."}), 400

    if team.is_eliminated:
        return jsonify({"error": "Your team has been eliminated.", "isEliminated": True}), 403

    config = get_event_config()
    if config.require_venue_check and not team.is_present:
        return jsonify({"error": "Team attendance not verified.", "isPresent": False}), 403

    if current_user.attempt_status == "RESTRICTED" or team.attempt_status == "RESTRICTED":
        return jsonify({
            "error": "Quiz attempt is locked due to tab/window switch. Organizer review required.",
            "isRestricted": True,
            "switchCount": current_user.switch_count,
        }), 403

    q = db.session.get(Question, q_id)
    if not q or not q.is_selected or q.round_number != team.current_round:
        return jsonify({"error": "Question not found or not currently active."}), 404

    round_active = config.round_2_active if team.current_round == 2 else config.round_1_active
    if not round_active:
        return jsonify({"error": f"Round {team.current_round} is not active.", "isActive": False}), 403

    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    if team.round_start_time:
        elapsed = int(time() - team.round_start_time)
        if elapsed >= duration:
            current_user.attempt_status = "EXPIRED"
            team.attempt_status = "EXPIRED"
            db.session.commit()
            return jsonify({"error": "Time limit exceeded. Round has ended.", "timeExpired": True}), 403

    return jsonify({
        "id": q.id,
        "code": f"BH-R{q.round_number}-{q.id:02d}",
        "content": q.content,
        "optionA": q.option_a,
        "optionB": q.option_b,
        "optionC": q.option_c,
        "optionD": q.option_d,
        "points": q.points,
        "roundNumber": q.round_number,
        "difficulty": "Alpha" if q.points <= 10 else "Gamma" if q.points <= 20 else "Omega",
    }), 200


@app.route("/api/contest/submit", methods=["POST"])
@api_login_required
def api_contest_submit():
    if current_user.is_disqualified or current_user.attempt_status == "DISQUALIFIED":
        return jsonify({"error": "You are disqualified.", "isDisqualified": True}), 403

    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    if not team:
        return jsonify({"error": "No team assigned."}), 400

    if team.is_eliminated:
        return jsonify({"error": "Your team has been eliminated.", "isEliminated": True}), 403

    config = get_event_config()
    if config.require_venue_check and not team.is_present:
        return jsonify({"error": "Team attendance not verified.", "isPresent": False}), 403

    if current_user.attempt_status == "RESTRICTED" or team.attempt_status == "RESTRICTED":
        return jsonify({
            "error": "Submission rejected: attempt is restricted pending organizer approval.",
            "isRestricted": True,
            "switchCount": current_user.switch_count,
        }), 403

    if team.current_round == 1 and not config.round_1_active:
        return jsonify({"error": "Round 1 is not active."}), 403
    if team.current_round == 2 and not config.round_2_active:
        return jsonify({"error": "Round 2 is not active."}), 403

    # Check timer deadline
    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    if team.round_start_time:
        elapsed = int(time() - team.round_start_time)
        if elapsed >= duration:
            current_user.attempt_status = "EXPIRED"
            team.attempt_status = "EXPIRED"
            db.session.commit()
            return jsonify({"error": "Time is up! Round ended.", "timeExpired": True}), 400

    data = request.get_json(force=True, silent=True) or {}
    question_id = data.get("questionId") or data.get("problemId")
    chosen = (data.get("chosenOption") or data.get("option") or "").upper().strip()

    if not question_id or chosen not in ("A", "B", "C", "D"):
        return jsonify({"error": "questionId and chosenOption (A/B/C/D) are required."}), 400

    question = db.session.get(Question, int(question_id))
    if not question or not question.is_selected or question.round_number != team.current_round:
        return jsonify({"error": "Question not found or inactive."}), 404

    # Anti-double-submit
    already = db.session.execute(
        db.select(TeamSubmission).where(
            TeamSubmission.team_id == team.id,
            TeamSubmission.question_id == question.id,
        )
    ).scalar()
    if already:
        return jsonify({"error": "Already submitted by your team for this question."}), 409

    is_correct = (chosen == question.correct_option)
    sub = TeamSubmission(
        team_id=team.id,
        question_id=question.id,
        submitted_by_user_id=current_user.id,
        chosen_option=chosen,
        is_correct=is_correct,
    )
    db.session.add(sub)

    if is_correct:
        hunt.add_score(team, question.points)

    team.current_question_index += 1
    db.session.commit()


    return jsonify({
        "correct": is_correct,
        "pointsEarned": question.points if is_correct else 0,
        "correctOption": question.correct_option,
        "teamScore": team.total_score,
        "nextQuestionIndex": team.current_question_index,
        "message": "Correct! Points added." if is_correct else "Wrong answer. Moving on.",
    }), 200


@app.route("/api/team/leave_event", methods=["POST"])
@api_login_required
def api_leave_event():
    user = db.session.get(User, current_user.id)
    if not user:
        return jsonify({"error": "User not found."}), 404

    # Remove or nullify submissions from this user
    subs = db.session.execute(
        db.select(TeamSubmission).where(TeamSubmission.submitted_by_user_id == user.id)
    ).scalars().all()
    for s in subs:
        s.submitted_by_user_id = None

    # Delete switch events for this user
    db.session.execute(
        db.delete(SwitchEvent).where(SwitchEvent.user_id == user.id)
    )

    team = user.team
    if team:
        cleanup_team_after_member_leaves(team, user.id)

    teams.forget_user(user.id)
    logout_user()
    session.clear()
    db.session.delete(user)
    db.session.commit()

    resp = jsonify({"message": "Successfully left the event and deleted your account."})
    resp.delete_cookie(app.config.get("SESSION_COOKIE_NAME", "session"))
    return resp, 200


@app.route("/api/contest/leaderboard", methods=["GET"])
def api_contest_leaderboard():
    teams = db.session.execute(db.select(Team)).scalars().all()
    sorted_teams = sorted(teams, key=lambda t: t.total_score, reverse=True)
    return jsonify([{
        "rank": idx + 1,
        "teamId": t.id,
        "teamName": t.name,
        "round1Score": t.round_1_score,
        "round2Score": t.round_2_score,
        "totalScore": t.total_score,
        "currentRound": t.current_round,
        "memberCount": len(t.members),
    } for idx, t in enumerate(sorted_teams)]), 200


# ---- Existing gameplay anti-cheat endpoints (kept for compatibility) ----
@app.route("/api/check_update/<int:current_index>")
@api_login_required
def check_update(current_index):
    team = db.session.get(Team, current_user.team_id)
    if team and team.current_question_index > current_index:
        return jsonify({"updated": True}), 200
    return jsonify({"updated": False}), 200


@app.route("/end_round_early", methods=["POST"])
@api_login_required
def end_round_early():
    user = db.session.get(User, current_user.id)
    if user:
        user.is_disqualified = True
        db.session.commit()
    return jsonify({"status": "disqualified"}), 200


# ================================================================
# ORIGINAL FLASK HTML ROUTES (Admin / Developer dashboard)
# ================================================================

@app.route("/", methods=["GET"])
def home():
    if current_user.is_authenticated:
        if current_user.role == "participant":
            return redirect(url_for("participant_dashboard"))
        elif current_user.role == "developer":
            return redirect(url_for("developer_dashboard"))
    return render_template("index.html")


@app.route("/leaderboard", methods=["GET"])
@login_required
def leaderboard():
    teams = db.session.execute(db.select(Team)).scalars().all()
    sorted_teams = sorted(teams, key=lambda t: t.total_score, reverse=True)
    return render_template("leaderboard.html", teams=sorted_teams)


# ----- Authentication & Account Management ------- #
@app.route("/sign_up", methods=["GET", "POST"])
def sign_up():
    form = SignUpForm()
    if form.validate_on_submit():
        user_email = form.email.data.strip().lower()
        existing_user = db.session.execute(
            db.select(User).where((User.email == user_email) | (User.phone == form.phone.data))
        ).scalar()

        if existing_user:
            flash("Email or Phone No. already registered. Please log in.", "warning")
            return redirect(url_for("login"))

        hashed_password = generate_password_hash(form.password.data, method="pbkdf2:sha256", salt_length=8)
        assigned_role = "developer" if user_email in DEVELOPER_EMAILS else "participant"

        team_name = (form.team_name.data or "").strip()
        new_user = User(name=form.name.data, email=user_email, password=hashed_password,
                        phone=form.phone.data, role=assigned_role)
        try:
            if assigned_role == "participant":
                teams.check_can_register(team_name)
            db.session.add(new_user)
            db.session.flush()
            if assigned_role == "participant" and team_name:
                flash(teams.create_or_request(new_user, team_name), "info")
            db.session.commit()
        except teams.TeamError as error:
            db.session.rollback()
            flash(str(error), "danger")
            return redirect(url_for("sign_up"))

        login_user(new_user)
        return redirect(url_for("home"))

    return render_template("sign_up.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = db.session.execute(db.select(User).where(User.email == form.email.data.strip().lower())).scalar()
        if user and check_password_hash(user.password, form.password.data):
            login_user(user)
            return redirect(url_for("home"))
        else:
            flash("Invalid email or password.", "danger")
    return render_template("login.html", form=form)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))


@app.route("/delete_account", methods=["POST"])
@login_required
def delete_account():
    user = db.session.get(User, current_user.id)
    if user:
        subs = db.session.execute(
            db.select(TeamSubmission).where(TeamSubmission.submitted_by_user_id == user.id)
        ).scalars().all()
        for s in subs:
            s.submitted_by_user_id = None

        if user.team:
            cleanup_team_after_member_leaves(user.team, user.id)

        teams.forget_user(user.id)
        logout_user()
        db.session.delete(user)
        db.session.commit()
        flash("Your account has been permanently deleted from the event.", "info")
    return redirect(url_for("home"))


# ----- Participant & Team Management Routes ------- #
@app.route("/dashboard", methods=["GET", "POST"])
@role_required("participant")
def participant_dashboard():
    team = db.session.get(Team, current_user.team_id) if current_user.team_id else None
    config = get_event_config()
    join_form = JoinTeamForm()

    if not team and join_form.validate_on_submit():
        user = db.session.get(User, current_user.id)
        try:
            flash(teams.create_or_request(user, join_form.team_name.data.strip()), "success")
            db.session.commit()
        except teams.TeamError as error:
            db.session.rollback()
            flash(str(error), "danger")
        return redirect(url_for("participant_dashboard"))

    return render_template("participant_dashboard.html", team=team, join_form=join_form, config=config)


def run_team_form(action, success):
    try:
        action(db.session.get(User, current_user.id))
        db.session.commit()
        flash(success, "info")
    except teams.TeamError as error:
        db.session.rollback()
        flash(str(error), "danger")
    return redirect(url_for("participant_dashboard"))


@app.route("/team/leave", methods=["POST"])
@role_required("participant")
def leave_team():
    return run_team_form(teams.leave, "You have left the team.")


@app.route("/team/remove_member/<int:member_id>", methods=["POST"])
@role_required("participant")
def remove_member(member_id):
    return run_team_form(lambda user: teams.kick(user, member_id), "Member removed.")


# ----- Developer / Admin Routes ------- #
@app.route("/developer/dashboard", methods=["GET"])
@role_required("developer")
def developer_dashboard():
    config = get_event_config()
    teams = db.session.execute(db.select(Team)).scalars().all()
    questions = db.session.execute(db.select(Question).order_by(Question.round_number)).scalars().all()
    disqualified_users = db.session.execute(
        db.select(User).where((User.is_disqualified == True) | (User.attempt_status == "DISQUALIFIED"))
    ).scalars().all()
    restricted_users = db.session.execute(
        db.select(User).where(User.attempt_status == "RESTRICTED")
    ).scalars().all()

    return render_template(
        "developer_dashboard.html",
        config=config,
        teams=teams,
        questions=questions,
        disqualified_users=disqualified_users,
        restricted_users=restricted_users,
    )


@app.route("/developer/allow_continuation/<int:user_id>", methods=["POST"])
@role_required("developer")
def allow_continuation(user_id):
    user = db.session.get(User, user_id)
    if user:
        user.attempt_status = "IN_PROGRESS"
        if user.team:
            other_restricted = any(
                m.attempt_status == "RESTRICTED" for m in user.team.members if m.id != user.id
            )
            if not other_restricted:
                user.team.attempt_status = "IN_PROGRESS"
        db.session.commit()
        flash(f"Continuation permitted for participant '{user.name}'. Answers and timer preserved.", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/deny_continuation/<int:user_id>", methods=["POST"])
@role_required("developer")
def deny_continuation(user_id):
    user = db.session.get(User, user_id)
    if user:
        user.attempt_status = "DISQUALIFIED"
        user.is_disqualified = True
        if user.team:
            user.team.attempt_status = "DISQUALIFIED"
        db.session.commit()
        flash(f"Continuation denied for participant '{user.name}'. Disqualified.", "danger")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/toggle_round/<int:round_num>", methods=["POST"])
@role_required("developer")
def toggle_round(round_num):
    config = get_event_config()
    if round_num == 1:
        config.round_1_active = not config.round_1_active
        state = "UNLOCKED (Live)" if config.round_1_active else "LOCKED"
        flash(f"Round 1 is now {state}.", "success" if config.round_1_active else "warning")
    elif round_num == 2:
        config.round_2_active = not config.round_2_active
        state = "UNLOCKED (Live)" if config.round_2_active else "LOCKED"
        flash(f"Round 2 is now {state}.", "success" if config.round_2_active else "warning")
    if config.round_1_active or config.round_2_active:
        config.teams_locked = True
    db.session.commit()
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/unlock_teams", methods=["POST"])
@role_required("developer")
def unlock_teams():
    get_event_config().teams_locked = False
    db.session.commit()
    flash("Team changes are open again. Unlocking Round 1 will re-lock them.", "info")
    return redirect(url_for("developer_dashboard"))


# JSON admin API routes for real-time control
@app.route("/api/admin/allow_continuation/<int:user_id>", methods=["POST"])
@role_required("developer")
def api_admin_allow_continuation(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    user.attempt_status = "IN_PROGRESS"
    if user.team:
        other_restricted = any(
            m.attempt_status == "RESTRICTED" for m in user.team.members if m.id != user.id
        )
        if not other_restricted:
            user.team.attempt_status = "IN_PROGRESS"
    db.session.commit()
    return jsonify({"message": f"Continuation permitted for {user.name}", "attemptStatus": "IN_PROGRESS"}), 200


@app.route("/api/admin/deny_continuation/<int:user_id>", methods=["POST"])
@role_required("developer")
def api_admin_deny_continuation(user_id):
    user = db.session.get(User, user_id)
    if not user:
        return jsonify({"error": "User not found."}), 404
    user.attempt_status = "DISQUALIFIED"
    user.is_disqualified = True
    if user.team:
        user.team.attempt_status = "DISQUALIFIED"
    db.session.commit()
    return jsonify({"message": f"Continuation denied for {user.name}", "attemptStatus": "DISQUALIFIED"}), 200


@app.route("/api/admin/restricted_participants", methods=["GET"])
@role_required("developer")
def api_admin_restricted_participants():
    config = get_event_config()
    duration = config.round_duration_seconds or ROUND_DURATION_SECONDS
    restricted_users = db.session.execute(
        db.select(User).where(User.attempt_status == "RESTRICTED")
    ).scalars().all()

    data = []
    for u in restricted_users:
        remaining = None
        if u.team and u.team.round_start_time:
            elapsed = int(time() - u.team.round_start_time)
            remaining = max(0, duration - elapsed)
        data.append({
            "id": u.id,
            "name": u.name,
            "email": u.email,
            "teamName": u.team.name if u.team else None,
            "switchCount": u.switch_count or 0,
            "lastSwitchAt": u.last_switch_at,
            "switchReason": u.switch_reason,
            "remainingSeconds": remaining,
            "attemptStatus": u.attempt_status,
        })
    return jsonify(data), 200


@app.route("/api/admin/toggle_round/<int:round_num>", methods=["POST"])
@role_required("developer")
def api_admin_toggle_round(round_num):
    config = get_event_config()
    if round_num == 1:
        config.round_1_active = not config.round_1_active
    elif round_num == 2:
        config.round_2_active = not config.round_2_active
    if config.round_1_active or config.round_2_active:
        config.teams_locked = True
    db.session.commit()
    return jsonify({
        "round1Active": config.round_1_active,
        "round2Active": config.round_2_active,
    }), 200


@app.route("/developer/toggle_venue_check", methods=["POST"])
@role_required("developer")
def toggle_venue_check():
    config = get_event_config()
    config.require_venue_check = not config.require_venue_check
    db.session.commit()
    status = "ENABLED (Venue Attendance strictly required)" if config.require_venue_check else "DISABLED (Open to all registered teams)"
    flash(f"Venue Check requirement is now {status}.", "info")
    return redirect(url_for("developer_dashboard"))


@app.route("/api/admin/toggle_venue_check", methods=["POST"])
@role_required("developer")
def api_admin_toggle_venue_check():
    config = get_event_config()
    config.require_venue_check = not config.require_venue_check
    db.session.commit()
    return jsonify({
        "requireVenueCheck": config.require_venue_check,
        "message": f"Venue check requirement {'enabled' if config.require_venue_check else 'disabled'}."
    }), 200


@app.route("/developer/toggle_question_selection/<int:q_id>", methods=["POST"])
@role_required("developer")
def toggle_question_selection(q_id):
    q = db.session.get(Question, q_id)
    if q:
        q.is_selected = not q.is_selected
        db.session.commit()
        status = "Active in Live Quiz" if q.is_selected else "Excluded from Live Quiz"
        flash(f"Question #{q.id} ({q.content[:30]}...) is now {status}.", "info")
    return redirect(url_for("developer_dashboard"))


@app.route("/api/admin/toggle_question_selection/<int:q_id>", methods=["POST"])
@role_required("developer")
def api_admin_toggle_question_selection(q_id):
    q = db.session.get(Question, q_id)
    if not q:
        return jsonify({"error": "Question not found."}), 404
    q.is_selected = not q.is_selected
    db.session.commit()
    return jsonify({
        "questionId": q.id,
        "isSelected": q.is_selected,
        "roundNumber": q.round_number
    }), 200


@app.route("/developer/select_all_questions/<int:round_num>", methods=["POST"])
@role_required("developer")
def select_all_questions(round_num):
    questions = db.session.execute(
        db.select(Question).where(Question.round_number == round_num)
    ).scalars().all()
    for q in questions:
        q.is_selected = True
    db.session.commit()
    flash(f"All questions for Round {round_num} are now ACTIVE.", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/deselect_all_questions/<int:round_num>", methods=["POST"])
@role_required("developer")
def deselect_all_questions(round_num):
    questions = db.session.execute(
        db.select(Question).where(Question.round_number == round_num)
    ).scalars().all()
    for q in questions:
        q.is_selected = False
    db.session.commit()
    flash(f"All questions for Round {round_num} have been DESELECTED (no questions will appear in quiz).", "warning")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/select_team/<int:team_id>", methods=["POST"])
@role_required("developer")
def select_team(team_id):
    team = db.session.get(Team, team_id)
    if team:
        team.is_selected = True
        team.is_eliminated = False
        team.selection_status = "SELECTED"
        db.session.commit()
        flash(f"Team '{team.name}' has been marked as SELECTED / PASSED.", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/api/admin/select_team/<int:team_id>", methods=["POST"])
@role_required("developer")
def api_admin_select_team(team_id):
    team = db.session.get(Team, team_id)
    if not team:
        return jsonify({"error": "Team not found."}), 404
    team.is_selected = True
    team.is_eliminated = False
    team.selection_status = "SELECTED"
    db.session.commit()
    return jsonify({
        "teamId": team.id,
        "isSelected": team.is_selected,
        "isEliminated": team.is_eliminated,
        "selectionStatus": team.selection_status
    }), 200


@app.route("/developer/eliminate_team/<int:team_id>", methods=["POST"])
@role_required("developer")
def eliminate_team(team_id):
    team = db.session.get(Team, team_id)
    if team:
        team.is_eliminated = True
        team.is_selected = False
        team.selection_status = "ELIMINATED"
        reason = request.form.get("reason") or "Eliminated by event administrators"
        team.eliminated_reason = reason
        db.session.commit()
        flash(f"Team '{team.name}' has been ELIMINATED.", "danger")
    return redirect(url_for("developer_dashboard"))


@app.route("/api/admin/eliminate_team/<int:team_id>", methods=["POST"])
@role_required("developer")
def api_admin_eliminate_team(team_id):
    team = db.session.get(Team, team_id)
    if not team:
        return jsonify({"error": "Team not found."}), 404
    data = request.get_json(force=True, silent=True) or {}
    team.is_eliminated = True
    team.is_selected = False
    team.selection_status = "ELIMINATED"
    team.eliminated_reason = data.get("reason") or "Eliminated by event administrators"
    db.session.commit()
    return jsonify({
        "teamId": team.id,
        "isSelected": team.is_selected,
        "isEliminated": team.is_eliminated,
        "selectionStatus": team.selection_status
    }), 200


@app.route("/developer/reset_team_status/<int:team_id>", methods=["POST"])
@role_required("developer")
def reset_team_status(team_id):
    team = db.session.get(Team, team_id)
    if team:
        team.is_eliminated = False
        team.is_selected = False
        team.selection_status = "ACTIVE"
        team.eliminated_reason = None
        db.session.commit()
        flash(f"Team '{team.name}' status has been reset to ACTIVE.", "info")
    return redirect(url_for("developer_dashboard"))


@app.route("/api/admin/reset_team_status/<int:team_id>", methods=["POST"])
@role_required("developer")
def api_admin_reset_team_status(team_id):
    team = db.session.get(Team, team_id)
    if not team:
        return jsonify({"error": "Team not found."}), 404
    team.is_eliminated = False
    team.is_selected = False
    team.selection_status = "ACTIVE"
    team.eliminated_reason = None
    db.session.commit()
    return jsonify({
        "teamId": team.id,
        "isSelected": team.is_selected,
        "isEliminated": team.is_eliminated,
        "selectionStatus": team.selection_status
    }), 200


@app.route("/developer/toggle_presence/<int:team_id>", methods=["POST"])
@role_required("developer")
def toggle_presence(team_id):
    team = db.session.get(Team, team_id)
    if team:
        team.is_present = not team.is_present
        db.session.commit()
        status = "Present at Venue" if team.is_present else "Absent (Blocked)"
        flash(f"Team '{team.name}' marked as {status}.", "info")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/mark_all_present", methods=["POST"])
@role_required("developer")
def mark_all_present():
    teams = db.session.execute(db.select(Team)).scalars().all()
    for team in teams:
        team.is_present = True
    db.session.commit()
    flash("All registered teams have been marked Present at the venue.", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/pardon/<int:user_id>", methods=["POST"])
@role_required("developer")
def pardon_user(user_id):
    user = db.session.get(User, user_id)
    if user:
        user.is_disqualified = False
        user.attempt_status = "IN_PROGRESS" if user.team and user.team.round_start_time else "NOT_STARTED"
        if user.team:
            user.team.attempt_status = user.attempt_status
        db.session.commit()
        flash(f"Pardoned {user.name}. They can now resume playing.", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/advance_team/<int:team_id>", methods=["POST"])
@role_required("developer")
def advance_team(team_id):
    team = db.session.get(Team, team_id)
    if team:
        if team.current_round == 1:
            promote_team_to_round_2(team)
            db.session.commit()
            flash(f"Team '{team.name}' promoted to Round 2!", "success")
        else:
            flash(f"Team '{team.name}' is already in Round 2.", "warning")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/advance_all_teams", methods=["POST"])
@role_required("developer")
def advance_all_teams():
    teams = db.session.execute(db.select(Team).where(Team.current_round == 1)).scalars().all()
    count = 0
    for team in teams:
        promote_team_to_round_2(team)
        count += 1
    db.session.commit()
    flash(f"Promoted {count} team(s) to Round 2!", "success")
    return redirect(url_for("developer_dashboard"))


@app.route("/developer/add_question", methods=["GET", "POST"])
@role_required("developer")
def add_question():
    form = AddQuestionForm()
    if form.validate_on_submit():
        new_question = Question(
            round_number=form.round_number.data,
            content=form.content.data,
            option_a=form.option_a.data,
            option_b=form.option_b.data,
            option_c=form.option_c.data,
            option_d=form.option_d.data,
            correct_option=form.correct_option.data,
            points=form.points.data
        )
        db.session.add(new_question)
        db.session.commit()
        flash("Question added successfully!", "success")
        return redirect(url_for("developer_dashboard"))
    return render_template("add_question.html", form=form, is_edit=False)


@app.route("/developer/edit_question/<int:q_id>", methods=["GET", "POST"])
@role_required("developer")
def edit_question(q_id):
    question = db.session.get(Question, q_id)
    if not question:
        abort(404)

    form = AddQuestionForm(obj=question)
    if form.validate_on_submit():
        question.round_number = form.round_number.data
        question.content = form.content.data
        question.option_a = form.option_a.data
        question.option_b = form.option_b.data
        question.option_c = form.option_c.data
        question.option_d = form.option_d.data
        question.correct_option = form.correct_option.data
        question.points = form.points.data
        db.session.commit()
        flash("Question updated successfully!", "success")
        return redirect(url_for("developer_dashboard"))

    return render_template("add_question.html", form=form, is_edit=True)


@app.route("/developer/delete_question/<int:q_id>", methods=["POST"])
@role_required("developer")
def delete_question(q_id):
    question = db.session.get(Question, q_id)
    if question:
        subs = db.session.execute(
            db.select(TeamSubmission).where(TeamSubmission.question_id == q_id)
        ).scalars().all()
        for s in subs:
            db.session.delete(s)

        db.session.delete(question)
        db.session.commit()
        flash("Question deleted.", "info")
    return redirect(url_for("developer_dashboard"))


@app.route("/sih_hidden_gateway", methods=["GET", "POST"])
def hidden_dev_gateway():
    form = DevLoginForm()
    if form.validate_on_submit():
        if form.secret_pin.data != os.environ.get("DEV_PIN"):
            flash("Unauthorized access attempt flagged.", "danger")
            return redirect(url_for("home"))

        user_email = form.email.data.strip().lower()
        user = db.session.execute(db.select(User).where(User.email == user_email)).scalar()

        if user:
            if user.role == "developer" and check_password_hash(user.password, form.password.data):
                login_user(user)
                return redirect(url_for("developer_dashboard"))
            else:
                flash("Invalid developer credentials.", "danger")
        elif user_email in DEVELOPER_EMAILS:
            hashed_pw = generate_password_hash(form.password.data, method="pbkdf2:sha256", salt_length=8)
            new_dev = User(
                name="System Admin",
                email=user_email,
                password=hashed_pw,
                phone="0000000000",
                role="developer"
            )
            db.session.add(new_dev)
            db.session.commit()
            login_user(new_dev)
            flash("Developer account created and logged in.", "success")
            return redirect(url_for("developer_dashboard"))
        else:
            flash("Email not authorized for developer access.", "danger")
    return render_template("dev_gateway.html", form=form)


# ----- QR Clue Hunt routes (/api/hunt/*, /developer/hunt) ------ #
hunt.register_routes(app, sys.modules[__name__])
teams.register_routes(app, sys.modules[__name__])


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)