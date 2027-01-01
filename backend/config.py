"""
Application Configuration
Loads environment variables and provides config classes for Flask app.
"""

import os
from datetime import timedelta
from dotenv import load_dotenv

env_path = os.path.join(os.path.dirname(__file__), ".env")
load_dotenv(env_path)


def _parse_cors_origins(raw_value: str, defaults: list[str]) -> list[str]:
    """Parse comma-separated CORS origins, rejecting wildcards."""
    if raw_value:
        origins = [
            origin.strip().rstrip("/")
            for origin in raw_value.split(",")
            if origin.strip() and origin.strip() != "*"
        ]
        if origins:
            return origins
    return defaults


class Config:
    """Base configuration class."""

    # Flask
    SECRET_KEY = os.getenv("SECRET_KEY", "change-this-in-production")
    DEBUG = False
    MAX_CONTENT_LENGTH = 100 * 1024 * 1024  # 100 MB limit
    FRONTEND_URL = os.getenv("FRONTEND_URL", "https://ndaconnect.nestdigital.com").rstrip("/")

    # MongoDB
    MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
    MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "alumni_portal")

    # JWT
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "jwt-change-this-in-production")
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(
        seconds=int(os.getenv("JWT_ACCESS_TOKEN_EXPIRES", 86400))
    )
    JWT_REFRESH_TOKEN_EXPIRES = timedelta(
        seconds=int(os.getenv("JWT_REFRESH_TOKEN_EXPIRES", 2592000))
    )
    JWT_TOKEN_LOCATION = ["headers"]
    JWT_HEADER_NAME = "Authorization"
    JWT_HEADER_TYPE = "Bearer"

    # Mail Settings
    MAIL_SERVER = os.getenv("MAIL_SERVER", "smtp.gmail.com")
    MAIL_PORT = int(os.getenv("MAIL_PORT", 587))
    MAIL_USE_TLS = os.getenv("MAIL_USE_TLS", "true").lower() == "true"
    MAIL_USERNAME = os.getenv("MAIL_USERNAME", "")
    MAIL_PASSWORD = os.getenv("MAIL_PASSWORD", "")
    MAIL_DEFAULT_SENDER = os.getenv("MAIL_DEFAULT_SENDER", "noreply@nestdigital.com")

    # Web Push (VAPID) Settings
    VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "")
    VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "")
    VAPID_CLAIMS_SUB = os.getenv("VAPID_CLAIMS_SUB", "mailto:ndaconnect@nestgroup.net")


class DevelopmentConfig(Config):
    """Development configuration."""
    DEBUG = True
    CORS_ALLOWED_ORIGINS = _parse_cors_origins(
        os.getenv("CORS_ALLOWED_ORIGINS", ""),
        [
            "http://localhost:5180",
            "http://127.0.0.1:5180",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "https://ndaconnect.nestdigital.com",
        ],
    )


class ProductionConfig(Config):
    """Production configuration."""
    DEBUG = False
    CORS_ALLOWED_ORIGINS = _parse_cors_origins(
        os.getenv("CORS_ALLOWED_ORIGINS", ""),
        ["https://ndaconnect.nestdigital.com"],
    )


config_by_name = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
}
