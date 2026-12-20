"""Configuration de l'application"""
import os
from datetime import timedelta


def _as_bool(value, default=False):
    """Convertir une variable d'environnement texte en booléen."""
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class Config:
    """Configuration de base"""
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    SQLALCHEMY_DATABASE_URI = os.environ.get('DATABASE_URL') or 'sqlite:///tracker.db'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    REQUIRE_DATABASE_URL = False

    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 300,
    }

    # Upload configuration
    UPLOAD_FOLDER = os.path.join("static", "uploads")
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "mp4", "webm", "mov"}
    UPLOAD_MAX_MB = int(os.environ.get("UPLOAD_MAX_MB", 16))
    MAX_CONTENT_LENGTH = UPLOAD_MAX_MB * 1024 * 1024

    # Cache des fichiers statiques servis par Flask (7 jours) : sans réglage,
    # Werkzeug répondait « no-cache » et chaque page rechargeait ses 25 fichiers.
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(days=7)

    # Email configuration
    MAIL_SERVER = os.environ.get('MAIL_SERVER', 'smtp.hostinger.com')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = _as_bool(os.environ.get('MAIL_USE_TLS'), True)
    MAIL_USE_SSL = _as_bool(os.environ.get('MAIL_USE_SSL'), False)
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    MAIL_DEFAULT_SENDER = os.environ.get('MAIL_DEFAULT_SENDER') or MAIL_USERNAME

    # Ollama configuration
    OLLAMA_BASE_URL = os.environ.get('OLLAMA_BASE_URL', 'http://127.0.0.1:11434')
    OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'llama3.2:1b')
    OLLAMA_TIMEOUT_SECONDS = int(os.environ.get('OLLAMA_TIMEOUT_SECONDS', 600))

    # Debrief vocal : service de transcription faster-whisper du Beelink
    # (conteneur exalquest-stt, voir stt-service/). Vide = fonction desactivee.
    STT_BASE_URL = os.environ.get('STT_BASE_URL', '')
    STT_TIMEOUT_SECONDS = int(os.environ.get('STT_TIMEOUT_SECONDS', 900))
    STT_MODEL_NAME = os.environ.get('STT_MODEL_NAME', 'large-v3-turbo')

    # Security
    WTF_CSRF_ENABLED = True
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "true").lower() == "true"
    SESSION_COOKIE_HTTPONLY = True
    PERMANENT_SESSION_LIFETIME = timedelta(days=int(os.environ.get('REMEMBER_ME_DAYS', 30)))

TEMPLATES_AUTO_RELOAD = True

class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_ECHO = False


class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_ECHO = False
    REQUIRE_DATABASE_URL = True


class PreprodConfig(ProductionConfig):
    """Préproduction: mêmes garanties que prod avec un nom d'environnement explicite."""
    DEBUG = False
    TESTING = False


config = {
    'development': DevelopmentConfig,
    'preprod': PreprodConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}
