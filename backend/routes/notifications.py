"""
Notifications Routes
Handles user notifications for events, jobs, social interactions.
"""

import json
from datetime import datetime, timezone
from bson import ObjectId
from flask import Blueprint, jsonify, request, current_app, has_app_context
from flask_jwt_extended import get_jwt_identity, jwt_required

from app import get_db
from utils.date_helpers import format_datetime_utc

notifications_bp = Blueprint("notifications", __name__)


def _serialize_notification(n: dict, db=None, current_user_role=None) -> dict:
    link = n.get("link")
    if link and current_user_role:
        if current_user_role == "event_manager":
            if link in ("/community", "/dashboard/activity", "/feed", "/community-feed"):
                link = "/event-manager/community-feed"
            elif link == "/events":
                link = "/event-manager/events"
        elif current_user_role == "recruiter":
            if link in ("/community", "/dashboard/activity", "/feed", "/community-feed"):
                link = "/recruiter/community-feed"
        else:
            if link == "/community":
                link = "/dashboard/activity"

    return {
        "id": str(n["_id"]),
        "type": n.get("type", "info"),  # info | job | event | social | system
        "title": n.get("title", ""),
        "message": n.get("message", ""),
        "is_read": n.get("is_read", False),
        "link": link,
        "created_at": format_datetime_utc(n.get("created_at")),
    }


# ── Get My Notifications ──

@notifications_bp.route("/", methods=["GET"])
@jwt_required()
def get_notifications():
    """Get all notifications for the current user."""
    user_id = get_jwt_identity()
    db = get_db()
    
    # Query current user
    user_role = None
    is_applicant = False
    target_oid = None
    try:
        user = db["users"].find_one({"_id": ObjectId(user_id)})
    except Exception:
        user = None
    if not user:
        user = db["users"].find_one({"$or": [{"email": str(user_id).strip().lower()}, {"emp_id": str(user_id)}]})
        
    if user:
        user_role = (user.get("role") or "").strip().lower()
        user_type = (user.get("user_type") or "").strip().lower()
        is_applicant = (user_type == "applicant" or user_role == "applicant")
        target_oid = user["_id"]
    else:
        try:
            target_oid = ObjectId(user_id)
        except Exception:
            target_oid = user_id

    page = int(request.args.get("page", 1))
    per_page = int(request.args.get("per_page", 30))
    skip = (page - 1) * per_page

    query = {"user_id": target_oid}
    if is_applicant:
        # Applicants ONLY receive career timeline and job-related notifications
        query["type"] = {"$nin": ["event", "course", "social"]}
        query["$or"] = [
            {"type": {"$in": ["job", "career", "application", "timeline"]}},
            {"title": {"$regex": r"(job|career|hiring|opportunity|application|interview|shortlist|offer|timeline|status)", "$options": "i"}},
            {"link": {"$regex": r"^/(jobs|applications)", "$options": "i"}}
        ]

    notifs_cursor = db["notifications"].find(query).sort("created_at", -1).skip(skip).limit(per_page)
    notifs_list = [_serialize_notification(n, db, user_role) for n in notifs_cursor]

    # Count unread matching the same strict query
    unread_count = db["notifications"].count_documents({
        **query,
        "is_read": False
    })

    return jsonify({
        "success": True,
        "data": {
            "notifications": notifs_list,
            "unread_count": unread_count,
        }
    }), 200


@notifications_bp.route("/test", methods=["POST"])
@jwt_required()
def test_notification():
    """Send a test notification to the current user."""
    user_id = get_jwt_identity()
    db = get_db()
    
    create_notification(
        db,
        user_id=user_id,
        type_str="system",
        title="Test Notification",
        message="If you see this, the notification system is working correctly!",
        link="/dashboard"
    )
    
    return jsonify({"success": True, "message": "Test notification sent."}), 200


# ── Mark as Read ──

@notifications_bp.route("/<notification_id>/read", methods=["PATCH"])
@jwt_required()
def mark_as_read(notification_id):
    """Mark a single notification as read."""
    user_id = get_jwt_identity()
    db = get_db()

    db["notifications"].update_one(
        {"_id": ObjectId(notification_id), "user_id": ObjectId(user_id)},
        {"$set": {"is_read": True}}
    )

    return jsonify({"success": True, "message": "Notification marked as read."}), 200


# ── Mark All as Read ──

@notifications_bp.route("/read-all", methods=["PATCH"])
@jwt_required()
def mark_all_as_read():
    """Mark all notifications as read for the current user."""
    user_id = get_jwt_identity()
    db = get_db()

    result = db["notifications"].update_many(
        {"user_id": ObjectId(user_id), "is_read": False},
        {"$set": {"is_read": True}}
    )

    return jsonify({
        "success": True,
        "message": f"{result.modified_count} notifications marked as read."
    }), 200


# ── Delete Notifications ──

@notifications_bp.route("/<notification_id>", methods=["DELETE"])
@jwt_required()
def delete_notification(notification_id):
    """Delete a single notification."""
    user_id = get_jwt_identity()
    db = get_db()
    db["notifications"].delete_one({
        "_id": ObjectId(notification_id),
        "user_id": ObjectId(user_id)
    })
    return jsonify({"success": True, "message": "Notification deleted."}), 200

@notifications_bp.route("/all", methods=["DELETE"])
@jwt_required()
def delete_all_notifications():
    """Delete all notifications for the current user."""
    user_id = get_jwt_identity()
    db = get_db()
    result = db["notifications"].delete_many({"user_id": ObjectId(user_id)})
    return jsonify({
        "success": True, 
        "message": f"Successfully deleted {result.deleted_count} notifications."
    }), 200


# ── Web Push Subscriptions (Applicant Background / Logged-out Notifications) ──

@notifications_bp.route("/push/vapid-public-key", methods=["GET"])
def get_vapid_public_key():
    """Return the VAPID public key for browser Web Push subscription."""
    public_key = current_app.config.get("VAPID_PUBLIC_KEY", "")
    return jsonify({
        "success": True,
        "data": {"public_key": public_key},
    }), 200


@notifications_bp.route("/push/subscribe", methods=["POST"])
@jwt_required()
def subscribe_push():
    """Save a browser Web Push subscription for the current user."""
    user_id = get_jwt_identity()
    data = request.get_json() or {}
    endpoint = data.get("endpoint")
    keys = data.get("keys") or {}

    if not endpoint or not keys.get("p256dh") or not keys.get("auth"):
        return jsonify({"success": False, "message": "Invalid push subscription payload."}), 400

    db = get_db()
    user = db["users"].find_one({"_id": ObjectId(user_id)})
    user_type = str((user or {}).get("user_type") or "").strip().lower()
    user_role = str((user or {}).get("role") or "").strip().lower()
    is_applicant = user_type == "applicant" or user_role == "applicant"

    db["push_subscriptions"].update_one(
        {"endpoint": endpoint},
        {
            "$set": {
                "user_id": ObjectId(user_id),
                "endpoint": endpoint,
                "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
                "is_applicant": is_applicant,
                "updated_at": datetime.now(timezone.utc),
            }
        },
        upsert=True,
    )
    return jsonify({"success": True, "message": "Push subscription saved."}), 200


@notifications_bp.route("/push/unsubscribe", methods=["POST"])
@jwt_required()
def unsubscribe_push():
    """Remove a browser Web Push subscription."""
    user_id = get_jwt_identity()
    data = request.get_json() or {}
    endpoint = data.get("endpoint")
    if not endpoint:
        return jsonify({"success": False, "message": "endpoint is required."}), 400

    db = get_db()
    db["push_subscriptions"].delete_one({"user_id": ObjectId(user_id), "endpoint": endpoint})
    return jsonify({"success": True, "message": "Push subscription removed."}), 200


def _send_web_push_to_applicant(db, target_user, title, message, link=None):
    """Send Web Push notifications to all registered browsers for an applicant."""
    if not target_user:
        return
    u_type = str(target_user.get("user_type") or "").strip().lower()
    u_role = str(target_user.get("role") or "").strip().lower()
    if u_type != "applicant" and u_role != "applicant":
        return

    if not has_app_context():
        return

    vapid_private = current_app.config.get("VAPID_PRIVATE_KEY")
    vapid_sub = current_app.config.get("VAPID_CLAIMS_SUB", "mailto:ndaconnect@nestgroup.net")
    if not vapid_private:
        return

    try:
        from pywebpush import webpush, WebPushException
    except ImportError:
        return

    subs = list(db["push_subscriptions"].find({"user_id": target_user["_id"]}))
    if not subs:
        return

    payload = json.dumps({
        "title": title,
        "body": message,
        "link": link or "/notifications",
    })

    for sub in subs:
        try:
            webpush(
                subscription_info={
                    "endpoint": sub["endpoint"],
                    "keys": sub["keys"],
                },
                data=payload,
                vapid_private_key=vapid_private,
                vapid_claims={"sub": vapid_sub},
            )
        except WebPushException as exc:
            if getattr(exc, "response", None) is not None and exc.response.status_code in (404, 410):
                db["push_subscriptions"].delete_one({"_id": sub["_id"]})
        except Exception as err:
            print(f"Web Push send error: {err}")


# ── Utility: Create Notification (for internal use by other modules) ──

def create_notification(db, user_id, type_str, title, message, link=None):
    """Helper function to create a notification (called from other routes)."""
    target_user = None
    try:
        target_user = db["users"].find_one({"_id": ObjectId(user_id) if isinstance(user_id, str) else user_id})
    except Exception:
        target_user = None

    # If recipient is an Applicant, strictly enforce job & career timeline notifications only
    if target_user:
        u_type = str(target_user.get("user_type") or "").strip().lower()
        u_role = str(target_user.get("role") or "").strip().lower()
        if u_type == "applicant" or u_role == "applicant":
            # Exclude courses, events, and community social feed
            if type_str in ("event", "course", "social"):
                return None
            combined_text = f"{title} {message} {link or ''}".lower()
            is_job_career_related = any(kw in combined_text for kw in (
                "job", "career", "hiring", "opportunity", "application",
                "interview", "shortlist", "offer", "timeline", "status", "candidate", "resume"
            ))
            if not is_job_career_related and type_str not in ("job", "career", "application", "timeline"):
                return None

    # Dynamic path mapping based on user role to ensure managers stay inside their panels!
    mapped_link = link
    if link and target_user:
        try:
            role = target_user.get("role")
            if role == "event_manager":
                if link in ("/community", "/dashboard/activity", "/feed", "/community-feed"):
                    mapped_link = "/event-manager/community-feed"
                elif link == "/events":
                    mapped_link = "/event-manager/events"
            elif role == "recruiter":
                if link in ("/community", "/dashboard/activity", "/feed", "/community-feed"):
                    mapped_link = "/recruiter/community-feed"
            else:
                if link == "/community":
                    mapped_link = "/dashboard/activity"
        except Exception as err:
            print(f"Error mapping notification link: {err}")

    doc = {
        "user_id": ObjectId(user_id) if isinstance(user_id, str) else user_id,
        "type": type_str,
        "title": title,
        "message": message,
        "link": mapped_link,
        "is_read": False,
        "created_at": datetime.now(timezone.utc),
    }
    db["notifications"].insert_one(doc)
    _send_web_push_to_applicant(db, target_user, title, message, mapped_link)
