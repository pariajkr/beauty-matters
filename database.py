import pymysql
from werkzeug.security import generate_password_hash

from config import DB_HOST, DB_USER, DB_PASSWORD, DB_NAME, DB_PORT
from config import ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_KEYWORD


def connect_database(use_database=True):
    options = {
        "host": DB_HOST,
        "user": DB_USER,
        "password": DB_PASSWORD,
        "port": DB_PORT,
        "cursorclass": pymysql.cursors.DictCursor
    }

    if use_database:
        options["database"] = DB_NAME

    return pymysql.connect(**options)


def add_column_if_missing(cursor, table_name, column_name, column_sql):
    try:
        cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}")
    except Exception:
        pass


def run_setup():
    db = connect_database(False)
    try:
        with db.cursor() as cursor:
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
        db.commit()
    finally:
        db.close()

    db = connect_database(True)
    try:
        with db.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    email VARCHAR(150) NOT NULL UNIQUE,
                    password_hash VARCHAR(255) NOT NULL,
                    keyword_hash VARCHAR(255) NOT NULL,
                    role VARCHAR(20) NOT NULL DEFAULT 'user',
                    failed_login_count INT DEFAULT 0,
                    locked_until DATETIME NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)

            add_column_if_missing(cursor, "users", "failed_login_count", "INT DEFAULT 0")
            add_column_if_missing(cursor, "users", "locked_until", "DATETIME NULL")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS posts (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_id INT NOT NULL,
                    text TEXT NOT NULL,
                    category VARCHAR(50) DEFAULT 'routine',
                    admin_note TEXT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            """)

            add_column_if_missing(cursor, "posts", "category", "VARCHAR(50) DEFAULT 'routine'")
            add_column_if_missing(cursor, "posts", "admin_note", "TEXT NULL")

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS codes (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_id INT NOT NULL,
                    code_hash VARCHAR(255) NOT NULL,
                    purpose VARCHAR(50) NOT NULL,
                    expires_at DATETIME NOT NULL,
                    used BOOLEAN DEFAULT FALSE,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_id INT NULL,
                    action VARCHAR(150) NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
                )
            """)


            try:
                cursor.execute("ALTER TABLE posts DROP COLUMN visibility")
            except Exception:
                pass


            try:
                cursor.execute("ALTER TABLE posts DROP COLUMN mood")
            except Exception:
                pass

            try:
                cursor.execute("ALTER TABLE posts DROP COLUMN visibility")
            except Exception:
                pass

            # Optional, explicit initial admin account. Never seed default credentials.
            if any((ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_KEYWORD)):
                if not all((ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_KEYWORD)):
                    raise ValueError("Set all three ADMIN_EMAIL, ADMIN_PASSWORD and ADMIN_KEYWORD variables.")
                if len(ADMIN_PASSWORD) < 8:
                    raise ValueError("ADMIN_PASSWORD must be at least 8 characters.")
                if len(ADMIN_KEYWORD) < 4 or ADMIN_KEYWORD.isdigit() or ADMIN_KEYWORD in {
                    "password", "admin", "keyword", "birthday", "name", "test", "qwerty"
                }:
                    raise ValueError("Choose a non-predictable ADMIN_KEYWORD.")
                cursor.execute("SELECT id, role FROM users WHERE email=%s", (ADMIN_EMAIL,))
                existing = cursor.fetchone()
                if not existing:
                    cursor.execute(
                        """
                        INSERT INTO users(name, email, password_hash, keyword_hash, role)
                        VALUES(%s, %s, %s, %s, %s)
                        """,
                        ("Admin", ADMIN_EMAIL, generate_password_hash(ADMIN_PASSWORD),
                         generate_password_hash(ADMIN_KEYWORD), "admin")
                    )
                    print("Initial admin created.")
                elif existing["role"] != "admin":
                    raise ValueError("ADMIN_EMAIL already belongs to a non-admin account.")
            else:
                print("Admin creation skipped: no admin credentials configured.")
        db.commit()
    finally:
        db.close()

    print("Database setup completed.")


if __name__ == "__main__":
    run_setup()
