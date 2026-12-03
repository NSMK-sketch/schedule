"""CSV import/export for reference directories."""

from __future__ import annotations

import csv
import io
from typing import Iterable

from app.database import get_db
from app.services.import_service import TEACHER_COLORS, _short_name_from_full


CSV_DELIMITER = ";"

CSV_COLUMNS = {
    "groups": ["name", "speciality", "course"],
    "teachers": ["full_name", "short_name", "color", "subjects"],
    "subjects": ["name", "short_name", "color"],
    "classrooms": ["name", "room_type", "seats"],
}

CSV_FILENAMES = {
    "groups": "groups.csv",
    "teachers": "teachers.csv",
    "subjects": "subjects.csv",
    "classrooms": "classrooms.csv",
}

SUBJECT_DEFAULT_COLOR = "#6366f1"
TEACHER_DEFAULT_COLOR = "#4f46e5"


def _cell(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _normalize_headers(fieldnames: Iterable[str] | None) -> list[str]:
    if not fieldnames:
        return []
    return [_cell(name).lstrip("\ufeff").casefold() for name in fieldnames]


def _row_map(raw: dict, headers: list[str]) -> dict[str, str]:
    mapped: dict[str, str] = {}
    for key, header in zip(raw.keys(), headers):
        mapped[header] = _cell(raw.get(key))
    return mapped


def parse_csv_bytes(payload: bytes, name: str) -> list[dict[str, str]]:
    if name not in CSV_COLUMNS:
        raise ValueError("Импорт CSV для этого справочника не поддерживается.")
    if not payload or not payload.strip():
        raise ValueError("Файл CSV пуст.")

    text = payload.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text), delimiter=CSV_DELIMITER)
    headers = _normalize_headers(reader.fieldnames)
    required = CSV_COLUMNS[name][0]
    if required not in headers:
        raise ValueError(
            f"В файле нет колонки «{CSV_COLUMNS[name][0]}». "
            "Сверьте шаблон в README."
        )

    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for raw in reader:
        item = _row_map(raw, headers)
        key = item.get(required, "")
        if not key:
            continue
        folded = key.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        rows.append(item)

    if not rows:
        raise ValueError("В файле CSV нет данных.")
    return rows


def _parse_course(raw: str, label: str) -> int:
    value = raw or "1"
    try:
        course = int(float(value.replace(",", ".")))
    except ValueError as exc:
        raise ValueError(f"Некорректный курс у «{label}»: {raw}") from exc
    if course not in range(1, 7):
        raise ValueError(f"Курс «{label}» должен быть от 1 до 6.")
    return course


def _parse_seats(raw: str, label: str):
    if not raw:
        return None
    try:
        seats = int(float(raw.replace(",", ".")))
    except ValueError as exc:
        raise ValueError(f"Количество мест у «{label}» должно быть числом.") from exc
    if seats < 0:
        raise ValueError(f"Количество мест у «{label}» не может быть отрицательным.")
    return seats


def _split_subjects(raw: str) -> list[str]:
    names = []
    seen: set[str] = set()
    for part in raw.split(","):
        name = part.strip()
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names


def _write_csv(columns: list[str], rows: list[dict]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(
        buffer,
        fieldnames=columns,
        delimiter=CSV_DELIMITER,
        lineterminator="\r\n",
        extrasaction="ignore",
    )
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in columns})
    return buffer.getvalue().encode("utf-8-sig")


def export_csv(name: str, subdivision_id: int) -> tuple[str, bytes]:
    if name not in CSV_COLUMNS:
        raise ValueError("Экспорт CSV для этого справочника не поддерживается.")

    db = get_db()
    columns = CSV_COLUMNS[name]

    if name == "groups":
        rows = [
            {
                "name": row["name"],
                "speciality": row["speciality"] or "",
                "course": row["course"] or 1,
            }
            for row in db.execute(
                """
                SELECT name, speciality, course FROM groups_ref
                WHERE subdivision_id = ? ORDER BY name
                """,
                (subdivision_id,),
            )
        ]
    elif name == "subjects":
        rows = [
            {
                "name": row["name"],
                "short_name": row["short_name"] or "",
                "color": row["color"] or SUBJECT_DEFAULT_COLOR,
            }
            for row in db.execute(
                """
                SELECT name, short_name, color FROM subjects
                WHERE subdivision_id = ? ORDER BY name
                """,
                (subdivision_id,),
            )
        ]
    elif name == "classrooms":
        rows = [
            {
                "name": row["name"],
                "room_type": row["room_type"] or "",
                "seats": "" if row["seats"] is None else row["seats"],
            }
            for row in db.execute(
                """
                SELECT name, room_type, seats FROM classrooms
                WHERE subdivision_id = ? ORDER BY name
                """,
                (subdivision_id,),
            )
        ]
    else:
        links = {}
        for row in db.execute(
            """
            SELECT teachers.id AS teacher_id, subjects.name AS subject_name
            FROM teacher_subjects
            JOIN teachers ON teachers.id = teacher_subjects.teacher_id
            JOIN subjects ON subjects.id = teacher_subjects.subject_id
            WHERE teachers.subdivision_id = ?
            ORDER BY subjects.name
            """,
            (subdivision_id,),
        ):
            links.setdefault(row["teacher_id"], []).append(row["subject_name"])
        rows = [
            {
                "full_name": row["full_name"],
                "short_name": row["short_name"] or "",
                "color": row["color"] or TEACHER_DEFAULT_COLOR,
                "subjects": ", ".join(links.get(row["id"], [])),
            }
            for row in db.execute(
                """
                SELECT id, full_name, short_name, color FROM teachers
                WHERE subdivision_id = ? ORDER BY full_name
                """,
                (subdivision_id,),
            )
        ]

    return CSV_FILENAMES[name], _write_csv(columns, rows)


def import_csv(
    name: str, payload: bytes, source: str = "import.csv", subdivision_id: int | None = None
) -> dict:
    if subdivision_id is None:
        raise ValueError("Выберите подразделение.")
    items = parse_csv_bytes(payload, name)
    db = get_db()
    created = 0
    updated = 0
    skipped_subjects: list[str] = []

    if name == "groups":
        existing = {
            row["name"].casefold(): row["id"]
            for row in db.execute(
                "SELECT id, name FROM groups_ref WHERE subdivision_id = ?",
                (subdivision_id,),
            )
        }
        for item in items:
            course = _parse_course(item.get("course", ""), item["name"])
            speciality = item.get("speciality", "")
            key = item["name"].casefold()
            if key in existing:
                db.execute(
                    """
                    UPDATE groups_ref
                    SET name = ?, speciality = ?, course = ?
                    WHERE id = ?
                    """,
                    (item["name"], speciality, course, existing[key]),
                )
                updated += 1
            else:
                db.execute(
                    """
                    INSERT INTO groups_ref (subdivision_id, name, speciality, course)
                    VALUES (?, ?, ?, ?)
                    """,
                    (subdivision_id, item["name"], speciality, course),
                )
                created += 1

    elif name == "subjects":
        existing = {
            row["name"].casefold(): dict(row)
            for row in db.execute(
                """
                SELECT id, name, short_name, color FROM subjects
                WHERE subdivision_id = ?
                """,
                (subdivision_id,),
            )
        }
        for item in items:
            short_name = item.get("short_name") or item["name"][:6].upper()
            color = item.get("color") or SUBJECT_DEFAULT_COLOR
            key = item["name"].casefold()
            if key in existing:
                current = existing[key]
                db.execute(
                    """
                    UPDATE subjects
                    SET name = ?, short_name = ?, color = ?
                    WHERE id = ?
                    """,
                    (
                        item["name"],
                        item.get("short_name") or current["short_name"] or short_name,
                        item.get("color") or current["color"] or color,
                        current["id"],
                    ),
                )
                updated += 1
            else:
                db.execute(
                    """
                    INSERT INTO subjects (subdivision_id, name, short_name, color)
                    VALUES (?, ?, ?, ?)
                    """,
                    (subdivision_id, item["name"], short_name, color),
                )
                created += 1

    elif name == "classrooms":
        existing = {
            row["name"].casefold(): dict(row)
            for row in db.execute(
                """
                SELECT id, name, room_type, seats FROM classrooms
                WHERE subdivision_id = ?
                """,
                (subdivision_id,),
            )
        }
        for item in items:
            seats = _parse_seats(item.get("seats", ""), item["name"])
            room_type = item.get("room_type", "")
            key = item["name"].casefold()
            if key in existing:
                current = existing[key]
                db.execute(
                    """
                    UPDATE classrooms
                    SET name = ?, room_type = ?, seats = ?
                    WHERE id = ?
                    """,
                    (
                        item["name"],
                        room_type if "room_type" in item else (current["room_type"] or ""),
                        seats if item.get("seats", "") != "" else current["seats"],
                        current["id"],
                    ),
                )
                updated += 1
            else:
                db.execute(
                    """
                    INSERT INTO classrooms (subdivision_id, name, room_type, seats)
                    VALUES (?, ?, ?, ?)
                    """,
                    (subdivision_id, item["name"], room_type, seats),
                )
                created += 1

    elif name == "teachers":
        existing = {
            row["full_name"].casefold(): dict(row)
            for row in db.execute(
                """
                SELECT id, full_name, short_name, color FROM teachers
                WHERE subdivision_id = ?
                """,
                (subdivision_id,),
            )
        }
        subjects_by_name = {
            row["name"].casefold(): row["id"]
            for row in db.execute(
                "SELECT id, name FROM subjects WHERE subdivision_id = ?",
                (subdivision_id,),
            )
        }
        color_index = 0
        for item in items:
            full_name = item["full_name"]
            short_name = item.get("short_name") or _short_name_from_full(full_name) or "ПРП"
            color = item.get("color") or TEACHER_COLORS[color_index % len(TEACHER_COLORS)]
            key = full_name.casefold()
            if key in existing:
                current = existing[key]
                db.execute(
                    """
                    UPDATE teachers
                    SET full_name = ?, short_name = ?, color = ?
                    WHERE id = ?
                    """,
                    (
                        full_name,
                        item.get("short_name") or current["short_name"] or short_name,
                        item.get("color") or current["color"] or color,
                        current["id"],
                    ),
                )
                teacher_id = current["id"]
                updated += 1
            else:
                cursor = db.execute(
                    """
                    INSERT INTO teachers (subdivision_id, full_name, short_name, color)
                    VALUES (?, ?, ?, ?)
                    """,
                    (subdivision_id, full_name, short_name, color or TEACHER_DEFAULT_COLOR),
                )
                teacher_id = cursor.lastrowid
                existing[key] = {
                    "id": teacher_id,
                    "full_name": full_name,
                    "short_name": short_name,
                    "color": color,
                }
                color_index += 1
                created += 1

            if "subjects" in item:
                linked_ids = []
                for subject_name in _split_subjects(item.get("subjects", "")):
                    subject_id = subjects_by_name.get(subject_name.casefold())
                    if subject_id is None:
                        if subject_name not in skipped_subjects:
                            skipped_subjects.append(subject_name)
                        continue
                    linked_ids.append(subject_id)

                db.execute(
                    "DELETE FROM teacher_subjects WHERE teacher_id = ?",
                    (teacher_id,),
                )
                db.executemany(
                    "INSERT INTO teacher_subjects (teacher_id, subject_id) VALUES (?, ?)",
                    [(teacher_id, subject_id) for subject_id in linked_ids],
                )
    else:
        raise ValueError("Импорт CSV для этого справочника не поддерживается.")

    db.commit()
    result = {
        "ok": True,
        "source": source,
        "total": len(items),
        "created": created,
        "updated": updated,
        "skipped": 0,
    }
    if skipped_subjects:
        result["skipped_subjects"] = skipped_subjects
    return result
