"""Load local runtime settings from the environment or an untracked .env file."""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

DB_HOST = os.getenv("DB_HOST", "localhost")
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME = os.getenv("DB_NAME", "beautymatters")
DB_PORT = int(os.getenv("DB_PORT", "3306"))
if not re.fullmatch(r"[A-Za-z0-9_]+", DB_NAME):
    raise ValueError("DB_NAME must contain only letters, numbers and underscores.")

SESSION_SECRET = os.getenv("FLASK_SECRET_KEY", "")
COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_EMAIL = os.getenv("SMTP_EMAIL", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_KEYWORD = os.getenv("ADMIN_KEYWORD", "").strip().lower()
