import hashlib
import hmac
import io
import os
import shutil
import sqlite3
import tempfile
import time
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from urllib.parse import quote

from werkzeug.security import generate_password_hash

from app import create_app
from app.services.max_bot import build_reply
from app.services.max_client import MaxClient
from app.services.max_init_data import validate_init_data


def _cleanup_db(path):
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(path + suffix)
        except OSError:
            pass


def _insert_user(db_path, username, password, role):
    connection = sqlite3.connect(db_path)
    try:
        connection.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (username, generate_password_hash(password), role),
        )
        connection.commit()
    finally:
        connection.close()


class ScheduleAppTestCase(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)
        os.remove(self.db_path)

        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEMO_DATA": True,
                "SECRET_KEY": "test-secret",
            }
        )
        _insert_user(self.db_path, "admin", "admin", "admin")
        _insert_user(self.db_path, "teacher", "teacher", "teacher")
        self.client = self.app.test_client()

    def tearDown(self):
        _cleanup_db(self.db_path)

    def test_teacher_schedule_lists_only_that_teachers_lessons(self):
        page = self.client.get("/teacher")
        self.assertEqual(page.status_code, 200)
        self.assertIn("teacher-select", page.get_data(as_text=True))

        teachers = self.client.get("/api/public/teachers?subdivision_id=1").get_json()
        ivanov = next(item for item in teachers if item["full_name"].startswith("Иванов"))
        petrova = next(item for item in teachers if item["full_name"].startswith("Петрова"))

        own = self.client.get(
            f"/api/public/teacher-schedule?subdivision_id=1&teacher_id={ivanov['id']}&week=1"
        ).get_json()
        self.assertEqual(own["teacher"]["id"], ivanov["id"])
        self.assertTrue(own["lessons"])
        self.assertTrue(all(item["group_name"] == "П-21" for item in own["lessons"]))
        self.assertIn("Информатика", [item["subject_name"] for item in own["lessons"]])
        self.assertNotIn("Математика", [item["subject_name"] for item in own["lessons"]])

        other = self.client.get(
            f"/api/public/teacher-schedule?subdivision_id=1&teacher_id={petrova['id']}&week=1"
        ).get_json()
        self.assertIn("Математика", [item["subject_name"] for item in other["lessons"]])
        self.assertNotIn("Информатика", [item["subject_name"] for item in other["lessons"]])

        missing = self.client.get("/api/public/teacher-schedule?subdivision_id=1&teacher_id=999&week=1")
        self.assertEqual(missing.status_code, 404)

    def test_health(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["status"], "ok")

    def test_login_page_has_no_demo_password(self):
        page = self.client.get("/admin").get_data(as_text=True)
        self.assertIn("login-form", page)
        self.assertNotIn("Демо-данные", page)
        self.assertNotIn(">admin</code>", page)

    def test_max_settings_require_admin_password(self):
        denied = self.client.get("/api/settings/max")
        self.assertEqual(denied.status_code, 401)

        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        forbidden = self.client.get("/api/settings/max")
        self.assertEqual(forbidden.status_code, 403)

        self.client.post("/api/auth/logout")
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        ok = self.client.get("/api/settings/max")
        self.assertEqual(ok.status_code, 200)
        self.assertIn("token_set", ok.get_json())

        bad = self.client.put(
            "/api/settings/max",
            json={"password": "wrong", "public_url": ""},
        )
        self.assertEqual(bad.status_code, 401)

        saved = self.client.put(
            "/api/settings/max",
            json={"password": "admin", "public_url": ""},
        )
        self.assertEqual(saved.status_code, 200, saved.get_json())
        self.assertTrue(saved.get_json()["ok"])

    def test_reset_install_removes_admin_and_opens_setup(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        bad_confirm = self.client.post(
            "/api/settings/reset-install",
            json={"password": "admin", "confirm": "no"},
        )
        self.assertEqual(bad_confirm.status_code, 400)

        reset = self.client.post(
            "/api/settings/reset-install",
            json={"password": "admin", "confirm": "сбросить"},
        )
        self.assertEqual(reset.status_code, 200, reset.get_json())
        self.assertEqual(reset.get_json()["redirect"], "/admin")

        me = self.client.get("/api/auth/me").get_json()
        self.assertFalse(me["authenticated"])
        page = self.client.get("/admin").get_data(as_text=True)
        self.assertIn("setup-form", page)
        self.assertFalse(self.client.get("/api/setup/status").get_json()["installed"])

    def test_login_admin(self):
        response = self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["role"], "admin")

    def test_teacher_cannot_create_lesson(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        response = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 1,
                "period": 1,
                "group_id": 1,
                "teacher_id": 1,
                "subject_id": 1,
            },
        )
        self.assertEqual(response.status_code, 403)

    def test_bootstrap_requires_auth(self):
        response = self.client.get("/api/bootstrap")
        self.assertEqual(response.status_code, 401)

    def test_admin_can_update_group(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.put(
            "/api/groups/1",
            json={"name": "П-21", "speciality": "Программирование", "course": 3},
        )
        self.assertEqual(response.status_code, 200)

        bootstrap = self.client.get("/api/bootstrap").get_json()
        group = next(item for item in bootstrap["groups"] if item["id"] == 1)
        self.assertEqual(group["course"], 3)
        group_one = {
            (item["teacher_id"], item["subject_id"])
            for item in bootstrap["schedule_links"]
            if item["group_id"] == 1
        }
        self.assertIn((1, 1), group_one)
        self.assertIn((1, 2), group_one)
        self.assertIn((2, 4), group_one)
        monday = next(
            item
            for item in bootstrap["schedule_slots"]
            if item["group_id"] == 1
            and item["week"] == 1
            and item["weekday"] == 1
            and item["period"] == 1
        )
        self.assertEqual(monday["teacher_id"], 1)
        self.assertEqual(monday["subject_id"], 1)

    def test_lesson_update_not_hijacked_by_reference_route(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        lessons = self.client.get("/api/lessons?week=1").get_json()
        self.assertTrue(lessons)
        lesson = lessons[0]
        response = self.client.put(
            f"/api/lessons/{lesson['id']}",
            json={
                "week": lesson["week"],
                "weekday": lesson["weekday"],
                "period": lesson["period"],
                "group_id": lesson["group_id"],
                "teacher_id": lesson["teacher_id"],
                "subject_id": lesson["subject_id"],
                "classroom_id": lesson["classroom_id"],
                "lesson_type": lesson["lesson_type"],
                "note": "тест",
            },
        )
        self.assertEqual(response.status_code, 200)

    def test_delete_group_cascades_lessons(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        before = self.client.get("/api/lessons").get_json()
        self.assertTrue(any(item["group_id"] == 1 for item in before))

        response = self.client.delete("/api/groups/1")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(response.get_json()["removed_lessons"], 1)

        after = self.client.get("/api/lessons").get_json()
        self.assertFalse(any(item["group_id"] == 1 for item in after))

    def test_create_lesson_without_subject(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 5,
                "period": 4,
                "group_id": 2,
                "teacher_id": 1,
                "subject_id": None,
                "lesson_type": "Лекция",
            },
        )
        self.assertEqual(response.status_code, 201)

        lessons = self.client.get("/api/lessons?week=1").get_json()
        created = next(item for item in lessons if item["id"] == response.get_json()["id"])
        self.assertIsNone(created["subject_id"])
        self.assertIsNone(created["subject_name"])

    def test_copy_week_overwrites_target(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        week1_before = self.client.get("/api/lessons?week=1").get_json()
        self.assertTrue(week1_before)

        response = self.client.post(
            "/api/lessons/copy-week",
            json={"source_week": 1, "target_week": 2},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload["copied"], len(week1_before))
        self.assertIn("removed", payload)

        week2 = self.client.get("/api/lessons?week=2").get_json()
        self.assertEqual(len(week2), len(week1_before))

        # Second overwrite should replace previous copies
        again = self.client.post(
            "/api/lessons/copy-week",
            json={"source_week": 1, "target_week": 2},
        )
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.get_json()["removed"], len(week1_before))
        self.assertEqual(
            len(self.client.get("/api/lessons?week=2").get_json()),
            len(week1_before),
        )

    def test_delete_classroom_unlinks_lessons(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.delete("/api/classrooms/1")
        self.assertEqual(response.status_code, 200)

        lessons = self.client.get("/api/lessons").get_json()
        self.assertFalse(any(item["classroom_id"] == 1 for item in lessons))

    def test_clear_groups_removes_lessons(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        before = self.client.get("/api/bootstrap").get_json()
        self.assertTrue(before["groups"])

        response = self.client.delete("/api/groups/all")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertGreater(payload["removed_items"], 0)

        after = self.client.get("/api/bootstrap").get_json()
        self.assertEqual(after["groups"], [])
        self.assertEqual(self.client.get("/api/lessons").get_json(), [])

    def test_import_groups_from_project_file(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        self.client.delete("/api/groups/all")

        response = self.client.post("/api/groups/import")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertGreater(payload["created"], 0)

        groups = self.client.get("/api/bootstrap").get_json()["groups"]
        self.assertTrue(any(item["name"] == "ИСП-23-1" for item in groups))

    def test_import_teachers_from_project_file(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        self.client.delete("/api/teachers/all")

        response = self.client.post("/api/teachers/import")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertGreater(payload["created"], 0)

        teachers = self.client.get("/api/bootstrap").get_json()["teachers"]
        self.assertTrue(
            any(item["full_name"] == "Астафьева Нина Александровна" for item in teachers)
        )

    def test_teacher_cannot_import(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        response = self.client.post("/api/groups/import")
        self.assertEqual(response.status_code, 403)

    def test_export_groups_csv(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.get("/api/groups/export.csv")
        self.assertEqual(response.status_code, 200)
        text = response.get_data(as_text=True)
        self.assertIn("name;speciality;course", text)
        self.assertIn("П-21", text)

    def test_import_subjects_and_classrooms_csv(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        subjects = (
            "name;short_name;color\n"
            "Черчение;ЧЕРТ;#111111\n"
        ).encode("utf-8-sig")
        classrooms = (
            "name;room_type;seats\n"
            "999;лекционная;30\n"
        ).encode("utf-8-sig")

        subject_response = self.client.post(
            "/api/subjects/import-csv",
            data={"file": (io.BytesIO(subjects), "subjects.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(subject_response.status_code, 200, subject_response.get_json())
        self.assertGreaterEqual(subject_response.get_json()["created"], 1)

        classroom_response = self.client.post(
            "/api/classrooms/import-csv",
            data={"file": (io.BytesIO(classrooms), "classrooms.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(
            classroom_response.status_code, 200, classroom_response.get_json()
        )

        bootstrap = self.client.get("/api/bootstrap").get_json()
        self.assertTrue(any(item["name"] == "Черчение" for item in bootstrap["subjects"]))
        room = next(item for item in bootstrap["classrooms"] if item["name"] == "999")
        self.assertEqual(room["room_type"], "лекционная")
        self.assertEqual(room["seats"], 30)

    def test_teacher_cannot_export_csv(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        self.assertEqual(self.client.get("/api/groups/export.csv").status_code, 403)
        self.assertEqual(self.client.post("/api/groups/import-csv").status_code, 403)

    def test_import_classrooms_from_project_file(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        self.client.delete("/api/classrooms/all")

        response = self.client.post("/api/classrooms/import")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertGreater(payload["created"], 0)

        classrooms = self.client.get("/api/bootstrap").get_json()["classrooms"]
        self.assertTrue(any(item["name"] == "110" for item in classrooms))
        room = next(item for item in classrooms if item["name"] == "110")
        self.assertIn("математик", (room["room_type"] or "").lower())

    def test_create_split_lesson(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 4,
                "group_id": 2,
                "teacher_id": 1,
                "teacher2_id": 4,
                "subject_id": 1,
                "classroom_id": 1,
                "classroom2_id": 2,
                "lesson_type": "Лабораторная",
            },
        )
        self.assertEqual(response.status_code, 201, response.get_json())

        lessons = self.client.get("/api/lessons?week=1").get_json()
        created = next(
            item for item in lessons if item["id"] == response.get_json()["id"]
        )
        self.assertEqual(created["teacher_id"], 1)
        self.assertEqual(created["teacher2_id"], 4)
        self.assertEqual(created["classroom_id"], 1)
        self.assertEqual(created["classroom2_id"], 2)
        self.assertTrue(created["teacher2_name"])
        self.assertTrue(created["classroom2_name"])

    def test_split_lesson_rejects_same_teacher(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        response = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 3,
                "group_id": 2,
                "teacher_id": 1,
                "teacher2_id": 1,
                "subject_id": 1,
                "lesson_type": "Практика",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("разных", response.get_json()["error"].lower())

    def test_teacher2_conflict(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        # Teacher 4 already busy as primary in one slot
        first = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 2,
                "group_id": 2,
                "teacher_id": 4,
                "subject_id": 1,
                "lesson_type": "Лекция",
            },
        )
        self.assertEqual(first.status_code, 201, first.get_json())

        # Another group tries to use teacher 4 as subgroup teacher in same slot
        conflict = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 2,
                "group_id": 3,
                "teacher_id": 1,
                "teacher2_id": 4,
                "subject_id": 1,
                "lesson_type": "Лабораторная",
            },
        )
        self.assertEqual(conflict.status_code, 409)
        self.assertTrue(conflict.get_json()["error"].startswith("Конфликт:"))

    def test_force_allows_teacher_conflict(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        first = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 3,
                "group_id": 2,
                "teacher_id": 1,
                "subject_id": 1,
                "lesson_type": "Лекция",
            },
        )
        self.assertEqual(first.status_code, 201, first.get_json())

        forced = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 3,
                "group_id": 3,
                "teacher_id": 1,
                "subject_id": 1,
                "lesson_type": "Практика",
                "force": True,
            },
        )
        self.assertEqual(forced.status_code, 201, forced.get_json())

    def test_copy_week_preserves_teacher2(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )
        created = self.client.post(
            "/api/lessons",
            json={
                "week": 1,
                "weekday": 6,
                "period": 1,
                "group_id": 2,
                "teacher_id": 1,
                "teacher2_id": 4,
                "subject_id": 1,
                "classroom_id": 1,
                "classroom2_id": 3,
                "lesson_type": "Лабораторная",
            },
        )
        self.assertEqual(created.status_code, 201, created.get_json())

        response = self.client.post(
            "/api/lessons/copy-week",
            json={"source_week": 1, "target_week": 2},
        )
        self.assertEqual(response.status_code, 200)

        week2 = self.client.get("/api/lessons?week=2").get_json()
        match = next(
            item
            for item in week2
            if item["weekday"] == 6
            and item["period"] == 1
            and item["group_id"] == 2
        )
        self.assertEqual(match["teacher2_id"], 4)
        self.assertEqual(match["classroom2_id"], 3)

    def _login_admin(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )

    def test_admin_page_has_drafts_entry(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("Черновики", html)
        self.assertIn('data-view="drafts"', html)
        self.assertIn("Учётные записи", html)
        self.assertIn("subdivision-select", html)

    def test_teacher_cannot_use_drafts(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        response = self.client.get("/api/drafts")
        self.assertEqual(response.status_code, 403)
        response = self.client.post(
            "/api/drafts",
            json={"name": "Скрытый", "source": "empty"},
        )
        self.assertEqual(response.status_code, 403)

    def test_draft_copy_stays_off_the_live_schedule(self):
        self._login_admin()
        live_before = self.client.get("/api/lessons").get_json()
        public_before = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=1").get_json()

        created = self.client.post(
            "/api/drafts",
            json={"name": "Следующий семестр", "source": "current"},
        )
        self.assertEqual(created.status_code, 201)
        draft = created.get_json()
        self.assertEqual(draft["lesson_count"], len(live_before))

        draft_lessons = self.client.get(f"/api/drafts/{draft['id']}/lessons").get_json()
        self.assertEqual(len(draft_lessons), len(live_before))
        sample = draft_lessons[0]
        updated = self.client.put(
            f"/api/drafts/{draft['id']}/lessons/{sample['id']}",
            json={
                "week": sample["week"],
                "weekday": sample["weekday"],
                "period": sample["period"],
                "group_id": sample["group_id"],
                "teacher_id": sample["teacher_id"],
                "subject_id": sample["subject_id"],
                "classroom_id": sample["classroom_id"],
                "lesson_type": sample["lesson_type"],
                "note": "только черновик",
            },
        )
        self.assertEqual(updated.status_code, 200)

        live_after = self.client.get("/api/lessons").get_json()
        self.assertEqual(len(live_after), len(live_before))
        self.assertFalse(any(item["note"] == "только черновик" for item in live_after))
        public_after = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=1").get_json()
        self.assertEqual(public_after["lessons"], public_before["lessons"])

    def test_draft_conflicts_do_not_see_the_live_board(self):
        self._login_admin()
        created = self.client.post(
            "/api/drafts",
            json={"name": "Пустой", "source": "empty"},
        )
        self.assertEqual(created.status_code, 201)
        draft_id = created.get_json()["id"]
        payload = {
            "week": 1,
            "weekday": 1,
            "period": 1,
            "group_id": 1,
            "teacher_id": 1,
            "subject_id": 1,
            "classroom_id": 1,
            "lesson_type": "Лекция",
        }
        first = self.client.post(f"/api/drafts/{draft_id}/lessons", json=payload)
        self.assertEqual(first.status_code, 201)
        second = self.client.post(f"/api/drafts/{draft_id}/lessons", json=payload)
        self.assertEqual(second.status_code, 409)
        self.assertIn("Конфликт", second.get_json()["error"])

        live = self.client.get("/api/lessons?week=1").get_json()
        self.assertEqual(
            sum(1 for item in live if item["group_id"] == 1 and item["period"] == 1 and item["weekday"] == 1),
            1,
        )

    def test_publish_replaces_live_schedule_and_keeps_the_draft(self):
        self._login_admin()
        created = self.client.post(
            "/api/drafts",
            json={"name": "Замена", "source": "empty"},
        )
        draft_id = created.get_json()["id"]
        self.client.post(
            f"/api/drafts/{draft_id}/lessons",
            json={
                "week": 2,
                "weekday": 3,
                "period": 2,
                "group_id": 2,
                "teacher_id": 3,
                "subject_id": 3,
                "lesson_type": "Практика",
                "note": "из черновика",
            },
        )
        published = self.client.post(f"/api/drafts/{draft_id}/publish")
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.get_json()["lessons"], 1)

        live = self.client.get("/api/lessons").get_json()
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0]["note"], "из черновика")
        self.assertEqual(live[0]["group_id"], 2)

        public = self.client.get("/api/public/schedule?subdivision_id=1&group_id=2&week=2").get_json()
        self.assertEqual(len(public["lessons"]), 1)
        self.assertEqual(public["lessons"][0]["note"], "из черновика")
        untouched = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=1").get_json()
        self.assertEqual(untouched["lessons"], [])

        drafts = self.client.get("/api/drafts").get_json()
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["lesson_count"], 1)

    def test_delete_draft_keeps_live_schedule(self):
        self._login_admin()
        before = len(self.client.get("/api/lessons").get_json())
        created = self.client.post(
            "/api/drafts",
            json={"name": "Временный", "source": "current"},
        )
        draft_id = created.get_json()["id"]
        removed = self.client.delete(f"/api/drafts/{draft_id}")
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.client.get("/api/drafts").get_json(), [])
        self.assertEqual(len(self.client.get("/api/lessons").get_json()), before)

    def test_rename_draft(self):
        self._login_admin()
        created = self.client.post(
            "/api/drafts",
            json={"name": "Старое", "source": "empty"},
        )
        draft_id = created.get_json()["id"]
        renamed = self.client.put(
            f"/api/drafts/{draft_id}",
            json={"name": "Новое имя"},
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.get_json()["name"], "Новое имя")

    def test_week1_monday_is_a_monday_and_weeks_alternate(self):
        from app.services.calendar import academic_week

        anchor = date(2026, 11, 30)
        self.assertEqual(academic_week(date(2026, 12, 3), anchor), 1)
        self.assertEqual(academic_week(date(2026, 12, 6), anchor), 1)
        self.assertEqual(academic_week(date(2026, 12, 7), anchor), 2)
        self.assertEqual(academic_week(date(2026, 11, 23), anchor), 2)
        self.assertIsNone(academic_week(date(2026, 12, 3), None))

        self._login_admin()
        rejected = self.client.put(
            "/api/subdivisions/1",
            json={"week1_monday": "2026-12-02"},
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.get_json()["error"], "Укажите понедельник.")

        saved = self.client.put(
            "/api/subdivisions/1",
            json={"week1_monday": "2026-11-30"},
        )
        self.assertEqual(saved.status_code, 200, saved.get_json())
        listed = self.client.get("/api/subdivisions").get_json()
        own = next(item for item in listed if item["id"] == 1)
        self.assertEqual(own["week1_monday"], "2026-11-30")

        with patch("app.services.calendar.school_today", return_value=date(2026, 12, 3)):
            thursday = self.client.get("/api/public/calendar?subdivision_id=1")
        self.assertEqual(thursday.status_code, 200, thursday.get_json())
        self.assertEqual(thursday.get_json()["weekday"], 4)
        self.assertEqual(thursday.get_json()["weekday_label"], "Четверг")
        self.assertEqual(thursday.get_json()["date_label"], "3 декабря")
        self.assertEqual(thursday.get_json()["week"], 1)

        with patch("app.services.calendar.school_today", return_value=date(2026, 12, 6)):
            sunday = self.client.get("/api/public/calendar?subdivision_id=1").get_json()
        self.assertEqual(sunday["weekday"], 7)
        self.assertEqual(sunday["week"], 1)

        with patch("app.services.calendar.school_today", return_value=date(2026, 12, 7)):
            next_week = self.client.get("/api/public/calendar?subdivision_id=1").get_json()
        self.assertEqual(next_week["week"], 2)

        with patch("app.services.calendar.school_today", return_value=date(2026, 11, 23)):
            before = self.client.get("/api/public/calendar?subdivision_id=1").get_json()
        self.assertEqual(before["week"], 2)

        cleared = self.client.put("/api/subdivisions/1", json={"week1_monday": ""})
        self.assertEqual(cleared.status_code, 200, cleared.get_json())
        with patch("app.services.calendar.school_today", return_value=date(2026, 12, 3)):
            empty = self.client.get("/api/public/calendar?subdivision_id=1").get_json()
        self.assertIsNone(empty["week"])
        self.assertEqual(empty["weekday_label"], "Четверг")

        page = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="today-banner"', page)
        teacher = self.client.get("/teacher").get_data(as_text=True)
        self.assertIn('id="today-banner"', teacher)


def _sign_init_data(token, pairs):
    launch = "\n".join(f"{key}={value}" for key, value in sorted(pairs))
    secret = hmac.new(b"WebAppData", token.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(secret, launch.encode("utf-8"), hashlib.sha256).hexdigest()


def _init_data(token, pairs):
    signed = _sign_init_data(token, pairs)
    encoded = "&".join(f"{key}={quote(value, safe='')}" for key, value in pairs)
    return f"{encoded}&hash={signed}"


class MaxIntegrationTestCase(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)
        os.remove(self.db_path)
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEMO_DATA": True,
                "SECRET_KEY": "test-secret",
                "MAX_BOT_TOKEN": "test-token",
                "MAX_WEBHOOK_SECRET": "test-secret",
                "MAX_WEBHOOK_URL": "",
                "MAX_MINIAPP_URL": "https://example.com",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        _cleanup_db(self.db_path)

    def _pairs(self, auth_date=None, start_param="g_1"):
        if auth_date is None:
            auth_date = str(int(time.time()))
        return [
            ("auth_date", auth_date),
            ("query_id", "abc"),
            ("start_param", start_param),
            ("user", '{"id":7,"first_name":"Max"}'),
        ]

    def _cyrillic_pairs(self, auth_date=None, start_param="g_1"):
        if auth_date is None:
            auth_date = str(int(time.time()))
        user = (
            '{"id":7,"first_name":"Иван",'
            '"photo_url":"https://cdn.example/a%20b.jpg"}'
        )
        return [
            ("auth_date", auth_date),
            ("query_id", "abc"),
            ("start_param", start_param),
            ("user", user),
        ]

    def test_init_data_accepts_valid_signature(self):
        raw = _init_data("test-token", self._pairs())
        parsed = validate_init_data(raw, "test-token")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["start_param"], "g_1")
        self.assertIn("Max", parsed["user"])

    def test_init_data_accepts_cyrillic_user(self):
        raw = _init_data("test-token", self._cyrillic_pairs())
        with self.assertNoLogs("app.services.max_init_data", level="WARNING"):
            parsed = validate_init_data(raw, "test-token")
        self.assertEqual(parsed["start_param"], "g_1")
        self.assertIn("Иван", parsed["user"])
        self.assertIn("a%20b.jpg", parsed["user"])

    def test_init_data_accepts_web_app_data_fragment(self):
        raw = _init_data("test-token", self._cyrillic_pairs())
        encoded = quote(raw, safe="")
        official = f"https://web.max.ru/#WebAppData={encoded}&WebAppPlatform=web"
        partial = "WebAppData=" + raw.replace("&", "%26").replace("=", "%3D")
        for fragment in (official, partial):
            parsed = validate_init_data(fragment, "test-token")
            self.assertIsNotNone(parsed, fragment[:40])
            self.assertIn("Иван", parsed["user"])
            self.assertIn("a%20b.jpg", parsed["user"])

    def test_init_data_rejects_tampered_hash(self):
        raw = _init_data("test-token", self._cyrillic_pairs()) + "ff"
        with self.assertLogs("app.services.max_init_data", level="WARNING") as captured:
            self.assertIsNone(validate_init_data(raw, "test-token"))
        text = "\n".join(captured.output)
        self.assertIn("подпись не сошлась", text)
        self.assertNotIn("test-token", text)
        self.assertNotIn("Иван", text)
        self.assertNotIn("a%20b.jpg", text)
        self.assertNotIn(raw.split("hash=", 1)[1], text)

    def test_init_data_rejects_missing_hash(self):
        raw = _init_data("test-token", self._pairs()).split("&hash=", 1)[0]
        with self.assertLogs("app.services.max_init_data", level="WARNING") as captured:
            self.assertIsNone(validate_init_data(raw, "test-token"))
        self.assertIn("нет hash", "\n".join(captured.output))

    def test_init_data_rejects_duplicate_key(self):
        raw = "query_id=other&" + _init_data("test-token", self._pairs())
        with self.assertLogs("app.services.max_init_data", level="WARNING") as captured:
            self.assertIsNone(validate_init_data(raw, "test-token"))
        self.assertIn("повтор ключа", "\n".join(captured.output))

    def test_init_data_rejects_expired_auth_date(self):
        auth_date = int(time.time()) - 7200
        raw = _init_data("test-token", self._pairs(auth_date=str(auth_date)))
        fragment = "WebAppData=" + raw.replace("&", "%26").replace("=", "%3D")
        with self.assertLogs("app.services.max_init_data", level="WARNING") as captured:
            self.assertIsNone(validate_init_data(raw, "test-token", now=auth_date + 7200))
            self.assertIsNone(
                validate_init_data(fragment, "test-token", now=auth_date + 7200)
            )
        text = "\n".join(captured.output)
        self.assertIn("auth_date старше 3600 секунд", text)
        self.assertIn("age_seconds=7200", text)
        self.assertNotIn("test-token", text)

    def test_session_endpoint_accepts_signed_launch(self):
        raw = _init_data("test-token", self._pairs(start_param="g_12"))
        response = self.client.post("/api/public/max/session", json={"init_data": raw})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.get_json()["start_param"], "g_12")

    def test_session_endpoint_rejects_bad_signature(self):
        response = self.client.post(
            "/api/public/max/session",
            json={"init_data": "auth_date=1&hash=deadbeef"},
        )
        self.assertEqual(response.status_code, 401)

    def test_webhook_rejects_missing_secret(self):
        response = self.client.post(
            "/max/webhook",
            json={"update_type": "dialog_muted"},
        )
        self.assertEqual(response.status_code, 403)

    def test_webhook_accepts_secret_without_calling_max(self):
        from app.routes import max_webhook

        def fail_init(*_args, **_kwargs):
            raise AssertionError("MAX client must not be created")

        original = max_webhook.MaxClient
        max_webhook.MaxClient = fail_init
        try:
            response = self.client.post(
                "/max/webhook",
                json={"update_type": "dialog_muted"},
                headers={"X-Max-Bot-Api-Secret": "test-secret"},
            )
        finally:
            max_webhook.MaxClient = original

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["ok"])

    def test_build_reply_opens_miniapp(self):
        reply = build_reply(
            {
                "update_type": "bot_started",
                "chat_id": 5,
                "user": {"user_id": 9, "name": "Студент"},
            },
            "https://example.com",
            "nsmkraspi_bot",
            4242,
        )
        self.assertEqual(reply["user_id"], 9)
        button = reply["attachments"][0]["payload"]["buttons"][0][0]
        self.assertEqual(button["type"], "open_app")
        self.assertEqual(button["text"], "Открыть расписание")
        self.assertEqual(button["web_app"], "nsmkraspi_bot")
        self.assertEqual(button["contact_id"], 4242)

        linked = build_reply(
            {
                "update_type": "bot_started",
                "chat_id": 5,
                "user": {"user_id": 9},
            },
            "https://max.ru/nsmkraspi_bot",
            "other_bot",
        )
        self.assertEqual(
            linked["attachments"][0]["payload"]["buttons"][0][0]["web_app"],
            "https://max.ru/nsmkraspi_bot",
        )

        ignored = build_reply(
            {
                "update_type": "message_created",
                "message": {
                    "sender": {"user_id": 9},
                    "body": {"text": "привет"},
                },
            },
            "",
            "nsmkraspi_bot",
        )
        self.assertIsNone(ignored)

        asked = build_reply(
            {
                "update_type": "message_created",
                "message": {
                    "sender": {"user_id": 9},
                    "body": {"text": "/start"},
                },
            },
            "",
            "nsmkraspi_bot",
        )
        button = asked["attachments"][0]["payload"]["buttons"][0][0]
        self.assertEqual(button["web_app"], "nsmkraspi_bot")

    def test_max_bot_me_when_token_configured(self):
        from app.config import Config

        token = os.getenv("MAX_BOT_TOKEN", "").strip() or Config.MAX_BOT_TOKEN
        if not token or token == "test-token":
            self.skipTest("MAX_BOT_TOKEN is not set")
        me = MaxClient(token, Config.MAX_API_BASE).get_me()
        self.assertTrue(me.get("is_bot"))
        self.assertIn("user_id", me)


class SetupTestCase(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)
        os.remove(self.db_path)
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEMO_DATA": False,
                "SECRET_KEY": "test-secret",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        _cleanup_db(self.db_path)

    def test_fresh_database_has_no_demo_content(self):
        connection = sqlite3.connect(self.db_path)
        try:
            groups = connection.execute("SELECT COUNT(*) FROM groups_ref").fetchone()[0]
            users = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(groups, 0)
        self.assertEqual(users, 0)

    def test_home_is_the_setup_page(self):
        response = self.client.get("/admin")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("setup-form", page)
        self.assertNotIn("пароль <code>admin</code>", page)
        status = self.client.get("/api/setup/status")
        self.assertFalse(status.get_json()["installed"])

    def test_setup_creates_admin_and_then_locks(self):
        response = self.client.post(
            "/api/setup",
            json={
                "username": "director",
                "password": "correct-horse",
                "password_confirm": "correct-horse",
            },
        )
        self.assertEqual(response.status_code, 200, response.get_json())
        me = self.client.get("/api/auth/me").get_json()
        self.assertTrue(me["authenticated"])
        self.assertEqual(me["username"], "director")
        self.assertEqual(me["role"], "admin")

        again = self.client.post(
            "/api/setup",
            json={
                "username": "other",
                "password": "correct-horse",
                "password_confirm": "correct-horse",
            },
        )
        self.assertEqual(again.status_code, 409)
        page = self.client.get("/admin").get_data(as_text=True)
        self.assertNotIn("setup-form", page)

    def test_setup_rejects_a_short_or_mismatched_password(self):
        short = self.client.post(
            "/api/setup",
            json={
                "username": "director",
                "password": "short",
                "password_confirm": "short",
            },
        )
        self.assertEqual(short.status_code, 400)
        mismatch = self.client.post(
            "/api/setup",
            json={
                "username": "director",
                "password": "correct-horse",
                "password_confirm": "other-horse",
            },
        )
        self.assertEqual(mismatch.status_code, 400)
        self.assertFalse(self.client.get("/api/setup/status").get_json()["installed"])

    def test_known_default_accounts_are_removed(self):
        _insert_user(self.db_path, "admin", "admin", "admin")
        _insert_user(self.db_path, "teacher", "teacher", "teacher")
        _insert_user(self.db_path, "registrar", "registrar-pass", "admin")
        connection = sqlite3.connect(self.db_path)
        connection.execute(
            "INSERT INTO lessons (subdivision_id, group_id, teacher_id, weekday, period, week) "
            "VALUES (1, 1, 1, 1, 1, 1)"
        )
        connection.commit()
        lessons_before = connection.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        connection.close()

        app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEMO_DATA": False,
                "SECRET_KEY": "test-secret",
            }
        )
        client = app.test_client()
        self.assertEqual(
            client.post(
                "/api/auth/login",
                json={"username": "admin", "password": "admin"},
            ).status_code,
            401,
        )
        self.assertEqual(
            client.post(
                "/api/auth/login",
                json={"username": "teacher", "password": "teacher"},
            ).status_code,
            401,
        )
        kept = client.post(
            "/api/auth/login",
            json={"username": "registrar", "password": "registrar-pass"},
        )
        self.assertEqual(kept.status_code, 200)

        connection = sqlite3.connect(self.db_path)
        lessons_after = connection.execute("SELECT COUNT(*) FROM lessons").fetchone()[0]
        connection.close()
        self.assertEqual(lessons_after, lessons_before)

    def test_secret_key_is_created_beside_the_database(self):
        directory = tempfile.mkdtemp()
        db_path = os.path.join(directory, "schedule.db")
        try:
            first = create_app(
                {
                    "TESTING": True,
                    "DATABASE": db_path,
                    "SECRET_KEY": "",
                    "SEED_DEMO_DATA": False,
                }
            )
            key = first.config["SECRET_KEY"]
            self.assertGreaterEqual(len(key), 32)
            self.assertNotEqual(key, "dev-secret-change-me")
            second = create_app(
                {
                    "TESTING": True,
                    "DATABASE": db_path,
                    "SECRET_KEY": "",
                    "SEED_DEMO_DATA": False,
                }
            )
            self.assertEqual(second.config["SECRET_KEY"], key)
            self.assertTrue(os.path.isfile(os.path.join(directory, "secret_key")))
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class SubstitutionTestCase(unittest.TestCase):
    def setUp(self):
        self.db_fd, self.db_path = tempfile.mkstemp(suffix=".db")
        os.close(self.db_fd)
        os.remove(self.db_path)
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "SEED_DEMO_DATA": True,
                "SECRET_KEY": "test-secret",
                "MAX_BOT_TOKEN": "",
            }
        )
        _insert_user(self.db_path, "admin", "admin", "admin")
        _insert_user(self.db_path, "teacher", "teacher", "teacher")
        self.client = self.app.test_client()

    def tearDown(self):
        _cleanup_db(self.db_path)

    def _login_admin(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin"},
        )

    def _dates(self):
        from app.services.substitution_service import _school_span, school_today

        today = school_today()
        span = _school_span(today)
        if span is None:
            upcoming = today + timedelta(days=5)
            past = today - timedelta(days=3)
            return None, upcoming, past
        this_day = span[0] + timedelta(days=4)
        return this_day, this_day + timedelta(days=7), this_day - timedelta(days=7)

    def _row(self, subject="литература"):
        return {
            "group_id": 1,
            "periods": "1,2",
            "new_subject": subject,
            "new_room": "407",
            "new_teacher": "МемишеваГП",
            "old_subject": "биология",
            "absent_teacher": "БабушкинаТП",
        }

    def _create(self, day, subject="литература"):
        response = self.client.post(
            "/api/substitutions",
            json={"sheet_date": day.isoformat(), "week": 2, "rows": [self._row(subject)]},
        )
        self.assertEqual(response.status_code, 201, response.get_json())
        return response.get_json()

    def test_draft_is_hidden_and_publish_is_only_for_this_school_week(self):
        self._login_admin()
        this_day, next_day, past_day = self._dates()
        before = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=2").get_json()

        if this_day is not None:
            draft = self._create(this_day, "черновик")
            hidden = self.client.get(f"/changes/{draft['id']}")
            self.assertEqual(hidden.status_code, 404)
            still = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=2").get_json()
            self.assertEqual(still["lessons"], before["lessons"])
            self.assertEqual(still["substitutions"], [])

            published = self.client.post(f"/api/substitutions/{draft['id']}/publish")
            self.assertEqual(published.status_code, 200, published.get_json())
            self.assertFalse(published.get_json()["notify"]["sent"])

            locked = self.client.put(
                f"/api/substitutions/{draft['id']}",
                json={"sheet_date": this_day.isoformat(), "week": 2, "rows": [self._row()]},
            )
            self.assertEqual(locked.status_code, 400)

        upcoming = self._create(next_day, "потом")
        self.client.post(f"/api/substitutions/{upcoming['id']}/publish")
        old = self._create(past_day, "прошло")
        self.client.post(f"/api/substitutions/{old['id']}/publish")

        view = self.client.get("/api/public/schedule?subdivision_id=1&group_id=1&week=2").get_json()
        self.assertEqual(view["lessons"], before["lessons"])
        current_dates = [item["sheet_date"] for item in view["substitutions"]]
        self.assertEqual(view["upcoming_substitutions"], [])
        self.assertNotIn(past_day.isoformat(), current_dates)
        from app.services.substitution_service import school_today

        today = school_today()
        if this_day is not None and this_day >= today:
            self.assertIn(this_day.isoformat(), current_dates)
            self.assertNotIn(next_day.isoformat(), current_dates)
            shown = next(item for item in view["substitutions"] if item["sheet_date"] == this_day.isoformat())
            self.assertTrue(shown["applies"])
            page = self.client.get(f"/changes/{shown['id']}")
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn("черновик (ауд.407)", html)
            self.assertIn("МемишеваГП", html)
            self.assertIn("обычное расписание", html)
        elif this_day is not None:
            self.assertNotIn(this_day.isoformat(), current_dates)
            self.assertIn(next_day.isoformat(), current_dates)
        else:
            self.assertIn(next_day.isoformat(), current_dates)

        other = self.client.get("/api/public/schedule?subdivision_id=1&group_id=2&week=2").get_json()
        self.assertEqual(other["substitutions"], [])
        self.assertEqual(other["upcoming_substitutions"], [])

    def test_substitution_shows_ahead_and_leaves_the_next_day(self):
        from datetime import date

        from app.services.substitution_service import substitutions_for_group

        self._login_admin()
        past = self._create(date(2026, 10, 23), "вчера")
        tomorrow = self._create(date(2026, 10, 27), "завтра")
        later_same_day = self._create(date(2026, 11, 6), "потом")
        nearer_friday = self._create(date(2026, 10, 30), "пятница")
        self.client.post(f"/api/substitutions/{past['id']}/publish")
        self.client.post(f"/api/substitutions/{tomorrow['id']}/publish")
        self.client.post(f"/api/substitutions/{later_same_day['id']}/publish")
        self.client.post(f"/api/substitutions/{nearer_friday['id']}/publish")

        with self.app.app_context():
            today = substitutions_for_group(
                1, "П-21", today=date(2026, 10, 26), subdivision_id=1
            )
            after = substitutions_for_group(
                1, "П-21", today=date(2026, 10, 28), subdivision_id=1
            )
        today_dates = [item["sheet_date"] for item in today["current"]]
        self.assertEqual(today["upcoming"], [])
        self.assertIn("2026-10-27", today_dates)
        self.assertIn("2026-10-30", today_dates)
        self.assertNotIn("2026-10-23", today_dates)
        self.assertNotIn("2026-11-06", today_dates)
        self.assertTrue(all(item["applies"] for item in today["current"]))
        self.assertNotIn("2026-10-27", [item["sheet_date"] for item in after["current"]])

    def test_teacher_schedule_shows_replacement_and_hides_absent_lesson(self):
        from datetime import date

        self._login_admin()
        from app.services.substitution_service import school_today

        today = school_today()
        monday = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
        sheet = self._create(monday, "замена у Петровой")
        self.client.put(
            f"/api/substitutions/{sheet['id']}",
            json={
                "sheet_date": monday.isoformat(),
                "week": 1,
                "rows": [
                    {
                        "group_id": 1,
                        "periods": "1",
                        "new_subject": "замена у Петровой",
                        "new_teacher": "Петрова Анна Ивановна",
                        "old_subject": "Информатика",
                        "absent_teacher": "Иванов Сергей Владимирович",
                    }
                ],
            },
        )
        self.client.post(f"/api/substitutions/{sheet['id']}/publish")

        ivanov = self.client.get("/api/public/teacher-schedule?subdivision_id=1&teacher_id=1&week=1").get_json()
        petrova = self.client.get("/api/public/teacher-schedule?subdivision_id=1&teacher_id=2&week=1").get_json()
        self.assertTrue(ivanov["substitutions"])
        self.assertTrue(ivanov["substitutions"][0]["rows"][0]["for_absent"])
        self.assertFalse(ivanov["substitutions"][0]["rows"][0]["for_new"])
        self.assertTrue(petrova["substitutions"][0]["rows"][0]["for_new"])
        self.assertEqual(petrova["substitutions"][0]["rows"][0]["group_name"], "П-21")

    def test_teacher_cannot_edit_substitutions(self):
        self.client.post(
            "/api/auth/login",
            json={"username": "teacher", "password": "teacher"},
        )
        response = self.client.post(
            "/api/substitutions",
            json={"sheet_date": "2026-10-23", "week": 2, "rows": []},
        )
        self.assertEqual(response.status_code, 403)
        page = self.client.get("/admin/changes")
        self.assertEqual(page.status_code, 302)

    def test_notice_uses_link_and_stays_within_max_limit(self):
        from app.services.max_bot import build_chat_id_reply
        from app.services.substitution_service import build_notice_messages

        rows = [
            {
                "group_name": f"группа-{index}",
                "periods": [1, 2],
                "periods_label": "1,2",
                "new_subject_label": "очень длинный предмет " * 8,
                "new_teacher": "МемишеваГП",
                "old_subject": "биология",
                "absent_teacher": "БабушкинаТП",
                "cancelled": False,
            }
            for index in range(30)
        ]
        messages, attachments = build_notice_messages(
            {
                "id": 7,
                "date_label": "23.10.2026",
                "week": 2,
                "weekday_label": "пятница",
                "rows": rows,
            },
            "https://nsmk.example",
        )
        self.assertGreater(len(messages), 1)
        for text in messages:
            self.assertLessEqual(len(text), 4000)
        self.assertIn("[Открыть таблицу](https://nsmk.example/changes/7)", messages[0])
        button = attachments[0]["payload"]["buttons"][0][0]
        self.assertEqual(button["type"], "link")
        self.assertEqual(button["url"], "https://nsmk.example/changes/7")

        reply = build_chat_id_reply(
            {
                "update_type": "message_created",
                "message": {
                    "sender": {"user_id": 5, "is_bot": False},
                    "body": {"text": "/chatid"},
                    "recipient": {"chat_id": 99, "user_id": 5},
                },
            }
        )
        self.assertIn("99", reply["text"])

    def test_publish_sends_max_message_to_saved_chat(self):
        self._login_admin()
        _, next_day, _ = self._dates()
        sheet = self._create(next_day)
        saved = self.client.put(
            "/api/substitutions/notify-chat",
            json={"chat_id": "4242"},
        )
        self.assertEqual(saved.status_code, 200, saved.get_json())
        connection = sqlite3.connect(self.db_path)
        connection.execute(
            "INSERT INTO app_settings (key, value) VALUES ('public_url', 'https://nsmk.example')"
        )
        connection.commit()
        connection.close()
        self.app.config["MAX_BOT_TOKEN"] = "test-token"
        sent = []

        class FakeClient:
            def __init__(self, token, base_url):
                self.token = token

            def send_message(self, **kwargs):
                sent.append(kwargs)
                return {}

        with patch("app.services.substitution_service.MaxClient", FakeClient):
            response = self.client.post(f"/api/substitutions/{sheet['id']}/publish")
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertTrue(response.get_json()["notify"]["sent"])
        self.assertEqual(sent[0]["chat_id"], 4242)
        self.assertEqual(sent[0]["text_format"], "markdown")
        self.assertIn("литература", sent[0]["text"])
        self.assertIn("https://nsmk.example/changes/", sent[0]["text"])

    def test_public_schedule_requires_subdivision(self):
        missing = self.client.get("/api/public/groups")
        self.assertEqual(missing.status_code, 400)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("subdivision-select", page)
        teacher = self.client.get("/teacher").get_data(as_text=True)
        self.assertIn("subdivision-select", teacher)

    def test_editor_cannot_open_another_subdivision(self):
        self._login_admin()
        created = self.client.post(
            "/api/subdivisions",
            json={"name": "Искитимский филиал"},
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        other_id = created.get_json()["id"]
        editor = self.client.post(
            "/api/editors",
            json={
                "username": "iskitim",
                "password": "secret-12",
                "subdivision_ids": [other_id],
            },
        )
        self.assertEqual(editor.status_code, 201, editor.get_json())
        blocked = self.client.delete("/api/subdivisions/1")
        self.assertEqual(blocked.status_code, 409)

        self.client.post("/api/auth/logout")
        login = self.client.post(
            "/api/auth/login",
            json={"username": "iskitim", "password": "secret-12"},
        )
        self.assertEqual(login.status_code, 200, login.get_json())
        self.assertEqual(login.get_json()["subdivision_id"], other_id)
        self.assertEqual(self.client.get("/api/bootstrap").get_json()["groups"], [])
        denied = self.client.post(
            "/api/session/subdivision",
            json={"subdivision_id": 1},
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.get("/api/settings/max").status_code, 403)

    def test_publish_draft_does_not_wipe_another_subdivision(self):
        self._login_admin()
        own_lessons = self.client.get("/api/lessons").get_json()
        self.assertTrue(own_lessons)
        created = self.client.post(
            "/api/subdivisions",
            json={"name": "Новосибирский филиал"},
        )
        other_id = created.get_json()["id"]
        switched = self.client.post(
            "/api/session/subdivision",
            json={"subdivision_id": other_id},
        )
        self.assertEqual(switched.status_code, 200, switched.get_json())
        draft = self.client.post(
            "/api/drafts",
            json={"name": "Пусто", "source": "empty"},
        )
        self.assertEqual(draft.status_code, 201, draft.get_json())
        published = self.client.post(f"/api/drafts/{draft.get_json()['id']}/publish")
        self.assertEqual(published.status_code, 200, published.get_json())
        self.assertEqual(self.client.get("/api/lessons").get_json(), [])

        back = self.client.post("/api/session/subdivision", json={"subdivision_id": 1})
        self.assertEqual(back.status_code, 200)
        restored = self.client.get("/api/lessons").get_json()
        self.assertEqual(len(restored), len(own_lessons))

    def test_bot_remembers_subdivision_choice(self):
        from app.services.max_bot import build_callback_reply, remembered_subdivision

        reply = build_callback_reply(
            {
                "update_type": "message_callback",
                "callback": {
                    "callback_id": "cb-1",
                    "payload": "sub:1",
                    "user": {"user_id": 77},
                },
            },
            self.app,
            "",
            "nsmkraspi_bot",
            4242,
        )
        self.assertEqual(reply["callback_id"], "cb-1")
        self.assertIn("НСМК", reply["text"])
        self.assertEqual(
            reply["attachments"][0]["payload"]["buttons"][0][0]["payload"],
            "s_1",
        )
        self.assertEqual(remembered_subdivision(self.app, 77)["name"], "НСМК")

        opened = build_reply(
            {
                "update_type": "bot_started",
                "chat_id": 5,
                "user": {"user_id": 77},
            },
            "https://example.com",
            "nsmkraspi_bot",
            4242,
            subdivision=remembered_subdivision(self.app, 77),
        )
        self.assertEqual(
            opened["attachments"][0]["payload"]["buttons"][1][0]["payload"],
            "sub:pick",
        )


if __name__ == "__main__":
    unittest.main()
