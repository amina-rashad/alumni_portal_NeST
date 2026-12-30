"""
Flask Application Factory
Initializes the Flask app, MongoDB, JWT, and CORS.
Registers all blueprints (route modules).
"""

import os
from flask import Flask, request
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from pymongo import MongoClient
from bson import ObjectId
import certifi

from config import config_by_name

class MongoJSONProvider(DefaultJSONProvider):
    def default(self, obj):
        if isinstance(obj, ObjectId):
            return str(obj)
        return super().default(obj)

# ── Global extensions ──
mongo_client = None
db = None
jwt = JWTManager()


def get_db():
    """Returns the MongoDB database instance."""
    return db


def create_app(config_name=None):
    """Application factory pattern."""
    global mongo_client, db

    if config_name is None:
        config_name = os.getenv("FLASK_ENV", "production").strip().lower()
    if config_name not in config_by_name:
        config_name = "production"

    app = Flask(__name__)
    app.json_provider_class = MongoJSONProvider
    app.json = MongoJSONProvider(app)
    app.config.from_object(config_by_name[config_name])
    app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500 MB Limit
    app.url_map.strict_slashes = False

    # ── CORS ── strict origin allowlist (no wildcard or arbitrary origin reflection)
    allowed_origins = app.config.get("CORS_ALLOWED_ORIGINS") or ["https://ndaconnect.nestdigital.com"]
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": allowed_origins,
                "methods": ["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                "allow_headers": ["Content-Type", "Authorization"],
                "supports_credentials": False,
            }
        },
        vary_header=True,
    )

    @app.after_request
    def _ensure_cors_vary_header(response):
        if request.path.startswith("/api") and (
            "Access-Control-Allow-Origin" in response.headers or "Origin" in request.headers
        ):
            response.vary.add("Origin")
        return response

    # ── JWT ──
    jwt.init_app(app)

    # ── MongoDB ──
    import certifi
    mongo_client = MongoClient(app.config["MONGO_URI"], tlsCAFile=certifi.where())
    db = mongo_client[app.config["MONGO_DB_NAME"]]

    # Create indexes for users collection
    with app.app_context():
        _ensure_indexes()

    # ── Register Blueprints ──
    from routes.auth import auth_bp
    from routes.users import users_bp
    from routes.health import health_bp
    from routes.courses import courses_bp
    from routes.jobs import jobs_bp
    from routes.admin import admin_bp
    from routes.events import events_bp
    from routes.applications import applications_bp
    from routes.social import social_bp
    from routes.notifications import notifications_bp
    from routes.assessments import assessments_bp
    from routes.recruiter import recruiter_bp
    from routes.course_manager import course_manager_bp

    from routes.insights import insights_bp
    from routes.recommendations import recommendations_bp
    from routes.reminders import reminders_bp

    app.register_blueprint(health_bp, url_prefix="/api")
    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(users_bp, url_prefix="/api/users")
    app.register_blueprint(courses_bp, url_prefix="/api/courses")
    app.register_blueprint(jobs_bp, url_prefix="/api/jobs")
    app.register_blueprint(admin_bp, url_prefix="/api/admin")
    app.register_blueprint(events_bp, url_prefix="/api/events")
    app.register_blueprint(applications_bp, url_prefix="/api/applications")
    app.register_blueprint(social_bp, url_prefix="/api/social")
    app.register_blueprint(notifications_bp, url_prefix="/api/notifications")
    app.register_blueprint(assessments_bp, url_prefix="/api/assessments")
    app.register_blueprint(recruiter_bp, url_prefix="/api/recruiter")
    app.register_blueprint(course_manager_bp, url_prefix="/api/course-manager")
    app.register_blueprint(insights_bp, url_prefix="/api/insights")
    app.register_blueprint(recommendations_bp, url_prefix="/api/recommendations")
    app.register_blueprint(reminders_bp, url_prefix="/api/reminders")

    return app


def _ensure_indexes():
    """Create MongoDB indexes on startup."""
    users = db["users"]
    users.create_index("email", unique=True)
    users.create_index("user_type")
    users.create_index("created_at")

    # Jobs
    db["jobs"].create_index("createdAt")
    db["jobs"].create_index("is_active")

    # Courses
    db["courses"].create_index("createdAt")

    # Events
    db["events"].create_index("date")

    # Applications (compound unique: one application per user per job)
    db["applications"].create_index([("user_id", 1), ("job_id", 1)], unique=True)

    # Notifications
    db["notifications"].create_index([("user_id", 1), ("created_at", -1)])

    # Posts
    db["posts"].create_index("created_at")

    # Distributed Rate Limits (auto-expiring TTL index)
    db["rate_limits"].create_index("expires_at", expireAfterSeconds=0)
    db["rate_limits"].create_index([("key", 1), ("created_at", 1)])
