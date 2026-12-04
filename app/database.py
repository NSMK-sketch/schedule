import os
import sqlite3

from werkzeug.security import check_password_hash
from flask import current_app, g


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'teacher'
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS subdivisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    notify_chat_id TEXT NOT NULL DEFAULT '',
    week1_monday TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS user_subdivisions (
    user_id INTEGER NOT NULL,
    subdivision_id INTEGER NOT NULL,
    PRIMARY KEY (user_id, subdivision_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bot_subdivision_choices (
    max_user_id TEXT PRIMARY KEY,
    subdivision_id INTEGER NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS groups_ref (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    speciality TEXT NOT NULL DEFAULT '',
    course INTEGER NOT NULL DEFAULT 1,
    UNIQUE (subdivision_id, name),
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS teachers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    short_name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#4f46e5',
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS subjects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    short_name TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#6366f1',
    UNIQUE (subdivision_id, name),
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS classrooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    room_type TEXT NOT NULL DEFAULT '',
    seats INTEGER,
    UNIQUE (subdivision_id, name),
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS teacher_subjects (
    teacher_id INTEGER NOT NULL,
    subject_id INTEGER NOT NULL,
    PRIMARY KEY (teacher_id, subject_id),
    FOREIGN KEY (teacher_id) REFERENCES teachers(id) ON DELETE CASCADE,
    FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    teacher2_id INTEGER,
    subject_id INTEGER,
    classroom_id INTEGER,
    classroom2_id INTEGER,
    weekday INTEGER NOT NULL,
    period INTEGER NOT NULL,
    week INTEGER NOT NULL DEFAULT 1,
    lesson_type TEXT NOT NULL DEFAULT 'Лекция',
    note TEXT DEFAULT '',
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id),
    FOREIGN KEY (group_id) REFERENCES groups_ref(id),
    FOREIGN KEY (teacher_id) REFERENCES teachers(id),
    FOREIGN KEY (teacher2_id) REFERENCES teachers(id),
    FOREIGN KEY (subject_id) REFERENCES subjects(id),
    FOREIGN KEY (classroom_id) REFERENCES classrooms(id),
    FOREIGN KEY (classroom2_id) REFERENCES classrooms(id)
);

CREATE INDEX IF NOT EXISTS idx_lessons_week_day_period
    ON lessons (week, weekday, period);
CREATE INDEX IF NOT EXISTS idx_lessons_teacher
    ON lessons (teacher_id, week, weekday, period);
CREATE INDEX IF NOT EXISTS idx_lessons_group
    ON lessons (group_id, week, weekday, period);
CREATE INDEX IF NOT EXISTS idx_lessons_classroom
    ON lessons (classroom_id, week, weekday, period);

CREATE TABLE IF NOT EXISTS schedule_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS draft_lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    draft_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    teacher_id INTEGER NOT NULL,
    teacher2_id INTEGER,
    subject_id INTEGER,
    classroom_id INTEGER,
    classroom2_id INTEGER,
    weekday INTEGER NOT NULL,
    period INTEGER NOT NULL,
    week INTEGER NOT NULL DEFAULT 1,
    lesson_type TEXT NOT NULL DEFAULT 'Лекция',
    note TEXT DEFAULT '',
    FOREIGN KEY (draft_id) REFERENCES schedule_drafts(id) ON DELETE CASCADE,
    FOREIGN KEY (group_id) REFERENCES groups_ref(id),
    FOREIGN KEY (teacher_id) REFERENCES teachers(id),
    FOREIGN KEY (teacher2_id) REFERENCES teachers(id),
    FOREIGN KEY (subject_id) REFERENCES subjects(id),
    FOREIGN KEY (classroom_id) REFERENCES classrooms(id),
    FOREIGN KEY (classroom2_id) REFERENCES classrooms(id)
);

CREATE INDEX IF NOT EXISTS idx_draft_lessons_draft
    ON draft_lessons (draft_id, week, weekday, period);
CREATE INDEX IF NOT EXISTS idx_draft_lessons_group
    ON draft_lessons (group_id, draft_id);

CREATE TABLE IF NOT EXISTS substitution_sheets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    subdivision_id INTEGER NOT NULL,
    sheet_date TEXT NOT NULL,
    week INTEGER NOT NULL,
    weekday INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    published_at TEXT,
    last_notify_at TEXT,
    last_notify_error TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
);

CREATE TABLE IF NOT EXISTS substitution_rows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sheet_id INTEGER NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    group_id INTEGER,
    group_name TEXT NOT NULL,
    periods TEXT NOT NULL,
    new_subject TEXT NOT NULL DEFAULT '',
    new_room TEXT NOT NULL DEFAULT '',
    new_teacher TEXT NOT NULL DEFAULT '',
    old_subject TEXT NOT NULL DEFAULT '',
    absent_teacher TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (sheet_id) REFERENCES substitution_sheets(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_substitution_rows_sheet
    ON substitution_rows (sheet_id, sort_order);
"""
# teacher2/classroom2 indexes are created in _migrate_schema after columns exist



def _columns(db, table_name):
    return {
        row[1]
        for row in db.execute(f"PRAGMA table_info({table_name})").fetchall()
    }


def _ensure_column(db, table_name, column_name, definition):
    if column_name not in _columns(db, table_name):
        db.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}")


def _migrate_schema(db):
    columns = _columns(db, "users")
    if columns:
        if "password_hash" not in columns and "password" in columns:
            db.execute("ALTER TABLE users RENAME TO users_old")
            db.execute(
                """
                CREATE TABLE users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'teacher'
                )
                """
            )
            old_columns = _columns(db, "users_old")
            role_expression = "role" if "role" in old_columns else "'teacher'"
            db.execute(
                f"""
                INSERT INTO users (id, username, password_hash, role)
                SELECT id, username, password, {role_expression}
                FROM users_old
                """
            )
            db.execute("DROP TABLE users_old")

    lesson_columns = _columns(db, "lessons")
    if lesson_columns and "weekday" not in lesson_columns and "day" in lesson_columns:
        db.execute("ALTER TABLE lessons RENAME TO lessons_old")
        db.execute(
            """
            CREATE TABLE lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                classroom_id INTEGER,
                weekday INTEGER NOT NULL,
                period INTEGER NOT NULL,
                week INTEGER NOT NULL DEFAULT 1,
                lesson_type TEXT NOT NULL DEFAULT 'Лекция',
                note TEXT DEFAULT '',
                FOREIGN KEY (group_id) REFERENCES groups_ref(id),
                FOREIGN KEY (teacher_id) REFERENCES teachers(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (classroom_id) REFERENCES classrooms(id)
            )
            """
        )
        old_columns = _columns(db, "lessons_old")
        note_column = "notes" if "notes" in old_columns else "''"
        lesson_type_column = (
            "lesson_type" if "lesson_type" in old_columns else "'Лекция'"
        )
        db.execute(
            f"""
            INSERT INTO lessons (
                id, group_id, teacher_id, subject_id, classroom_id,
                weekday, period, week, lesson_type, note
            )
            SELECT
                id, group_id, teacher_id, subject_id, classroom_id,
                day, pair_number, week, {lesson_type_column}, {note_column}
            FROM lessons_old
            """
        )
        db.execute("DROP TABLE lessons_old")

    if _columns(db, "groups_ref"):
        _ensure_column(db, "groups_ref", "speciality", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(db, "groups_ref", "course", "INTEGER NOT NULL DEFAULT 1")

    if _columns(db, "subjects"):
        _ensure_column(db, "subjects", "short_name", "TEXT NOT NULL DEFAULT ''")

    if _columns(db, "classrooms"):
        _ensure_column(db, "classrooms", "room_type", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(db, "classrooms", "seats", "INTEGER")

    _migrate_nullable_subject(db)

    if _columns(db, "lessons"):
        _ensure_column(db, "lessons", "teacher2_id", "INTEGER")
        _ensure_column(db, "lessons", "classroom2_id", "INTEGER")
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_lessons_teacher2 "
            "ON lessons (teacher2_id, week, weekday, period)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_lessons_classroom2 "
            "ON lessons (classroom2_id, week, weekday, period)"
        )

    _migrate_subdivisions(db)
    if _columns(db, "subdivisions"):
        _ensure_column(db, "subdivisions", "week1_monday", "TEXT NOT NULL DEFAULT ''")


DEFAULT_SUBDIVISION_NAME = "НСМК"


def _table_sql(db, table_name):
    row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row[0] if row else ""


def _ensure_default_subdivision(db):
    row = db.execute("SELECT id FROM subdivisions ORDER BY id LIMIT 1").fetchone()
    if row:
        return row[0]
    cursor = db.execute(
        "INSERT INTO subdivisions (name, notify_chat_id) VALUES (?, '')",
        (DEFAULT_SUBDIVISION_NAME,),
    )
    return cursor.lastrowid


def _backfill_subdivision(db, table_name, default_id):
    if table_name not in {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }:
        return
    if "subdivision_id" not in _columns(db, table_name):
        db.execute(f"ALTER TABLE {table_name} ADD COLUMN subdivision_id INTEGER")
    db.execute(
        f"UPDATE {table_name} SET subdivision_id = ? WHERE subdivision_id IS NULL",
        (default_id,),
    )


def _migrate_nullable_subject(db):
    """Allow lessons without a subject (placeholder until discipline is chosen)."""
    rows = db.execute("PRAGMA table_info(lessons)").fetchall()
    if not rows:
        return

    subject_col = next((row for row in rows if row[1] == "subject_id"), None)
    if subject_col is None:
        return

    # PRAGMA table_info: cid, name, type, notnull, dflt_value, pk
    if not subject_col[3]:
        return

    db.execute("ALTER TABLE lessons RENAME TO lessons_old")
    db.execute(
        """
        CREATE TABLE lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id INTEGER NOT NULL,
            teacher_id INTEGER NOT NULL,
            subject_id INTEGER,
            classroom_id INTEGER,
            weekday INTEGER NOT NULL,
            period INTEGER NOT NULL,
            week INTEGER NOT NULL DEFAULT 1,
            lesson_type TEXT NOT NULL DEFAULT 'Лекция',
            note TEXT DEFAULT '',
            FOREIGN KEY (group_id) REFERENCES groups_ref(id),
            FOREIGN KEY (teacher_id) REFERENCES teachers(id),
            FOREIGN KEY (subject_id) REFERENCES subjects(id),
            FOREIGN KEY (classroom_id) REFERENCES classrooms(id)
        )
        """
    )
    db.execute(
        """
        INSERT INTO lessons (
            id, group_id, teacher_id, subject_id, classroom_id,
            weekday, period, week, lesson_type, note
        )
        SELECT
            id, group_id, teacher_id, subject_id, classroom_id,
            weekday, period, week, lesson_type, note
        FROM lessons_old
        """
    )
    db.execute("DROP TABLE lessons_old")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lessons_week_day_period "
        "ON lessons (week, weekday, period)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lessons_teacher "
        "ON lessons (teacher_id, week, weekday, period)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lessons_group "
        "ON lessons (group_id, week, weekday, period)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lessons_classroom "
        "ON lessons (classroom_id, week, weekday, period)"
    )

def _rebuild_scoped_table(db, table_name, create_sql, copy_with, copy_without, default_id):
    """Replace a UNIQUE(name) table with UNIQUE(subdivision_id, name)."""
    sql = _table_sql(db, table_name)
    if not sql or "UNIQUE (subdivision_id, name)" in sql:
        return
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")
    # Удаляем старую временную таблицу, если осталась от предыдущего запуска
    db.execute(f"DROP TABLE IF EXISTS {table_name}_scope_old")
    db.execute(f"ALTER TABLE {table_name} RENAME TO {table_name}_scope_old")
    db.execute(create_sql)
    old_columns = _columns(db, f"{table_name}_scope_old")
    db.execute(
        copy_with if "subdivision_id" in old_columns else copy_without,
        (default_id,),
    )
    db.execute(f"DROP TABLE {table_name}_scope_old")
    db.commit()
    # ВАЖНО: Восстанавливаем внешние ключи в зависимых таблицах
    if table_name == "classrooms":
        _fix_broken_scope_fks(db)
    db.execute("PRAGMA foreign_keys = ON")

def _fix_broken_scope_fks(db):
    """
    Пересоздаёт lessons и draft_lessons, если их внешние ключи
    ссылаются на несуществующую classrooms_scope_old.
    """
    for table_name in ("lessons", "draft_lessons"):
        sql = _table_sql(db, table_name)
        if not sql or "classrooms_scope_old" not in sql:
            continue
        
        # Удаляем старые временные таблицы, если остались от предыдущих запусков
        db.execute(f"DROP TABLE IF EXISTS {table_name}_tmp")
        
        # Получаем список колонок из текущей (сломанной) таблицы
        cols = [row[1] for row in db.execute(f"PRAGMA table_info({table_name})").fetchall()]
        
        # Создаём временную таблицу с правильной схемой
        db.execute(f"ALTER TABLE {table_name} RENAME TO {table_name}_tmp")
        
        if table_name == "lessons":
            db.execute("""
            CREATE TABLE lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subdivision_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                teacher2_id INTEGER,
                subject_id INTEGER,
                classroom_id INTEGER,
                classroom2_id INTEGER,
                weekday INTEGER NOT NULL,
                period INTEGER NOT NULL,
                week INTEGER NOT NULL DEFAULT 1,
                lesson_type TEXT NOT NULL DEFAULT 'Лекция',
                note TEXT DEFAULT '',
                FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id),
                FOREIGN KEY (group_id) REFERENCES groups_ref(id),
                FOREIGN KEY (teacher_id) REFERENCES teachers(id),
                FOREIGN KEY (teacher2_id) REFERENCES teachers(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (classroom_id) REFERENCES classrooms(id),
                FOREIGN KEY (classroom2_id) REFERENCES classrooms(id)
            );
            """)
            db.execute("""
            INSERT INTO lessons (
                id, subdivision_id, group_id, teacher_id, teacher2_id, subject_id,
                classroom_id, classroom2_id, weekday, period, week, lesson_type, note
            )
            SELECT
                id, COALESCE(subdivision_id, 1), COALESCE(group_id, 1), COALESCE(teacher_id, 1),
                teacher2_id, subject_id, classroom_id, classroom2_id,
                COALESCE(weekday, 1), COALESCE(period, 1), COALESCE(week, 1),
                COALESCE(lesson_type, 'Лекция'), COALESCE(note, '')
            FROM lessons_tmp
            """)
        else:  # draft_lessons
            db.execute("""
            CREATE TABLE draft_lessons (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                draft_id INTEGER NOT NULL,
                group_id INTEGER NOT NULL,
                teacher_id INTEGER NOT NULL,
                teacher2_id INTEGER,
                subject_id INTEGER,
                classroom_id INTEGER,
                classroom2_id INTEGER,
                weekday INTEGER NOT NULL,
                period INTEGER NOT NULL,
                week INTEGER NOT NULL DEFAULT 1,
                lesson_type TEXT NOT NULL DEFAULT 'Лекция',
                note TEXT DEFAULT '',
                FOREIGN KEY (draft_id) REFERENCES schedule_drafts(id) ON DELETE CASCADE,
                FOREIGN KEY (group_id) REFERENCES groups_ref(id),
                FOREIGN KEY (teacher_id) REFERENCES teachers(id),
                FOREIGN KEY (teacher2_id) REFERENCES teachers(id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id),
                FOREIGN KEY (classroom_id) REFERENCES classrooms(id),
                FOREIGN KEY (classroom2_id) REFERENCES classrooms(id)
            );
            """)
            db.execute("""
            INSERT INTO draft_lessons (
                id, draft_id, group_id, teacher_id, teacher2_id, subject_id,
                classroom_id, classroom2_id, weekday, period, week, lesson_type, note
            )
            SELECT
                id, COALESCE(draft_id, 1), COALESCE(group_id, 1), COALESCE(teacher_id, 1),
                teacher2_id, subject_id, classroom_id, classroom2_id,
                COALESCE(weekday, 1), COALESCE(period, 1), COALESCE(week, 1),
                COALESCE(lesson_type, 'Лекция'), COALESCE(note, '')
            FROM draft_lessons_tmp
            """)
        
        db.execute(f"DROP TABLE {table_name}_tmp")
        db.commit()
def _migrate_subdivisions(db):
    if "subdivisions" not in {
        row[0]
        for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        ).fetchall()
    }:
        return

    default_id = _ensure_default_subdivision(db)
    db.commit()
    db.execute("PRAGMA foreign_keys = OFF")
    _rebuild_scoped_table(
        db,
        "groups_ref",
        """
        CREATE TABLE groups_ref (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subdivision_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            speciality TEXT NOT NULL DEFAULT '',
            course INTEGER NOT NULL DEFAULT 1,
            UNIQUE (subdivision_id, name),
            FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
        )
        """,
        """
        INSERT INTO groups_ref (id, subdivision_id, name, speciality, course)
        SELECT id, COALESCE(subdivision_id, ?), name,
               COALESCE(speciality, ''), COALESCE(course, 1)
        FROM groups_ref_scope_old
        """,
        """
        INSERT INTO groups_ref (id, subdivision_id, name, speciality, course)
        SELECT id, ?, name, COALESCE(speciality, ''), COALESCE(course, 1)
        FROM groups_ref_scope_old
        """,
        default_id,
    )
    _rebuild_scoped_table(
        db,
        "subjects",
        """
        CREATE TABLE subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subdivision_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            short_name TEXT NOT NULL DEFAULT '',
            color TEXT NOT NULL DEFAULT '#6366f1',
            UNIQUE (subdivision_id, name),
            FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
        )
        """,
        """
        INSERT INTO subjects (id, subdivision_id, name, short_name, color)
        SELECT id, COALESCE(subdivision_id, ?), name,
               COALESCE(short_name, ''), COALESCE(color, '#6366f1')
        FROM subjects_scope_old
        """,
        """
        INSERT INTO subjects (id, subdivision_id, name, short_name, color)
        SELECT id, ?, name, COALESCE(short_name, ''), COALESCE(color, '#6366f1')
        FROM subjects_scope_old
        """,
        default_id,
    )
    _rebuild_scoped_table(
        db,
        "classrooms",
        """
        CREATE TABLE classrooms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subdivision_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            room_type TEXT NOT NULL DEFAULT '',
            seats INTEGER,
            UNIQUE (subdivision_id, name),
            FOREIGN KEY (subdivision_id) REFERENCES subdivisions(id)
        )
        """,
        """
        INSERT INTO classrooms (id, subdivision_id, name, room_type, seats)
        SELECT id, COALESCE(subdivision_id, ?), name, COALESCE(room_type, ''), seats
        FROM classrooms_scope_old
        """,
        """
        INSERT INTO classrooms (id, subdivision_id, name, room_type, seats)
        SELECT id, ?, name, COALESCE(room_type, ''), seats
        FROM classrooms_scope_old
        """,
        default_id,
    )
    for table_name in (
        "teachers",
        "lessons",
        "schedule_drafts",
        "substitution_sheets",
    ):
        _backfill_subdivision(db, table_name, default_id)

    stored_chat = db.execute(
        "SELECT value FROM app_settings WHERE key = 'max_changes_chat_id'"
    ).fetchone()
    if stored_chat and str(stored_chat[0] or "").strip():
        db.execute(
            """
            UPDATE subdivisions
            SET notify_chat_id = ?
            WHERE id = ? AND notify_chat_id = ''
            """,
            (str(stored_chat[0]).strip(), default_id),
        )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_lessons_subdivision "
        "ON lessons (subdivision_id, week, weekday, period)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_drafts_subdivision "
        "ON schedule_drafts (subdivision_id)"
    )
    db.execute("DROP INDEX IF EXISTS idx_substitution_sheets_date")
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_substitution_sheets_date "
        "ON substitution_sheets (subdivision_id, status, sheet_date)"
    )
    _fix_broken_scope_fks(db)
    db.commit()
    db.execute("PRAGMA foreign_keys = ON")


def _seed_demo_data(db):
    """Fill reference data once so the board is useful out of the box."""
    group_count = db.execute("SELECT COUNT(*) FROM groups_ref").fetchone()[0]
    if group_count:
        return

    subdivision_id = _ensure_default_subdivision(db)
    groups = [
        (subdivision_id, "П-21", "Программирование", 2),
        (subdivision_id, "П-22", "Программирование", 2),
        (subdivision_id, "П-23", "Программирование", 2),
        (subdivision_id, "ИС-21", "Информационные системы", 2),
    ]
    db.executemany(
        "INSERT INTO groups_ref (subdivision_id, name, speciality, course) VALUES (?, ?, ?, ?)",
        groups,
    )

    teachers = [
        (subdivision_id, "Иванов Сергей Владимирович", "ИСВ", "#3B82F6"),
        (subdivision_id, "Петрова Анна Ивановна", "ПАИ", "#22C55E"),
        (subdivision_id, "Сидоров Дмитрий Алексеевич", "СДА", "#EAB308"),
        (subdivision_id, "Морозова Елена Викторовна", "МЕВ", "#A855F7"),
    ]
    db.executemany(
        "INSERT INTO teachers (subdivision_id, full_name, short_name, color) VALUES (?, ?, ?, ?)",
        teachers,
    )

    subjects = [
        (subdivision_id, "Информатика", "ИНФ", "#3B82F6"),
        (subdivision_id, "Основы алгоритмизации и программирования", "ОАП", "#6366f1"),
        (subdivision_id, "Программирование", "ПРОГ", "#0ea5e9"),
        (subdivision_id, "Математика", "МАТ", "#22C55E"),
        (subdivision_id, "Физика", "ФИЗ", "#EAB308"),
        (subdivision_id, "Базы данных", "БД", "#A855F7"),
    ]
    db.executemany(
        "INSERT INTO subjects (subdivision_id, name, short_name, color) VALUES (?, ?, ?, ?)",
        subjects,
    )

    classrooms = [
        (subdivision_id, "305", "лаборатория", 25),
        (subdivision_id, "204", "лекционная", 30),
        (subdivision_id, "312", "лаборатория", 20),
    ]
    db.executemany(
        "INSERT INTO classrooms (subdivision_id, name, room_type, seats) VALUES (?, ?, ?, ?)",
        classrooms,
    )

    links = [
        (1, 1), (1, 2), (1, 3),
        (2, 4), (2, 5),
        (3, 3), (3, 6),
        (4, 1), (4, 6),
    ]
    db.executemany(
        "INSERT INTO teacher_subjects (teacher_id, subject_id) VALUES (?, ?)",
        links,
    )

    lessons = [
        # subdivision, week, weekday, period, group, teacher, subject, classroom, type
        (subdivision_id, 1, 1, 1, 1, 1, 1, 1, "Лекция"),
        (subdivision_id, 1, 1, 2, 1, 2, 4, 2, "Практика"),
        (subdivision_id, 1, 2, 1, 3, 4, 6, 1, "Лекция"),
        (subdivision_id, 2, 1, 1, 2, 3, 3, 3, "Лабораторная"),
        (subdivision_id, 2, 1, 3, 1, 1, 2, 1, "Практика"),
        (subdivision_id, 2, 3, 2, 4, 2, 5, 2, "Лекция"),
    ]
    db.executemany(
        """
        INSERT INTO lessons (
            subdivision_id, week, weekday, period, group_id, teacher_id, subject_id,
            classroom_id, lesson_type, note
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '')
        """,
        lessons,
    )


# Removed on startup. These passwords were shipped with the app.
_DEFAULT_CREDENTIALS = (
    ("admin", "admin"),
    ("teacher", "teacher"),
)


def remove_default_credentials(db):
    removed = 0
    rows = db.execute("SELECT id, username, password_hash FROM users").fetchall()
    for user_id, username, password_hash in rows:
        for known_user, known_password in _DEFAULT_CREDENTIALS:
            if username != known_user:
                continue
            if check_password_hash(password_hash, known_password):
                db.execute("DELETE FROM users WHERE id = ?", (user_id,))
                removed += 1
            break
    return removed


def remove_default_credentials_from_path(path):
    db = sqlite3.connect(path)
    try:
        removed = remove_default_credentials(db)
        db.commit()
        return removed
    finally:
        db.close()


def init_db(app):
    database_dir = os.path.dirname(os.path.abspath(app.config["DATABASE"]))
    os.makedirs(database_dir, exist_ok=True)

    db = sqlite3.connect(app.config["DATABASE"], timeout=30)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA busy_timeout = 30000")  # 30 seconds
        db.execute("PRAGMA journal_mode = WAL").fetchone()
        db.executescript(SCHEMA)
        _migrate_schema(db)
        removed = remove_default_credentials(db)
        if removed:
            app.logger.warning(
                "Removed %s account(s) that still had the built-in passwords",
                removed,
            )

        if app.config.get("SEED_DEMO_DATA"):
            _seed_demo_data(db)

        db.commit()
    finally:
        db.close()

    app.teardown_appcontext(close_db)


def get_db():
    if "db" not in g:
        # Increased timeout for containerized environment with WAL mode
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA busy_timeout = 30000")  # 30 seconds
        g.db.execute("PRAGMA journal_mode = WAL")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()
