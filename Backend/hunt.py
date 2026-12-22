"""
QR Clue Hunt.

Flow: a team solves a coding question (on a separate app) -> an organizer
verifies it and releases a clue to that team -> a teammate follows it and scans
the QR at that spot -> a few MCQs, picked at random from the station's pool,
open for the whole team.

No team is sent to the same station twice. Once per game a team may drop a clue
it has not answered yet; the replacement is worth 75%.

main.py owns the models; this module owns the logic and routes. `core` is the
main module, handed over by register_routes() to avoid a circular import.
"""
import json
import os
import random
import secrets
from time import time
from urllib.parse import urlsplit, parse_qs

from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user
from flask_wtf.csrf import generate_csrf, validate_csrf
from sqlalchemy.exc import IntegrityError
from wtforms.validators import ValidationError

core = None
DROP_FACTOR = 0.75


def _db():
    return core.db


# ------------------------------------------------------------------ helpers
def worth(clue, points):
    value = points * DROP_FACTOR if clue.reduced else points
    return int(value) if value == int(value) else value


def add_score(team, points):
    """Atomic increment: teammates now score concurrently from different phones."""
    db, Team = _db(), core.Team
    column = Team.round_1_score if team.current_round == 1 else Team.round_2_score
    db.session.execute(db.update(Team).where(Team.id == team.id).values({column: column + points}))


def release_clue(team, label, solver_id=None):
    """
    Sends a team to a random station it has never visited. Caller commits.
    Returns (clue, None) or (None, reason).
    """
    db, Station, TeamClue = _db(), core.HuntStation, core.TeamClue
    mine = db.session.execute(db.select(TeamClue).where(TeamClue.team_id == team.id)).scalars().all()
    if any(c.release_label == label and c.dropped_at is None for c in mine):
        return None, f"{team.name} already has a clue for {label}."
    visited = {c.station_id for c in mine}
    choices = [
        s for s in db.session.execute(
            db.select(Station).where(Station.round_number == team.current_round)).scalars()
        if s.id not in visited and len(s.questions) >= s.questions_per_team
    ]
    if not choices:
        return None, (f"No checkpoint left for {team.name} in Round {team.current_round}: "
                      "add stations (with enough questions).")

    def count(*conditions):
        return db.session.execute(db.select(core.func.count(TeamClue.id)).where(*conditions)).scalar()

    # Fewest teams sent for this coding question first, then fewest overall; random among equals.
    load = {s.id: (count(TeamClue.station_id == s.id, TeamClue.release_label == label),
                   count(TeamClue.station_id == s.id)) for s in choices}
    best = min(load.values())
    station = random.SystemRandom().choice([s for s in choices if load[s.id] == best])
    picked = random.SystemRandom().sample([q.id for q in station.questions], station.questions_per_team)
    clue = TeamClue(team_id=team.id, station_id=station.id, release_label=label,
                    unlocked_by_user_id=solver_id, question_ids=json.dumps(sorted(picked)))
    db.session.add(clue)
    return clue, None


def drop_clue(team, clue):
    """
    Swaps a clue for one at a new station, worth 75%. Once per team. Commits.
    Returns None, or the reason it was refused (nothing is changed then).
    """
    db, Team, TeamClue, Sub = _db(), core.Team, core.TeamClue, core.HuntSubmission

    def refuse(reason):
        db.session.rollback()
        return reason

    # Conditional updates, so two teammates tapping at once cannot drop twice.
    if not db.session.execute(db.update(Team).where(
            Team.id == team.id, Team.hunt_drop_used.isnot(True)).values(hunt_drop_used=True)).rowcount:
        return refuse("Your team has already used its one drop.")
    if not db.session.execute(db.update(TeamClue).where(
            TeamClue.id == clue.id, TeamClue.dropped_at.is_(None)).values(dropped_at=time())).rowcount:
        return refuse("That clue is no longer active.")
    ids = [q.id for q in assigned_questions(clue)]
    if db.session.execute(db.select(Sub.id).where(Sub.team_id == team.id, Sub.question_id.in_(ids))).first():
        return refuse("You have already answered a question here, so this clue cannot be dropped.")
    replacement, problem = release_clue(team, clue.release_label, clue.unlocked_by_user_id)
    if problem:
        return refuse("There is no other checkpoint to give you, so your drop is still unused.")
    replacement.reduced = True
    db.session.commit()
    return None


def assigned_questions(clue):
    ids = set(json.loads(clue.question_ids or "[]"))
    return [q for q in clue.station.questions if q.id in ids]


def forget_team(team_id):
    db = _db()
    for model in (core.TeamClue, core.HuntSubmission):
        db.session.execute(db.delete(model).where(model.team_id == team_id))


def forget_user(user_id):
    db = _db()
    for column in (core.TeamClue.unlocked_by_user_id, core.TeamClue.scanned_by_user_id,
                   core.HuntSubmission.user_id):
        db.session.execute(db.update(column.class_).where(column == user_id).values({column: None}))


def _team():
    return _db().session.get(core.Team, current_user.team_id) if current_user.team_id else None


def _blocked(team):
    """Same eligibility rules as the arena. Returns a reason, or None."""
    if current_user.is_disqualified or current_user.attempt_status == "DISQUALIFIED":
        return "You are disqualified."
    if not team:
        return "Join or create a team first."
    if team.is_eliminated:
        return "Your team has been eliminated."
    config = core.get_event_config()
    if config.require_venue_check and not team.is_present:
        return "Team attendance not verified at the venue."
    if "RESTRICTED" in (current_user.attempt_status, team.attempt_status):
        return "Locked after a tab/window switch. Ask an organizer to review."
    if team.attempt_status == "DISQUALIFIED":
        return "Your team is disqualified."
    active = config.round_2_active if team.current_round == 2 else config.round_1_active
    if not active:
        return f"Round {team.current_round} is not active."
    duration = config.round_duration_seconds or core.ROUND_DURATION_SECONDS
    if team.round_start_time and time() - team.round_start_time >= duration:
        return "Time is up for this round."
    return None


def _team_clues(team):
    db, TeamClue = _db(), core.TeamClue
    return db.session.execute(
        db.select(TeamClue).join(core.HuntStation)
        .where(TeamClue.team_id == team.id, TeamClue.dropped_at.is_(None),
               core.HuntStation.round_number == team.current_round)
        .order_by(TeamClue.unlocked_at)
    ).scalars().all()


def _clue_to_dict(clue, team, answers):
    station = clue.station
    data = {
        "id": clue.id,
        "label": clue.release_label,
        "clue": station.clue,
        "scanned": clue.scanned_at is not None,
        "reduced": bool(clue.reduced),
        "canDrop": not team.hunt_drop_used and not any(q.id in answers for q in assigned_questions(clue)),
        "topic": None,
        "questions": [],
        "done": False,
    }
    if clue.scanned_at is not None:
        data["topic"] = station.topic
        for q in assigned_questions(clue):
            sub = answers.get(q.id)
            data["questions"].append({
                "id": q.id,
                "content": q.content,
                "options": {"A": q.option_a, "B": q.option_b, "C": q.option_c, "D": q.option_d},
                "points": worth(clue, q.points),
                "answered": sub is not None,
                "chosenOption": sub.chosen_option if sub else None,
                "isCorrect": sub.is_correct if sub else None,
                "correctOption": q.correct_option if sub else None,
            })
        data["done"] = all(q["answered"] for q in data["questions"])
    return data


def normalize_code(raw):
    """Accepts the bare code, or the URL a QR encodes (.../hunt?code=XXXX)."""
    raw = str(raw or "").strip()
    if "code=" in raw:
        raw = (parse_qs(urlsplit(raw).query).get("code") or [""])[0]
    return raw.strip().upper()


def qr_payload(code):
    frontend = os.environ.get("FRONTEND_URL", "").split(",")[0].strip().rstrip("/")
    return f"{frontend}/hunt?code={code}" if frontend else code


def _json_body():
    """Only real application/json bodies, so another website cannot post here."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


# ------------------------------------------------------------------- routes
def register_routes(app, main_module):
    global core
    core = main_module
    db = core.db
    api_login_required = core.api_login_required
    developer_only = core.role_required("developer")

    # ---------------- participant API ----------------
    @app.route("/api/hunt/state")
    @api_login_required
    def hunt_state():
        team = _team()
        reason = _blocked(team)
        if reason:
            return jsonify({"blocked": reason, "clues": [], "teamScore": team.total_score if team else 0})
        Sub = core.HuntSubmission
        answers = {s.question_id: s for s in db.session.execute(
            db.select(Sub).where(Sub.team_id == team.id)).scalars()}
        return jsonify({
            "blocked": None,
            "teamScore": team.total_score,
            "clues": [_clue_to_dict(c, team, answers) for c in _team_clues(team)],
        })

    @app.route("/api/hunt/scan", methods=["POST"])
    @api_login_required
    def hunt_scan():
        team = _team()
        reason = _blocked(team)
        if reason:
            return jsonify({"error": reason}), 403
        code = normalize_code(_json_body().get("code"))
        if not code:
            return jsonify({"error": "No QR code received."}), 400

        clue = next((c for c in _team_clues(team) if c.station.code == code), None)
        if clue is None:
            # Same reply for unknown and other-team codes, so nothing is leaked.
            return jsonify({"error": "This QR does not match any of your team's clues."}), 404
        if clue.scanned_at is None:
            clue.scanned_at = time()
            clue.scanned_by_user_id = current_user.id
            db.session.commit()
        return jsonify({"message": f"Checkpoint found! Topic: {clue.station.topic}", "clueId": clue.id})

    @app.route("/api/hunt/submit", methods=["POST"])
    @api_login_required
    def hunt_submit():
        team = _team()
        reason = _blocked(team)
        if reason:
            return jsonify({"error": reason}), 403
        data = _json_body()
        chosen = str(data.get("chosenOption") or "").strip().upper()
        try:
            question_id = int(data.get("questionId"))
        except (TypeError, ValueError):
            question_id = None
        if question_id is None or chosen not in ("A", "B", "C", "D"):
            return jsonify({"error": "questionId and chosenOption (A/B/C/D) are required."}), 400

        question = db.session.get(core.HuntQuestion, question_id)
        clue = next((c for c in _team_clues(team) if c.scanned_at is not None
                     and question and question.id in {q.id for q in assigned_questions(c)}), None)
        # Touching the row locks it, so an answer cannot slip in while the clue is being dropped.
        TeamClue = core.TeamClue
        if clue is None or not db.session.execute(db.update(TeamClue).where(
                TeamClue.id == clue.id, TeamClue.dropped_at.is_(None))
                .values(scanned_at=TeamClue.scanned_at)).rowcount:
            return jsonify({"error": "Scan the checkpoint QR before answering."}), 403

        correct = chosen == question.correct_option
        db.session.add(core.HuntSubmission(
            team_id=team.id, question_id=question.id, user_id=current_user.id,
            chosen_option=chosen, is_correct=correct))
        try:
            db.session.flush()  # unique constraint: one answer per team
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "Your team already answered this question."}), 409
        points = worth(clue, question.points) if correct else 0
        if correct:
            add_score(team, points)
        db.session.commit()
        return jsonify({
            "correct": correct,
            "pointsEarned": points,
            "correctOption": question.correct_option,
            "teamScore": team.total_score,
        })

    @app.route("/api/hunt/drop", methods=["POST"])
    @api_login_required
    def hunt_drop():
        team = _team()
        reason = _blocked(team)
        if reason:
            return jsonify({"error": reason}), 403
        clue_id = _json_body().get("clueId")
        clue = next((c for c in _team_clues(team) if c.id == clue_id), None)
        if clue is None:
            return jsonify({"error": "That clue is no longer active."}), 404
        problem = drop_clue(team, clue)
        if problem:
            return jsonify({"error": problem}), 409
        return jsonify({"message": "Clue dropped. Your new clue is worth 75% of the marks."})

    # ---------------- organizer pages ----------------
    def check_csrf():
        if app.config.get("WTF_CSRF_ENABLED", True):
            try:
                validate_csrf(request.form.get("csrf_token"))
            except ValidationError:
                abort(400, "Form expired. Reload the page and try again.")

    def field(name):
        return (request.form.get(name) or "").strip()

    def back():
        return redirect(url_for("hunt_admin"))

    @app.route("/developer/hunt")
    @developer_only
    def hunt_admin():
        stations = db.session.execute(db.select(core.HuntStation).order_by(
            core.HuntStation.round_number, core.HuntStation.id)).scalars().all()
        all_teams = db.session.execute(db.select(core.Team).order_by(core.Team.name)).scalars().all()
        releases = db.session.execute(
            db.select(core.TeamClue).order_by(core.TeamClue.unlocked_at.desc())).scalars().all()
        answers = {(s.team_id, s.question_id): s for s in db.session.execute(
            db.select(core.HuntSubmission)).scalars()}
        log = []
        for clue in releases:
            team = db.session.get(core.Team, clue.team_id)
            solver = db.session.get(core.User, clue.unlocked_by_user_id) if clue.unlocked_by_user_id else None
            asked = assigned_questions(clue)
            done = [answers.get((clue.team_id, q.id)) for q in asked]
            log.append({
                "team": team.name, "label": clue.release_label, "location": clue.station.location,
                "solver": solver.name if solver else "-", "released": clue.unlocked_at,
                "scanned": clue.scanned_at, "dropped": clue.dropped_at is not None,
                "reduced": bool(clue.reduced), "answered": sum(a is not None for a in done), "asked": len(asked),
                "points": sum(worth(clue, q.points) for q, a in zip(asked, done) if a and a.is_correct),
            })
        return render_template("hunt_admin.html", stations=stations, teams=all_teams, log=log,
                               csrf=generate_csrf())

    @app.route("/developer/hunt/release", methods=["POST"])
    @developer_only
    def hunt_release():
        check_csrf()
        label = " ".join(field("label").split()).upper()
        team_id, _, solver_id = field("target").partition(":")
        team = db.session.get(core.Team, int(team_id)) if team_id.isdigit() else None
        solver = db.session.get(core.User, int(solver_id)) if solver_id.isdigit() else None
        if not team or not label or (solver and solver.team_id != team.id):
            flash("Pick a team and name the coding question.", "danger")
        elif team.is_eliminated or team.attempt_status == "DISQUALIFIED":
            flash(f"{team.name} is eliminated or disqualified.", "danger")
        else:
            clue, problem = release_clue(team, label, solver.id if solver else None)
            if problem:
                flash(problem, "warning")
            else:
                db.session.commit()
                flash(f"Clue for {label} released to {team.name}: go to {clue.station.location}.", "success")
        return back()

    @app.route("/developer/hunt/station", methods=["POST"])
    @developer_only
    def hunt_add_station():
        check_csrf()
        location, clue, topic = field("location"), field("clue"), field("topic")
        if not (location and clue and topic):
            flash("Location, clue and topic are all required.", "danger")
            return back()
        round_number = 2 if field("round_number") == "2" else 1
        per_team = field("questions_per_team")
        if not per_team.isdigit() or int(per_team) < 1:
            flash("Questions per team must be 1 or more.", "danger")
            return back()
        db.session.add(core.HuntStation(
            round_number=round_number, questions_per_team=int(per_team),
            location=location, clue=clue, topic=topic, code=secrets.token_hex(4).upper()))
        db.session.commit()
        flash("Station added. Now add its question pool (e.g. 10 questions).", "success")
        return back()

    @app.route("/developer/hunt/station/<int:station_id>/question", methods=["POST"])
    @developer_only
    def hunt_add_question(station_id):
        check_csrf()
        station = db.session.get(core.HuntStation, station_id) or abort(404)
        values = {k: field(k) for k in ("content", "option_a", "option_b", "option_c", "option_d")}
        correct = field("correct_option").upper()
        points = field("points")
        if not all(values.values()) or correct not in ("A", "B", "C", "D") or not points.isdigit():
            flash("Fill in the question, all four options, the answer and the points.", "danger")
            return back()
        station.questions.append(core.HuntQuestion(**values, correct_option=correct, points=int(points)))
        db.session.commit()
        flash("Question added.", "success")
        return back()

    @app.route("/developer/hunt/station/<int:station_id>/delete", methods=["POST"])
    @developer_only
    def hunt_delete_station(station_id):
        check_csrf()
        station = db.session.get(core.HuntStation, station_id) or abort(404)
        ids = [q.id for q in station.questions]
        if ids:
            db.session.execute(db.delete(core.HuntSubmission).where(core.HuntSubmission.question_id.in_(ids)))
        db.session.execute(db.delete(core.TeamClue).where(core.TeamClue.station_id == station.id))
        db.session.delete(station)
        db.session.commit()
        flash("Station deleted. Points already earned are kept.", "info")
        return back()

    @app.route("/developer/hunt/print")
    @developer_only
    def hunt_print():
        import segno
        stations = db.session.execute(db.select(core.HuntStation).order_by(core.HuntStation.id)).scalars().all()
        cards = [(s, segno.make_qr(qr_payload(s.code), error="q").svg_inline(scale=8, border=4))
                 for s in stations]
        return render_template("hunt_print.html", cards=cards)
