"""Which subdivision the signed-in user is working in."""

from flask import jsonify, session

from app.database import get_db


def accessible_subdivisions(user_id=None, role=None):
    db = get_db()
    user_id = session.get("user_id") if user_id is None else user_id
    role = session.get("role") if role is None else role
    if role == "admin":
        rows = db.execute(
            "SELECT id, name FROM subdivisions ORDER BY name, id"
        ).fetchall()
    elif user_id is None:
        rows = []
    else:
        rows = db.execute(
            """
            SELECT subdivisions.id, subdivisions.name
            FROM subdivisions
            JOIN user_subdivisions
              ON user_subdivisions.subdivision_id = subdivisions.id
            WHERE user_subdivisions.user_id = ?
            ORDER BY subdivisions.name, subdivisions.id
            """,
            (user_id,),
        ).fetchall()
    return [{"id": row["id"], "name": row["name"]} for row in rows]


def ensure_session_subdivision():
    """Keep session.subdivision_id inside the user's list. Returns (items, current_id)."""
    items = accessible_subdivisions()
    allowed = {item["id"] for item in items}
    current = session.get("subdivision_id")
    try:
        current = int(current)
    except (TypeError, ValueError):
        current = None
    if current not in allowed:
        current = items[0]["id"] if items else None
    if current is None:
        session.pop("subdivision_id", None)
    else:
        session["subdivision_id"] = current
    return items, current


def active_subdivision_id():
    _items, current = ensure_session_subdivision()
    return current


def scope_payload():
    items, current = ensure_session_subdivision()
    return {
        "subdivisions": items,
        "subdivision_id": current,
    }


def require_login():
    if "user_id" not in session:
        return jsonify({"error": "Требуется авторизация."}), 401
    return None


def require_admin():
    error = require_login()
    if error:
        return error
    if session.get("role") != "admin":
        return jsonify({"error": "Только администратор может управлять учётками."}), 403
    return None


def require_editor():
    error = require_login()
    if error:
        return error
    if session.get("role") not in ("admin", "editor"):
        return jsonify(
            {"error": "Недостаточно прав. Изменять расписание может только редактор."}
        ), 403
    if active_subdivision_id() is None:
        return jsonify({"error": "Выберите подразделение."}), 400
    return None
