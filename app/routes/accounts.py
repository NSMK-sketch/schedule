import sqlite3

from flask import Blueprint, jsonify, request, session

from app.services.accounts import (
    create_editor,
    create_subdivision,
    delete_editor,
    delete_subdivision,
    list_editors,
    list_subdivisions,
    rename_subdivision,
    set_week1_monday,
    update_editor,
)
from app.services.scope import accessible_subdivisions, require_admin, require_login


accounts_bp = Blueprint("accounts", __name__)


def _integrity(error):
    text = str(error).lower()
    if "unique" in text or "subdivision" in text:
        return jsonify({"error": "Такое название уже есть."}), 409
    return jsonify({"error": "Не удалось сохранить запись."}), 409


@accounts_bp.get("/subdivisions")
def get_subdivisions():
    error = require_admin()
    if error:
        return error
    return jsonify(list_subdivisions())


@accounts_bp.post("/subdivisions")
def add_subdivision():
    error = require_admin()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        item_id, message = create_subdivision(data.get("name"))
    except sqlite3.IntegrityError as exc:
        return _integrity(exc)
    if message:
        return jsonify({"error": message}), 400
    return jsonify({"id": item_id}), 201


@accounts_bp.put("/subdivisions/<int:subdivision_id>")
def edit_subdivision(subdivision_id):
    error = require_admin()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    if "name" not in data and "week1_monday" not in data:
        return jsonify({"error": "Нечего сохранять."}), 400
    if "name" in data:
        try:
            ok, message = rename_subdivision(subdivision_id, data.get("name"))
        except sqlite3.IntegrityError as exc:
            return _integrity(exc)
        if not ok:
            status = 404 if message == "Подразделение не найдено." else 400
            return jsonify({"error": message}), status
    if "week1_monday" in data:
        ok, message = set_week1_monday(subdivision_id, data.get("week1_monday"))
        if not ok:
            status = 404 if message == "Подразделение не найдено." else 400
            return jsonify({"error": message}), status
    return jsonify({"ok": True})


@accounts_bp.delete("/subdivisions/<int:subdivision_id>")
def remove_subdivision(subdivision_id):
    error = require_admin()
    if error:
        return error
    ok, message = delete_subdivision(subdivision_id)
    if not ok:
        status = 404 if message == "Подразделение не найдено." else 409
        return jsonify({"error": message}), status
    if session.get("subdivision_id") == subdivision_id:
        session.pop("subdivision_id", None)
    return jsonify({"ok": True})


@accounts_bp.get("/editors")
def get_editors():
    error = require_admin()
    if error:
        return error
    return jsonify(list_editors())


@accounts_bp.post("/editors")
def add_editor():
    error = require_admin()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        item_id, message = create_editor(
            data.get("username"),
            data.get("password"),
            data.get("subdivision_ids"),
        )
    except sqlite3.IntegrityError:
        return jsonify({"error": "Такой логин уже занят."}), 409
    if message:
        status = 409 if message == "Такой логин уже занят." else 400
        return jsonify({"error": message}), status
    return jsonify({"id": item_id}), 201


@accounts_bp.put("/editors/<int:user_id>")
def edit_editor(user_id):
    error = require_admin()
    if error:
        return error
    ok, message = update_editor(user_id, request.get_json(silent=True) or {})
    if not ok:
        status = 404 if message == "Редактор не найден." else 400
        return jsonify({"error": message}), status
    return jsonify({"ok": True})


@accounts_bp.delete("/editors/<int:user_id>")
def remove_editor(user_id):
    error = require_admin()
    if error:
        return error
    ok, message = delete_editor(user_id)
    if not ok:
        return jsonify({"error": message}), 404
    return jsonify({"ok": True})


@accounts_bp.post("/session/subdivision")
def choose_subdivision():
    error = require_login()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    try:
        subdivision_id = int(data.get("subdivision_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Выберите подразделение."}), 400
    allowed = {item["id"] for item in accessible_subdivisions()}
    if subdivision_id not in allowed:
        return jsonify({"error": "Это подразделение вам недоступно."}), 403
    session["subdivision_id"] = subdivision_id
    return jsonify({"ok": True, "subdivision_id": subdivision_id})
