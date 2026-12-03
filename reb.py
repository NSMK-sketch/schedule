import sqlite3
import os

old_path = '/data/schedule.db'
new_path = '/data/schedule_new.db'

if os.path.exists(new_path):
    os.remove(new_path)

old_conn = sqlite3.connect(old_path)
new_conn = sqlite3.connect(new_path)

# Получаем список всех таблиц
tables = old_conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()

for table_name, create_sql in tables:
    if 'scope_old' in table_name:
        continue  # Пропускаем битые таблицы
    
    # Убираем любые ссылки на classrooms_scope_old в SQL
    create_sql = create_sql.replace('classrooms_scope_old', 'classrooms')
    
    # Создаём таблицу в новой базе
    try:
        new_conn.execute(create_sql)
    except Exception as e:
        print(f"Ошибка создания {table_name}: {e}")
        continue
    
    # Переносим данные
    try:
        rows = old_conn.execute(f"SELECT * FROM {table_name}").fetchall()
        if rows:
            # Получаем список колонок
            cols = [description[0] for description in old_conn.execute(f"SELECT * FROM {table_name} LIMIT 1").description]
            placeholders = ','.join(['?'] * len(cols))
            col_names = ', '.join(f'"{c}"' for c in cols)
            new_conn.executemany(f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders})", rows)
            print(f"  {table_name}: перенесено {len(rows)} записей")
    except Exception as e:
        print(f"  Ошибка переноса данных {table_name}: {e}")

new_conn.commit()
new_conn.close()
old_conn.close()
print("Готово! Новая база создана: /data/schedule_new.db")