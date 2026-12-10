"""
Security Remediation Test Suite for NDA Connect
Tests:
  1. Finding 2: Strict CORS Allowlist on /api/users/me and API endpoints
  2. Finding 3: Disposable Email Rejection, Normalization, and OTP/User Creation
"""

import os
import sys
import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone
from bson import ObjectId

# Ensure backend directory is on sys.path
BACKEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

from flask_jwt_extended import create_access_token
from utils.email_validation import (
    normalize_email,
    is_valid_email_format,
    is_disposable_email_domain,
    validate_email_address,
)
from utils.rate_limiter import reset_rate_limits


class InMemoryCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, *args, **kwargs):
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class InMemoryCollection:
    def __init__(self):
        self.docs = []

    def create_index(self, *args, **kwargs):
        return None

    def _matches(self, doc, query):
        if not query:
            return True
        for k, v in query.items():
            if k == "$or":
                if not any(self._matches(doc, subq) for subq in v):
                    return False
                continue
            val = doc.get(k)
            if isinstance(v, dict):
                if "$regex" in v:
                    import re
                    flags = re.IGNORECASE if "i" in v.get("$options", "") else 0
                    if not val or not re.search(v["$regex"], str(val), flags):
                        return False
                elif "$ne" in v:
                    if val == v["$ne"]:
                        return False
                elif "$gt" in v:
                    if val is None or val <= v["$gt"]:
                        return False
            else:
                if val != v:
                    return False
        return True

    def find_one(self, query=None, projection=None, sort=None):
        for doc in self.docs:
            if self._matches(doc, query or {}):
                return dict(doc)
        return None

    def find(self, query=None, projection=None):
        return InMemoryCursor([dict(d) for d in self.docs if self._matches(d, query or {})])

    def insert_one(self, doc):
        new_doc = dict(doc)
        if "_id" not in new_doc:
            new_doc["_id"] = ObjectId()
        self.docs.append(new_doc)
        res = MagicMock()
        res.inserted_id = new_doc["_id"]
        return res

    def update_one(self, query, update):
        for doc in self.docs:
            if self._matches(doc, query):
                if "$set" in update:
                    doc.update(update["$set"])
                if "$unset" in update:
                    for uk in update["$unset"]:
                        doc.pop(uk, None)
                if "$inc" in update:
                    for ik, iv in update["$inc"].items():
                        doc[ik] = doc.get(ik, 0) + iv
                return MagicMock(modified_count=1)
        return MagicMock(modified_count=0)

    def count_documents(self, query=None):
        return sum(1 for d in self.docs if self._matches(d, query or {}))


class InMemoryDB(dict):
    def __getitem__(self, name):
        if name not in self:
            self[name] = InMemoryCollection()
        return super().__getitem__(name)


def build_test_app(config_name="production"):
    fake_db = InMemoryDB()
    fake_client = MagicMock()
    fake_client.__getitem__.side_effect = lambda name: fake_db

    with patch("pymongo.MongoClient", return_value=fake_client):
        import app as app_module
        flask_app = app_module.create_app(config_name)
        app_module.db = fake_db
        return flask_app, fake_db


class TestEmailValidationUnit(unittest.TestCase):
    def test_disposable_domains_rejected(self):
        for addr in [
            "xolobe1462@meetincome.com",
            "XOLOBE1462@MEETINCOME.COM",
            "  temp@mailinator.com  ",
            "user@sub.yopmail.com",
            "foo@10minutemail.com",
        ]:
            ok, normalized, err, is_disp = validate_email_address(addr)
            self.assertFalse(ok, f"Expected {addr} to be rejected")
            self.assertTrue(is_disp, f"Expected {addr} to be flagged disposable")
            self.assertIsNotNone(err)
            self.assertEqual(normalized, addr.strip().lower())

    def test_legitimate_domains_allowed(self):
        for addr in [
            "alumni.user@gmail.com",
            "  Student.Name@OUTLOOK.COM ",
            "noble.mca2426@saintgits.org",
            "amina.rashad@nestgroup.net",
            "admin@nest.com",
        ]:
            ok, normalized, err, is_disp = validate_email_address(addr)
            self.assertTrue(ok, f"Expected {addr} to be allowed, got: {err}")
            self.assertFalse(is_disp)
            self.assertIsNone(err)
            self.assertEqual(normalized, addr.strip().lower())

    def test_invalid_formats_rejected(self):
        for addr in ["", "   ", "not-an-email", "user@.com", "user@domain..com", ".user@gmail.com"]:
            ok, _, err, is_disp = validate_email_address(addr)
            self.assertFalse(ok, f"Expected {addr!r} to be invalid")
            self.assertFalse(is_disp)
            self.assertIsNotNone(err)


class TestCorsAndSecurityEndpoints(unittest.TestCase):
    def setUp(self):
        reset_rate_limits()
        self.app, self.db = build_test_app("production")
        self.client = self.app.test_client()

        # Seed a test user and an admin user
        self.user_id = ObjectId()
        self.db["users"].insert_one({
            "_id": self.user_id,
            "full_name": "Test Alumni",
            "email": "test.alumni@gmail.com",
            "role": "user",
            "user_type": "Alumni",
            "is_active": True,
            "is_email_verified": True,
            "created_at": datetime.now(timezone.utc),
            "last_login": datetime.now(timezone.utc),
        })
        self.admin_id = ObjectId()
        self.db["users"].insert_one({
            "_id": self.admin_id,
            "full_name": "Super Admin",
            "email": "amina.rashad@nestgroup.net",
            "role": "super_admin",
            "user_type": "Staff",
            "is_active": True,
            "is_email_verified": True,
        })

        with self.app.app_context():
            self.user_token = create_access_token(
                identity=str(self.user_id),
                additional_claims={"role": "user", "email": "test.alumni@gmail.com", "user_type": "Alumni"},
            )
            self.admin_token = create_access_token(
                identity=str(self.admin_id),
                additional_claims={"role": "super_admin", "email": "amina.rashad@nestgroup.net", "user_type": "Staff"},
            )

    # ── CORS Tests (Finding 2) ──

    def test_cors_untrusted_origin_rejected_on_users_me(self):
        resp = self.client.get(
            "/api/users/me",
            headers={
                "Origin": "https://evil.example",
                "Authorization": f"Bearer {self.user_token}",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("Access-Control-Allow-Origin", resp.headers)

    def test_cors_untrusted_origin_preflight_rejected(self):
        resp = self.client.options(
            "/api/users/me",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        self.assertNotIn("Access-Control-Allow-Origin", resp.headers)

    def test_cors_approved_origin_preflight_allowed(self):
        resp = self.client.options(
            "/api/users/me",
            headers={
                "Origin": "https://ndaconnect.nestdigital.com",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Authorization",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "https://ndaconnect.nestdigital.com")
        self.assertIn("Origin", resp.headers.get("Vary", ""))

    def test_cors_approved_origin_allowed_on_users_me(self):
        resp = self.client.get(
            "/api/users/me",
            headers={
                "Origin": "https://ndaconnect.nestdigital.com",
                "Authorization": f"Bearer {self.user_token}",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.headers.get("Access-Control-Allow-Origin"), "https://ndaconnect.nestdigital.com")
        self.assertIn("Origin", resp.headers.get("Vary", ""))
        self.assertNotEqual(resp.headers.get("Access-Control-Allow-Credentials"), "true")

    def test_users_me_unauthenticated_returns_401(self):
        resp = self.client.get("/api/users/me")
        self.assertEqual(resp.status_code, 401)
        data = resp.get_json() or {}
        self.assertNotIn("email", str(data))

    def test_cors_untrusted_origin_rejected_across_other_endpoints(self):
        resp = self.client.get(
            "/api/admin/users",
            headers={
                "Origin": "https://attacker.com",
                "Authorization": f"Bearer {self.admin_token}",
            },
        )
        self.assertNotIn("Access-Control-Allow-Origin", resp.headers)

    # ── Disposable Email & User Creation Tests (Finding 3) ──

    def test_admin_create_user_rejects_disposable_email(self):
        resp = self.client.post(
            "/api/admin/users",
            json={
                "full_name": "Temp User",
                "email": "xolobe1462@meetincome.com",
                "password": "Password123!",
                "user_type": "Alumni",
                "role": "user",
            },
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp.status_code, 400)
        data = resp.get_json()
        self.assertFalse(data["success"])
        self.assertEqual(data.get("code"), "DISPOSABLE_EMAIL")
        self.assertIsNone(self.db["users"].find_one({"email": "xolobe1462@meetincome.com"}))

    def test_admin_check_email_flags_disposable_email(self):
        resp = self.client.get(
            "/api/admin/check-email?email=xolobe1462@meetincome.com",
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()["data"]
        self.assertFalse(data["valid_format"])
        self.assertTrue(data["is_disposable"])
        self.assertFalse(data["exists"])

    def test_admin_create_user_allows_legitimate_emails_and_normalizes(self):
        cases = [
            ("  Legit.Gmail@GMAIL.COM  ", "legit.gmail@gmail.com", "Alumni"),
            ("legit.outlook@outlook.com", "legit.outlook@outlook.com", "Applicant"),
            ("student.college@saintgits.org", "student.college@saintgits.org", "IV Student"),
        ]
        for raw_email, expected_email, u_type in cases:
            resp = self.client.post(
                "/api/admin/users",
                json={
                    "full_name": "Valid User",
                    "email": raw_email,
                    "password": "Password123!",
                    "user_type": u_type,
                    "role": "user",
                },
                headers={"Authorization": f"Bearer {self.admin_token}"},
            )
            self.assertEqual(resp.status_code, 201, f"Failed for {raw_email}: {resp.get_json()}")
            created = self.db["users"].find_one({"email": expected_email})
            self.assertIsNotNone(created)

    def test_admin_create_user_rejects_duplicate_and_invalid_email(self):
        # Duplicate
        resp_dup = self.client.post(
            "/api/admin/users",
            json={
                "full_name": "Dup User",
                "email": "  TEST.ALUMNI@GMAIL.COM ",
                "password": "Password123!",
                "user_type": "Alumni",
                "role": "user",
            },
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp_dup.status_code, 409)
        self.assertEqual(resp_dup.get_json().get("code"), "DUPLICATE_EMAIL")

        # Invalid format
        resp_bad = self.client.post(
            "/api/admin/users",
            json={
                "full_name": "Bad Email",
                "email": "not-an-email",
                "password": "Password123!",
                "user_type": "Alumni",
                "role": "user",
            },
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp_bad.status_code, 400)
        self.assertEqual(resp_bad.get_json().get("code"), "INVALID_EMAIL")

    def test_admin_bulk_add_skips_disposable_and_adds_legitimate(self):
        resp = self.client.post(
            "/api/admin/users/bulk-add",
            json={
                "filename": "test_import.xlsx",
                "users": [
                    {"full_name": "Disposable One", "email": "abc@meetincome.com", "user_type": "Alumni"},
                    {"full_name": "Valid Alumni", "email": "valid.bulk@gmail.com", "user_type": "Alumni"},
                ],
            },
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.get_json()["data"]
        self.assertEqual(data["added_count"], 1)
        self.assertEqual(data["skipped_count"], 1)
        self.assertIsNone(self.db["users"].find_one({"email": "abc@meetincome.com"}))
        self.assertIsNotNone(self.db["users"].find_one({"email": "valid.bulk@gmail.com"}))

    def test_admin_update_user_rejects_disposable_email(self):
        resp = self.client.patch(
            f"/api/admin/users/{self.user_id}",
            json={"email": "newtemp@mailinator.com"},
            headers={"Authorization": f"Bearer {self.admin_token}"},
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.get_json().get("code"), "DISPOSABLE_EMAIL")

    def test_auth_register_and_send_otp_reject_disposable_email(self):
        reg_resp = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Disposable Reg",
                "email": "xolobe1462@meetincome.com",
                "password": "Password123",
                "phone": "9876543210",
                "user_type": "Applicant",
                "batch": "2026",
                "specialization": "CS",
            },
        )
        self.assertEqual(reg_resp.status_code, 422)

        otp_resp = self.client.post(
            "/api/auth/send-otp",
            json={"email": "xolobe1462@meetincome.com"},
        )
        self.assertEqual(otp_resp.status_code, 400)
        self.assertEqual(otp_resp.get_json().get("code"), "DISPOSABLE_EMAIL")

    @patch("routes.auth.send_email", return_value=True)
    def test_auth_send_otp_and_unverified_registration_flow(self, _mock_mail):
        # Register legitimate unverified user
        reg_resp = self.client.post(
            "/api/auth/register",
            json={
                "full_name": "Legit Unverified",
                "email": "unverified.student@gmail.com",
                "password": "Password123",
                "phone": "9876543210",
                "user_type": "Alumni",
                "batch": "2026",
                "specialization": "CS",
            },
        )
        self.assertEqual(reg_resp.status_code, 201)
        created = self.db["users"].find_one({"email": "unverified.student@gmail.com"})
        self.assertFalse(created["is_email_verified"])

        # Request OTP and verify
        otp_resp = self.client.post(
            "/api/auth/send-otp",
            json={"email": "unverified.student@gmail.com"},
        )
        self.assertEqual(otp_resp.status_code, 200)
        updated = self.db["users"].find_one({"email": "unverified.student@gmail.com"})
        otp_code = updated.get("otp_code")
        self.assertTrue(otp_code)

        verify_resp = self.client.post(
            "/api/auth/login-otp",
            json={"email": "unverified.student@gmail.com", "otp": otp_code},
        )
        self.assertEqual(verify_resp.status_code, 200)
        verified_user = self.db["users"].find_one({"email": "unverified.student@gmail.com"})
        self.assertTrue(verified_user["is_email_verified"])

    def test_send_otp_rate_limiting(self):
        # Exceed 20 requests/min from same IP
        last_status = None
        for i in range(22):
            resp = self.client.post(
                "/api/auth/send-otp",
                json={"email": f"bad{i}@meetincome.com"},
            )
            last_status = resp.status_code
        self.assertEqual(last_status, 429)


if __name__ == "__main__":
    unittest.main(verbosity=2)
