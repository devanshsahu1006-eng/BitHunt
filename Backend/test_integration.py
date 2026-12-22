"""
Integration and End-to-End Verification Test Suite for BitHunt Platform
Exercises:
1. Question Selection & Activation
2. Team Progression & Elimination Logic
3. Real-time State Synchronization
4. Anti-Cheat & Continuation Workflow
5. Leave Event & Account Cleanup
6. Dual Token & Cookie Authentication
"""

import os
import sys
import json
import unittest

# Ensure Backend directory is in path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from main import app, db, User, Team, Question, EventConfig, TeamSubmission, SwitchEvent, token_serializer, get_event_config
from werkzeug.security import generate_password_hash

class BitHuntIntegrationTestCase(unittest.TestCase):
    def setUp(self):
        # Configure app for isolated testing
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False
        self.client = app.test_client()

        with app.app_context():
            # Reset event config
            cfg = get_event_config()
            cfg.round_1_active = False
            cfg.round_2_active = False
            cfg.round_duration_seconds = 1800
            cfg.require_venue_check = False
            cfg.teams_locked = False
            db.session.commit()

            # Clean test users if any
            test_emails = ["admin@parsec.iitdh.ac.in", "alice@iitdh.ac.in", "bob@iitdh.ac.in"]
            for email in test_emails:
                u = db.session.execute(db.select(User).where(User.email == email)).scalar()
                if u:
                    db.session.delete(u)
            team_test = db.session.execute(db.select(Team).where(Team.name == "CyberDoom")).scalar()
            if team_test:
                db.session.delete(team_test)
            db.session.commit()

            # Create developer admin
            admin = User(
                name="Admin Lead",
                email="admin@parsec.iitdh.ac.in",
                password=generate_password_hash("adminpassword123"),
                phone="9999999999",
                role="developer",
            )
            db.session.add(admin)
            db.session.commit()

            self.admin_id = admin.id
            self.admin_token = token_serializer.dumps({"user_id": admin.id})

    def tearDown(self):
        with app.app_context():
            test_emails = ["admin@parsec.iitdh.ac.in", "alice@iitdh.ac.in", "bob@iitdh.ac.in"]
            for email in test_emails:
                u = db.session.execute(db.select(User).where(User.email == email)).scalar()
                if u:
                    db.session.delete(u)
            team_test = db.session.execute(db.select(Team).where(Team.name == "CyberDoom")).scalar()
            if team_test:
                db.session.delete(team_test)
            qs = db.session.execute(db.select(Question).where(Question.content.like("Round % - %"))).scalars().all()
            for q in qs:
                db.session.delete(q)
            db.session.commit()

    def test_questions_are_locked_to_the_teams_round(self):
        with app.app_context():
            r1, r2 = [
                Question(round_number=n, content=f"Round {n} - Lock check", option_a="a", option_b="b",
                         option_c="c", option_d="d", correct_option="A", points=10, is_selected=True)
                for n in (1, 2)
            ]
            db.session.add_all([r1, r2])
            db.session.commit()
            r1_id, r2_id = r1.id, r2.id

        res = self.client.post("/api/auth/register", json={
            "name": "Alice", "email": "alice@iitdh.ac.in", "password": "password123",
            "phone": "8888888888", "teamName": "CyberDoom"})
        headers = {"Authorization": f"Bearer {res.get_json()['token']}"}
        with app.app_context():
            get_event_config().round_1_active = True
            db.session.commit()

        # A Round 1 team can neither read nor answer a Round 2 question
        self.assertEqual(self.client.get(f"/api/contest/problems/{r2_id}", headers=headers).status_code, 404)
        res = self.client.post("/api/contest/submit", headers=headers,
                               json={"questionId": r2_id, "chosenOption": "A"})
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.get(f"/api/contest/problems/{r1_id}", headers=headers).status_code, 200)

        # Nor can it read a question while its round is locked
        with app.app_context():
            get_event_config().round_1_active = False
            db.session.commit()
        self.assertEqual(self.client.get(f"/api/contest/problems/{r1_id}", headers=headers).status_code, 403)

    def test_full_contest_lifecycle(self):
        # 1. Admin logs in and creates 3 questions: 2 for Round 1 (1 selected, 1 unselected), 1 for Round 2
        with app.app_context():
            q1 = Question(
                round_number=1,
                content="Round 1 - Question A (Selected)",
                option_a="10",
                option_b="20",
                option_c="30",
                option_d="40",
                correct_option="B",
                points=10,
                is_selected=True,
            )
            q2 = Question(
                round_number=1,
                content="Round 1 - Question B (Unselected Draft)",
                option_a="True",
                option_b="False",
                option_c="Neither",
                option_d="Both",
                correct_option="A",
                points=15,
                is_selected=False,  # NOT selected
            )
            q3 = Question(
                round_number=2,
                content="Round 2 - Finals Question",
                option_a="O(N)",
                option_b="O(1)",
                option_c="O(log N)",
                option_d="O(N^2)",
                correct_option="C",
                points=25,
                is_selected=True,
            )
            db.session.add_all([q1, q2, q3])
            db.session.commit()
            q1_id, q2_id, q3_id = q1.id, q2.id, q3.id

        # 2. Register Team "CyberDoom" with two members
        res1 = self.client.post("/api/auth/register", json={
            "name": "Alice Leader",
            "email": "alice@iitdh.ac.in",
            "password": "alicepassword123",
            "phone": "9876543210",
            "teamName": "CyberDoom",
        })
        self.assertEqual(res1.status_code, 201)
        data1 = res1.get_json()
        alice_token = data1["token"]
        alice_headers = {"Authorization": f"Bearer {alice_token}"}

        # Check Alice is team leader
        self.assertTrue(data1["user"]["isLeader"])

        # Member 2 joins CyberDoom
        res2 = self.client.post("/api/auth/register", json={
            "name": "Bob Operative",
            "email": "bob@iitdh.ac.in",
            "password": "bobpassword123",
            "phone": "9876543211",
            "teamName": "CyberDoom",
        })
        self.assertEqual(res2.status_code, 201)
        bob_token = res2.get_json()["token"]
        bob_headers = {"Authorization": f"Bearer {bob_token}"}

        # Bob is not in the team until the leader accepts
        self.assertIsNone(res2.get_json()["user"]["teamName"])
        pending = self.client.get("/api/team", headers=alice_headers).get_json()["team"]["joinRequests"]
        res_accept = self.client.post(f"/api/team/requests/{pending[0]['id']}/accept", headers=alice_headers, json={})
        self.assertEqual(res_accept.status_code, 200)

        # 3. Before Round 1 activation:
        # Team attempts to fetch problems -> Must return 403 (Round locked)
        res_prob_locked = self.client.get("/api/contest/problems", headers=alice_headers)
        self.assertEqual(res_prob_locked.status_code, 403)

        # Overview reports contest locked
        res_ov_locked = self.client.get("/api/contest/overview", headers=alice_headers)
        self.assertEqual(res_ov_locked.status_code, 200)
        self.assertFalse(res_ov_locked.get_json()["isContestActive"])
        self.assertFalse(res_ov_locked.get_json()["round1Active"])

        # 4. Admin activates Round 1 via API
        admin_headers = {"Authorization": f"Bearer {self.admin_token}"}
        res_toggle_r1 = self.client.post("/api/admin/toggle_round/1", headers=admin_headers)
        self.assertEqual(res_toggle_r1.status_code, 200)
        self.assertTrue(res_toggle_r1.get_json()["round1Active"])

        # 5. Team fetches problems -> Must return ONLY selected Question 1 (NOT unselected Question 2)
        res_prob_active = self.client.get("/api/contest/problems", headers=alice_headers)
        self.assertEqual(res_prob_active.status_code, 200)
        problems = res_prob_active.get_json()
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0]["id"], q1_id)
        self.assertEqual(problems[0]["content"], "Round 1 - Question A (Selected)")

        # 6. Team starts contest session
        res_start = self.client.post("/api/contest/start", headers=alice_headers)
        self.assertEqual(res_start.status_code, 200)
        self.assertEqual(res_start.get_json()["attemptStatus"], "IN_PROGRESS")

        # 7. Team submits correct answer for Question 1
        res_submit = self.client.post("/api/contest/submit", headers=alice_headers, json={
            "questionId": q1_id,
            "chosenOption": "B",
        })
        self.assertEqual(res_submit.status_code, 200)
        sub_data = res_submit.get_json()
        self.assertTrue(sub_data["correct"])
        self.assertEqual(sub_data["pointsEarned"], 10)
        self.assertEqual(sub_data["teamScore"], 10)

        # 8. Anti-cheat: Team member triggers a tab switch
        res_switch = self.client.post("/api/contest/switch_event", headers=bob_headers, json={
            "eventType": "blur",
            "details": "Switched window to external browser",
        })
        self.assertEqual(res_switch.status_code, 200)
        self.assertEqual(res_switch.get_json()["status"], "RESTRICTED")

        # 9. Restricted attempt check: Submit is now BLOCKED with 403
        res_blocked_sub = self.client.post("/api/contest/submit", headers=alice_headers, json={
            "questionId": q1_id,
            "chosenOption": "B",
        })
        self.assertEqual(res_blocked_sub.status_code, 403)
        self.assertTrue(res_blocked_sub.get_json()["isRestricted"])

        # 10. Admin approves continuation
        res_allow = self.client.post(f"/api/admin/allow_continuation/{res2.get_json()['user']['id']}", headers=admin_headers)
        self.assertEqual(res_allow.status_code, 200)
        self.assertEqual(res_allow.get_json()["attemptStatus"], "IN_PROGRESS")

        # 11. Team Elimination test: Admin eliminates team CyberDoom
        with app.app_context():
            team = db.session.execute(db.select(Team).where(Team.name == "CyberDoom")).scalar()
            team_id = team.id

        res_elim = self.client.post(f"/api/admin/eliminate_team/{team_id}", headers=admin_headers, json={
            "reason": "Test elimination scenario"
        })
        self.assertEqual(res_elim.status_code, 200)
        self.assertTrue(res_elim.get_json()["isEliminated"])

        # Eliminated team cannot access problems or submit
        res_elim_prob = self.client.get("/api/contest/problems", headers=alice_headers)
        self.assertEqual(res_elim_prob.status_code, 403)
        self.assertTrue(res_elim_prob.get_json()["isEliminated"])

        # Overview indicates eliminated
        res_elim_ov = self.client.get("/api/contest/overview", headers=alice_headers)
        self.assertEqual(res_elim_ov.status_code, 200)
        self.assertTrue(res_elim_ov.get_json()["isEliminated"])

        # 12. Admin resets team status and selects team to advance to Round 2
        res_reset = self.client.post(f"/api/admin/reset_team_status/{team_id}", headers=admin_headers)
        self.assertEqual(res_reset.status_code, 200)
        self.assertFalse(res_reset.get_json()["isEliminated"])

        res_select = self.client.post(f"/api/admin/select_team/{team_id}", headers=admin_headers)
        self.assertEqual(res_select.status_code, 200)
        self.assertTrue(res_select.get_json()["isSelected"])

        # Admin advances team to Round 2
        with app.app_context():
            t = db.session.get(Team, team_id)
            from main import promote_team_to_round_2
            promote_team_to_round_2(t)
            db.session.commit()

        # Admin activates Round 2
        self.client.post("/api/admin/toggle_round/2", headers=admin_headers)

        # Team is now in Round 2 and fetches Round 2 selected problem
        res_r2_prob = self.client.get("/api/contest/problems", headers=alice_headers)
        self.assertEqual(res_r2_prob.status_code, 200)
        r2_probs = res_r2_prob.get_json()
        self.assertEqual(len(r2_probs), 1)
        self.assertEqual(r2_probs[0]["id"], q3_id)
        self.assertEqual(r2_probs[0]["roundNumber"], 2)

        # 13. Leave Event test:
        # Bob leaves the event
        res_leave_bob = self.client.post("/api/team/leave_event", headers=bob_headers)
        self.assertEqual(res_leave_bob.status_code, 200)

        # Alice is still member, team remains
        with app.app_context():
            u_bob = db.session.execute(db.select(User).where(User.email == "bob@iitdh.ac.in")).scalar()
            self.assertIsNone(u_bob)
            t_rem = db.session.get(Team, team_id)
            self.assertIsNotNone(t_rem)
            self.assertEqual(len(t_rem.members), 1)

        # Alice leaves event (last member) -> team is deleted safely
        res_leave_alice = self.client.post("/api/team/leave_event", headers=alice_headers)
        self.assertEqual(res_leave_alice.status_code, 200)

        with app.app_context():
            u_alice = db.session.execute(db.select(User).where(User.email == "alice@iitdh.ac.in")).scalar()
            self.assertIsNone(u_alice)
            t_deleted = db.session.get(Team, team_id)
            self.assertIsNone(t_deleted)

        print("\nAll integration test assertions passed successfully!")

if __name__ == "__main__":
    unittest.main()
