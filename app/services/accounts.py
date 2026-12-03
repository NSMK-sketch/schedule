"""Subdivisions and the editor accounts that work inside them."""

import re

from werkzeug.security import generate_password_hash

from app.database import get_db
from app.services.calendar import parse_week1_monday


_USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,32}$")


def list_subdivisions():
    rows = get_db().execute(
        """
        SELECT
            subdivisions.id,
            subdivisions.name,
            subdivisions.notify_chat_id,
            subdivisions.week1_monday,
            (
                SELECT COUNT(*)
                FROM user_subdivisions
                WHERE user_subdivisions.subdivision_id = subdivisions.id
            ) AS editor_count
        FROM subdivisions
        ORDER BY subdivisions.name, subdivisions.id
        """
    ).fetchall()
    return [
        {
            "id": row["id"],
            "name": row["name"],
            "notify_chat_id": row["notify_chat_id"] or "",
            "week1_monday": row["week1_monday"] or "",
            "editor_count": row["editor_count"],
        }
        for row in rows
    ]


def _clean_name(name):
    text = " ".join(str(name or "").split())
    if not text:
        return None, "Укажите название подразделения."
    if len(text) > 80:
        return None, "Название подразделения не длиннее 80 символов."
    return text, None


def create_subdivision(name):
    cleaned, error = _clean_name(name)
    if error:
        return None, error
    db = get_db()
    cursor = db.execute(
        "INSERT INTO subdivisions (name, notify_chat_id) VALUES (?, '')",
        (cleaned,),
    )
    db.commit()
    return cursor.lastrowid, None


def set_week1_monday(subdivision_id, value):
    cleaned, error = parse_week1_monday(value)
    if error:
        return False, error
    db = get_db()
    cursor = db.execute(
        "UPDATE subdivisions SET week1_monday = ? WHERE id = ?",
        (cleaned, subdivision_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        return False, "Подразделение не найдено."
    return True, None


def rename_subdivision(subdivision_id, name):
    cleaned, error = _clean_name(name)
    if error:
        return False, error
    db = get_db()
    cursor = db.execute(
        "UPDATE subdivisions SET name = ? WHERE id = ?",
        (cleaned, subdivision_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        return False, "Подразделение не найдено."
    return True, None


def _subdivision_is_empty(db, subdivision_id):
    checks = (
        "SELECT 1 FROM groups_ref WHERE subdivision_id = ?",
        "SELECT 1 FROM lessons WHERE subdivision_id = ?",
        "SELECT 1 FROM substitution_sheets WHERE subdivision_id = ?",
        "SELECT 1 FROM teachers WHERE subdivision_id = ?",
        "SELECT 1 FROM subjects WHERE subdivision_id = ?",
        "SELECT 1 FROM classrooms WHERE subdivision_id = ?",
        "SELECT 1 FROM schedule_drafts WHERE subdivision_id = ?",
    )
    for query in checks:
        if db.execute(query, (subdivision_id,)).fetchone():
            return False
    return True


def delete_subdivision(subdivision_id):
    db = get_db()
    row = db.execute(
        "SELECT id FROM subdivisions WHERE id = ?",
        (subdivision_id,),
    ).fetchone()
    if row is None:
        return False, "Подразделение не найдено."
    if not _subdivision_is_empty(db, subdivision_id):
        return False, "Сначала очистите данные подразделения."
    db.execute("DELETE FROM subdivisions WHERE id = ?", (subdivision_id,))
    db.commit()
    return True, None


def _subdivision_ids(raw):
    if not isinstance(raw, list) or not raw:
        return None, "Назначьте хотя бы одно подразделение."
    try:
        ids = sorted({int(item) for item in raw})
    except (TypeError, ValueError):
        return None, "Список подразделений указан неверно."
    if any(item < 1 for item in ids):
        return None, "Список подразделений указан неверно."
    return ids, None


def _known_subdivisions(db, ids):
    placeholders = ",".join("?" for _ in ids)
    count = db.execute(
        f"SELECT COUNT(*) FROM subdivisions WHERE id IN ({placeholders})",
        ids,
    ).fetchone()[0]
    return count == len(ids)


def _password_error(username, password):
    if len(password) < 8 or len(password) > 128:
        return "Пароль должен быть от 8 до 128 символов."
    if password.lower() == username.lower():
        return "Пароль не должен совпадать с логином."
    return None


def list_editors():
    db = get_db()
    users = db.execute(
        """
        SELECT id, username, role
        FROM users
        WHERE role = 'editor'
        ORDER BY username
        """
    ).fetchall()
    links = db.execute(
        """
        SELECT user_id, subdivision_id
        FROM user_subdivisions
        ORDER BY subdivision_id
        """
    ).fetchall()
    by_user = {}
    for row in links:
        by_user.setdefault(row["user_id"], []).append(row["subdivision_id"])
    return [
        {
            "id": row["id"],
            "username": row["username"],
            "role": row["role"],
            "subdivision_ids": by_user.get(row["id"], []),
        }
        for row in users
    ]


def _replace_links(db, user_id, subdivision_ids):
    db.execute("DELETE FROM user_subdivisions WHERE user_id = ?", (user_id,))
    db.executemany(
        "INSERT INTO user_subdivisions (user_id, subdivision_id) VALUES (?, ?)",
        [(user_id, subdivision_id) for subdivision_id in subdivision_ids],
    )


def create_editor(username, password, subdivision_ids):
    username = str(username or "").strip()
    password = str(password or "")
    if not _USERNAME.match(username):
        return None, "Логин: 3–32 символа, латиница, цифры, точка, _ или -."
    password_error = _password_error(username, password)
    if password_error:
        return None, password_error
    ids, error = _subdivision_ids(subdivision_ids)
    if error:
        return None, error

    db = get_db()
    if not _known_subdivisions(db, ids):
        return None, "Одно из подразделений не найдено."
    taken = db.execute(
        "SELECT 1 FROM users WHERE username = ?",
        (username,),
    ).fetchone()
    if taken:
        return None, "Такой логин уже занят."

    cursor = db.execute(
        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'editor')",
        (username, generate_password_hash(password)),
    )
    _replace_links(db, cursor.lastrowid, ids)
    db.commit()
    return cursor.lastrowid, None


def update_editor(user_id, data):
    db = get_db()
    user = db.execute(
        "SELECT id, username, role FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if user is None or user["role"] != "editor":
        return False, "Редактор не найден."

    ids, error = _subdivision_ids(data.get("subdivision_ids"))
    if error:
        return False, error
    if not _known_subdivisions(db, ids):
        return False, "Одно из подразделений не найдено."

    password = data.get("password")
    if password not in (None, ""):
        password = str(password)
        password_error = _password_error(user["username"], password)
        if password_error:
            return False, password_error
        db.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(password), user_id),
        )
    _replace_links(db, user_id, ids)
    db.commit()
    return True, None


def delete_editor(user_id):
    db = get_db()
    user = db.execute(
        "SELECT id, role FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    if user is None or user["role"] != "editor":
        return False, "Редактор не найден."
    db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    db.commit()
    return True, None
