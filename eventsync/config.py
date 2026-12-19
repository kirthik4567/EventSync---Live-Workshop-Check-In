import os
import secrets
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Never hard-code secrets. If SECRET_KEY is missing a random one is used
    # (sessions reset on restart) so no credential is ever committed.
    SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///eventsync.db")
    SQLALCHEMY_ENGINE_OPTIONS = {"connect_args": {"timeout": 30}}
    CODE_TTL_SECONDS = int(os.environ.get("CODE_TTL_SECONDS", "120"))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"  # set 1 on HTTPS deploy
    WTF_CSRF_ENABLED = True
