"""
clean_accounts.py
=============================================================================
Deliberate, safe account cleanup utility for BitHunt.

WHAT THIS SCRIPT DOES WHEN EXECUTED WITH --confirm:
1. Deletes all user accounts (from `users` table)
2. Deletes all squad/team accounts (from `teams` table)
3. Deletes all team submissions (from `team_submissions` table)
4. Deletes all anti-cheat switch events (from `switch_events` table)

WHAT THIS SCRIPT PRESERVES:
- All contest questions in `questions` table
- All event settings in `event_config` table (round active states, round duration, switching policies)

Usage:
  python Backend/clean_accounts.py          # Dry-run inspection only (reports counts, does not delete)
  python Backend/clean_accounts.py --confirm # Performs deliberate deletion
=============================================================================
"""

import os
import sys
import argparse

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from main import app, db, User, Team, TeamSubmission, SwitchEvent, Question, EventConfig, TeamRequest, TeamClue, HuntSubmission

def inspect_database():
    with app.app_context():
        user_count = db.session.execute(db.select(db.func.count(User.id))).scalar() or 0
        team_count = db.session.execute(db.select(db.func.count(Team.id))).scalar() or 0
        sub_count = db.session.execute(db.select(db.func.count(TeamSubmission.id))).scalar() or 0
        switch_count = db.session.execute(db.select(db.func.count(SwitchEvent.id))).scalar() or 0
        q_count = db.session.execute(db.select(db.func.count(Question.id))).scalar() or 0
        cfg = db.session.get(EventConfig, 1)

        print("\n" + "=" * 60)
        print("BITHUNT DATABASE AUDIT REPORT")
        print("=" * 60)
        print(f"  Users:            {user_count}")
        print(f"  Teams:            {team_count}")
        print(f"  Submissions:      {sub_count}")
        print(f"  Switch Events:    {switch_count}")
        print("-" * 60)
        print(f"  Questions (PRESERVED):    {q_count}")
        print(f"  EventConfig (PRESERVED):  R1 Active={getattr(cfg, 'round_1_active', False)}, R2 Active={getattr(cfg, 'round_2_active', False)}")
        print("=" * 60 + "\n")

        return {
            "users": user_count,
            "teams": team_count,
            "submissions": sub_count,
            "switch_events": switch_count,
            "questions": q_count,
        }

def execute_cleanup():
    with app.app_context():
        stats = inspect_database()
        print("EXECUTING DELIBERATE ACCOUNT CLEANUP...")

        # 1. Delete dependent submissions
        deleted_subs = db.session.execute(db.delete(TeamSubmission)).rowcount
        # 2. Delete dependent switch events
        deleted_switches = db.session.execute(db.delete(SwitchEvent)).rowcount
        for model in (TeamRequest, TeamClue, HuntSubmission):
            db.session.execute(db.delete(model))
        # 3. Delete users
        deleted_users = db.session.execute(db.delete(User)).rowcount
        # 4. Delete teams
        deleted_teams = db.session.execute(db.delete(Team)).rowcount

        db.session.commit()

        print(f"SUCCESSFULLY CLEANED:")
        print(f"  - {deleted_subs} submissions removed")
        print(f"  - {deleted_switches} switch events removed")
        print(f"  - {deleted_users} users removed")
        print(f"  - {deleted_teams} teams removed")
        print("All questions and event configuration have been preserved intact.")
        print("The database is now clean and ready for fresh candidate and squad registrations.\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Clean BitHunt user and team accounts safely.")
    parser.add_argument("--confirm", action="store_true", help="Confirm execution of account cleanup.")
    args = parser.parse_args()

    if args.confirm:
        execute_cleanup()
    else:
        inspect_database()
        print("Dry-run inspection complete. To execute deletion, run with --confirm.")
