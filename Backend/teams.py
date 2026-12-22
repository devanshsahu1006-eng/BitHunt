"""
Team membership rules.

- Nobody joins an existing team without the leader's approval.
- The leader may invite a participant who has no team (they must accept).
- Once Round 1 has started, teams are locked: no create, join, invite, kick or switch.
- If the leader goes, the member who joined the team earliest takes over.

As in hunt.py, `core` is the main module, passed in to avoid a circular import.
"""
from time import time

from flask import jsonify, request
from flask_login import current_user

MAX_MEMBERS = 4
core = None


class TeamError(Exception):
    def __init__(self, message, status=409):
        super().__init__(message)
        self.status = status


def locked():
    config = core.get_event_config()
    return bool(config.teams_locked or config.round_1_active)


def _check_unlocked():
    if locked():
        raise TeamError("Teams are locked because Round 1 has started.", 403)


def _check_room(team):
    if team.is_eliminated:
        raise TeamError("That team has been eliminated.", 403)
    if len(team.members) >= MAX_MEMBERS:
        raise TeamError(f"Team '{team.name}' is full (max {MAX_MEMBERS} members).")


def _check_free(user):
    if user.team_id:
        raise TeamError("Already in a team.")
    if user.role != "participant" or user.is_disqualified:
        raise TeamError("This account cannot join a team.", 403)


def forget_team(team_id):
    core.db.session.execute(core.db.delete(core.TeamRequest).where(core.TeamRequest.team_id == team_id))


def forget_user(user_id):
    core.db.session.execute(core.db.delete(core.TeamRequest).where(core.TeamRequest.user_id == user_id))


def _join(user, team):
    user.team = team
    user.team_joined_at = time()
    forget_user(user.id)  # all their other requests and invites lapse


def next_leader(members):
    """Longest-standing member of the team."""
    return min(members, key=lambda m: (m.team_joined_at or 0, m.id))


def find_team(name):
    return core.db.session.execute(core.db.select(core.Team).where(core.Team.name == name)).scalar()


def create_team(user, name):
    _check_unlocked()
    _check_free(user)
    if not name:
        raise TeamError("Enter a team name.", 400)
    if find_team(name):
        raise TeamError("That team name is taken.")
    team = core.Team(name=name, leader_id=user.id)
    core.db.session.add(team)
    core.db.session.flush()
    _join(user, team)
    return team


def _add_request(team, user, kind):
    db, TeamRequest = core.db, core.TeamRequest
    existing = db.session.execute(db.select(TeamRequest).where(
        TeamRequest.team_id == team.id, TeamRequest.user_id == user.id)).scalar()
    if existing:
        raise TeamError("There is already a pending request or invite for this team.")
    db.session.add(TeamRequest(team_id=team.id, user_id=user.id, kind=kind))


def request_to_join(user, name):
    _check_unlocked()
    _check_free(user)
    team = find_team(name)
    if not team:
        raise TeamError("No team has that name.", 404)
    _check_room(team)
    _add_request(team, user, "join")
    return team


def create_or_request(user, name):
    """Sign-up helper: a new name creates a team, an existing one asks its leader."""
    if find_team(name):
        request_to_join(user, name)
        return f"Join request sent to the leader of '{name}'."
    create_team(user, name)
    return f"Team '{name}' created. You are the leader."


def check_can_register(name):
    """Run before an account is created, so a refused team leaves no half-made user."""
    _check_unlocked()
    team = find_team(name) if name else None
    if team:
        _check_room(team)


def _led_team(user):
    team = user.team
    if not team or team.leader_id != user.id:
        raise TeamError("Only the team leader can do this.", 403)
    return team


def invite(leader, email):
    _check_unlocked()
    team = _led_team(leader)
    _check_room(team)
    user = core.db.session.execute(core.db.select(core.User).where(core.User.email == email)).scalar()
    if not user or user.team_id or user.role != "participant" or user.is_disqualified:
        # One reply for every case, so emails cannot be probed.
        raise TeamError("No independent participant has that email.", 404)
    _add_request(team, user, "invite")


def respond(user, request_id, accept):
    """A leader answers a join request; a participant answers an invite."""
    req = core.db.session.get(core.TeamRequest, request_id)
    team = core.db.session.get(core.Team, req.team_id) if req else None
    allowed = req and team and (
        (req.kind == "join" and team.leader_id == user.id and user.team_id == team.id)
        or (req.kind == "invite" and req.user_id == user.id))
    if not allowed:
        raise TeamError("Request not found.", 404)
    if not accept:
        core.db.session.delete(req)
        return
    _check_unlocked()
    joiner = core.db.session.get(core.User, req.user_id)
    _check_free(joiner)
    _check_room(team)
    _join(joiner, team)


def kick(leader, user_id):
    _check_unlocked()
    team = _led_team(leader)
    member = core.db.session.get(core.User, user_id)
    if not member or member.team_id != team.id or member.id == leader.id:
        raise TeamError("That member cannot be removed.", 404)
    member.team = None
    member.team_joined_at = None


def leave(user):
    _check_unlocked()
    team = user.team
    if not team:
        raise TeamError("You are not in a team.")
    user.team = None
    user.team_joined_at = None
    core.db.session.flush()
    core.cleanup_team_after_member_leaves(team, user.id)


def state(user):
    db, TeamRequest = core.db, core.TeamRequest
    team = user.team
    is_leader = bool(team and team.leader_id == user.id)

    def rows(*conditions):
        found = db.session.execute(db.select(TeamRequest).where(*conditions).order_by(TeamRequest.id)).scalars()
        out = []
        for r in found:
            other = db.session.get(core.User, r.user_id)
            target = db.session.get(core.Team, r.team_id)
            if other and target:
                out.append({"id": r.id, "name": other.name, "email": other.email, "teamName": target.name})
        return out

    return {
        "locked": locked(),
        "maxMembers": MAX_MEMBERS,
        "team": {
            "name": team.name,
            "isLeader": is_leader,
            "members": [{"id": m.id, "name": m.name, "isLeader": m.id == team.leader_id, "isYou": m.id == user.id}
                        for m in sorted(team.members, key=lambda m: (m.team_joined_at or 0, m.id))],
            "joinRequests": rows(TeamRequest.team_id == team.id, TeamRequest.kind == "join") if is_leader else [],
            "sentInvites": rows(TeamRequest.team_id == team.id, TeamRequest.kind == "invite") if is_leader else [],
        } if team else None,
        "invitations": [] if team else rows(TeamRequest.user_id == user.id, TeamRequest.kind == "invite"),
        "pendingRequests": [] if team else rows(TeamRequest.user_id == user.id, TeamRequest.kind == "join"),
    }


def register_routes(app, main_module):
    global core
    core = main_module

    def me():
        return core.db.session.get(core.User, current_user.id)

    def run(action):
        try:
            action(me(), request.get_json(silent=True) or {})
            core.db.session.commit()
        except TeamError as error:
            core.db.session.rollback()
            return jsonify({"error": str(error)}), error.status
        return jsonify(state(me()))

    def post(path, endpoint, action):
        def view(**kwargs):
            return run(lambda user, data: action(user, data, **kwargs))
        app.add_url_rule(path, endpoint, core.api_login_required(view), methods=["POST"])

    def text(data, key):
        return str(data.get(key) or "").strip()

    @app.route("/api/team")
    @core.api_login_required
    def team_state():
        return jsonify(state(me()))

    post("/api/team/create", "team_create", lambda u, d: create_team(u, text(d, "name")))
    post("/api/team/request", "team_request", lambda u, d: request_to_join(u, text(d, "name")))
    post("/api/team/invite", "team_invite", lambda u, d: invite(u, text(d, "email").lower()))
    post("/api/team/leave", "team_leave", lambda u, d: leave(u))
    post("/api/team/kick/<int:user_id>", "team_kick", lambda u, d, user_id: kick(u, user_id))
    post("/api/team/requests/<int:request_id>/accept", "team_accept",
         lambda u, d, request_id: respond(u, request_id, True))
    post("/api/team/requests/<int:request_id>/decline", "team_decline",
         lambda u, d, request_id: respond(u, request_id, False))
