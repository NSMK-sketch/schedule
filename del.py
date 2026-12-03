import sqlite3

db = sqlite3.connect('instance/schedule.db')
db.execute("PRAGMA foreign_keys = OFF")

# --- Очистка от предыдущих неудачных запусков ---
db.execute("DROP TABLE IF EXISTS lessons_tmp")
db.execute("DROP TABLE IF EXISTS draft_lessons_tmp")
# Если остались и другие временные таблицы — на всякий случай:
db.execute("DROP TABLE IF EXISTS classrooms_scope_old")
db.execute("DROP TABLE IF EXISTS groups_ref_scope_old")
db.execute("DROP TABLE IF EXISTS subjects_scope_old")
db.commit()
# -----------------------------------------------

# Пересоздаём lessons
db.execute("ALTER TABLE lessons RENAME TO lessons_tmp")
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
    id,
    COALESCE(subdivision_id, 1),
    COALESCE(group_id, 1),
    COALESCE(teacher_id, 1),
    teacher2_id,
    subject_id,
    classroom_id,
    classroom2_id,
    COALESCE(weekday, 1),
    COALESCE(period, 1),
    COALESCE(week, 1),
    COALESCE(lesson_type, 'Лекция'),
    COALESCE(note, '')
FROM lessons_tmp
""")
db.execute("DROP TABLE lessons_tmp")

# Пересоздаём draft_lessons
db.execute("ALTER TABLE draft_lessons RENAME TO draft_lessons_tmp")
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
    id,
    COALESCE(draft_id, 1),
    COALESCE(group_id, 1),
    COALESCE(teacher_id, 1),
    teacher2_id,
    subject_id,
    classroom_id,
    classroom2_id,
    COALESCE(weekday, 1),
    COALESCE(period, 1),
    COALESCE(week, 1),
    COALESCE(lesson_type, 'Лекция'),
    COALESCE(note, '')
FROM draft_lessons_tmp
""")
db.execute("DROP TABLE draft_lessons_tmp")

db.commit()
db.execute("PRAGMA foreign_keys = ON")
db.close()
print("Готово! Внешние ключи в lessons и draft_lessons исправлены, NULL заменены на значения по умолчанию.")