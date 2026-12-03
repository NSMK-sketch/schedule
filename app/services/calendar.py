"""Which of the two timetable weeks is current for a subdivision."""

from datetime import datetime, timedelta

from app.database import get_db
from app.services.substitution_service import school_today


WEEKDAY_LABELS = (
    "Понедельник",
    "Вторник",
    "Среда",
    "Четверг",
    "Пятница",
    "Суббота",
    "Воскресенье",
)
MONTHS = (
    "",
    "января",
    "февраля",
    "марта",
    "апреля",
    "мая",
    "июня",
    "июля",
    "августа",
    "сентября",
    "октября",
    "ноября",
    "декабря",
)


def parse_week1_monday(value):
    """Return an ISO Monday or an empty string. Any other day is rejected."""
    text = str(value or "").strip()
    if not text:
        return "", None
    try:
        day = datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        return None, "Укажите понедельник."
    if day.weekday() != 0:
        return None, "Укажите понедельник."
    return day.isoformat(), None


def academic_week(day, anchor):
    """1 or 2 from the Monday of `day` relative to the week-1 Monday.

    Sunday belongs to the week that started on the previous Monday.
    Dates before the anchor alternate the same way. No anchor means no week.
    """
    if anchor is None:
        return None
    monday = day - timedelta(days=day.weekday())
    offset = (monday - anchor).days // 7
    return 1 if offset % 2 == 0 else 2


def calendar_for_subdivision(subdivision_id, today=None):
    row = get_db().execute(
        "SELECT id, week1_monday FROM subdivisions WHERE id = ?",
        (int(subdivision_id),),
    ).fetchone()
    if row is None:
        return None
    today = today or school_today()
    raw = (row["week1_monday"] or "").strip()
    anchor = datetime.strptime(raw, "%Y-%m-%d").date() if raw else None
    return {
        "date": today.isoformat(),
        "weekday": today.weekday() + 1,
        "weekday_label": WEEKDAY_LABELS[today.weekday()],
        "date_label": f"{today.day} {MONTHS[today.month]}",
        "week": academic_week(today, anchor),
        "week1_monday": raw,
    }
