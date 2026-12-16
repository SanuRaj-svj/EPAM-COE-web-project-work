from datetime import datetime, timedelta, timezone
from io import StringIO
import uuid
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.contrib.auth.hashers import make_password
from django.core.management import call_command
from django.core.management.base import CommandError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
import jwt
from rest_framework.test import APIClient


class _FakeResponse:
    def __init__(self, data):
        self.data = data


class _FakeQuery:
    def __init__(self, table_name, tables):
        self.table_name = table_name
        self.tables = tables
        self.filters = {}
        self.order_col = None
        self.order_desc = False
        self.mode = "select"
        self.payload = None

    def select(self, *_args):
        self.mode = "select"
        return self

    def insert(self, payload):
        self.mode = "insert"
        self.payload = dict(payload)
        return self

    def update(self, payload):
        self.mode = "update"
        self.payload = dict(payload)
        return self

    def delete(self):
        self.mode = "delete"
        return self

    def eq(self, key, value):
        self.filters[key] = value
        return self

    def order(self, col, desc=False):
        self.order_col = col
        self.order_desc = desc
        return self

    def _matches(self, row):
        return all(str(row.get(k)) == str(v) for k, v in self.filters.items())

    def execute(self):
        rows = self.tables.setdefault(self.table_name, [])
        now_iso = datetime.now(timezone.utc).isoformat()

        if self.mode == "insert":
            record = dict(self.payload)
            if self.table_name == "reviewers":
                record.setdefault("reviewer_id", str(uuid.uuid4()))
                record.setdefault("role", "REVIEWER")
                record.setdefault("account_status", "ACTIVE")
            elif self.table_name == "reviewer_invitations":
                record.setdefault("invitation_id", str(uuid.uuid4()))
                record.setdefault("status", "PENDING")
            elif self.table_name == "reviewer_refresh_tokens":
                record.setdefault("token_id", str(uuid.uuid4()))
                record.setdefault("revoked_at", None)
            record.setdefault("created_at", now_iso)
            record.setdefault("updated_at", now_iso)
            rows.append(record)
            return _FakeResponse([dict(record)])

        if self.mode == "update":
            updated = []
            for idx, row in enumerate(rows):
                if self._matches(row):
                    rows[idx] = {**row, **self.payload}
                    updated.append(dict(rows[idx]))
            return _FakeResponse(updated)

        if self.mode == "delete":
            kept = []
            removed = []
            for row in rows:
                if self._matches(row):
                    removed.append(dict(row))
                else:
                    kept.append(row)
            self.tables[self.table_name] = kept
            return _FakeResponse(removed)

        matched = [dict(row) for row in rows if self._matches(row)]
        if self.order_col:
            matched.sort(
                key=lambda r: str(r.get(self.order_col) or ""),
                reverse=self.order_desc,
            )
        return _FakeResponse(matched)


class _FakeSupabase:
    def __init__(self, initial_tables=None):
        self.tables = {
            "reviewers": [],
            "reviewer_invitations": [],
            "reviewer_refresh_tokens": [],
            "claims_cases": [],
            "claim_documents": [],
        }
        if initial_tables:
            for key, value in initial_tables.items():
                self.tables[key] = [dict(item) for item in value]

    def table(self, name):
        return _FakeQuery(name, self.tables)


class AuthApiTests(SimpleTestCase):
    def setUp(self):
        self.sb = _FakeSupabase()
        self.admin_id = str(uuid.uuid4())
        self.sb.tables["reviewers"].append(
            {
                "reviewer_id": self.admin_id,
                "official_email": "admin@claimreview.org",
                "password_hash": make_password("AdminPass!2026"),
                "full_name": "System Admin",
                "contact_number": "+15550100001",
                "organization_name": "ClaimReview HQ",
                "department": "Operations",
                "employee_id": "ADM-01",
                "role": "ADMIN",
                "account_status": "ACTIVE",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )

        self.patch_auth_views = patch("auth_api.views.get_primary_client", return_value=self.sb)
        self.patch_auth_backend = patch("auth_api.authentication.get_primary_client", return_value=self.sb)
        self.patch_cmd = patch(
            "auth_api.management.commands.create_admin_reviewer.get_primary_client",
            return_value=self.sb,
        )
        self.patch_auth_views.start()
        self.patch_auth_backend.start()
        self.patch_cmd.start()
        self.addCleanup(self.patch_auth_views.stop)
        self.addCleanup(self.patch_auth_backend.stop)
        self.addCleanup(self.patch_cmd.stop)
        cache.clear()
        self.addCleanup(cache.clear)

        self.client = APIClient(enforce_csrf_checks=True)

    def _get_csrf(self, client=None):
        target = client or self.client
        resp = target.get("/api/auth/csrf/")
        self.assertEqual(resp.status_code, 200)
        return resp.cookies["csrftoken"].value

    def _login(self, email, password, client=None):
        target = client or self.client
        csrf = self._get_csrf(target)
        return target.post(
            "/api/auth/login/",
            {"official_email": email, "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    def test_csrf_required_on_login(self):
        resp = self.client.post(
            "/api/auth/login/",
            {"official_email": "admin@claimreview.org", "password": "AdminPass!2026"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_admin_invite_and_strict_reviewer_registration_flow(self):
        # 1. Admin signs in -> HttpOnly cookies set
        login_resp = self._login("admin@claimreview.org", "AdminPass!2026")
        self.assertEqual(login_resp.status_code, 200)
        self.assertIn("claimreview_access", login_resp.cookies)
        self.assertIn("claimreview_refresh", login_resp.cookies)
        self.assertTrue(login_resp.cookies["claimreview_access"]["httponly"])
        self.assertTrue(login_resp.cookies["claimreview_refresh"]["httponly"])
        self.assertNotIn("password_hash", login_resp.data["reviewer"])

        # 2. Admin creates an invitation
        csrf = self._get_csrf()
        invite_resp = self.client.post(
            "/api/auth/admin/invitations/",
            {
                "official_email": "reviewer@hospital.org",
                "organization_name": "Metro Health",
                "department": "Medical Claims",
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(invite_resp.status_code, 201)
        invite_token = invite_resp.data["invite_token"]
        self.assertTrue(invite_token)

        # 3. Unauthenticated reviewer verifies the invitation
        anon_client = APIClient(enforce_csrf_checks=True)
        verify_resp = anon_client.get(f"/api/auth/invitations/verify/?token={invite_token}")
        self.assertEqual(verify_resp.status_code, 200)
        self.assertEqual(verify_resp.data["invitation"]["official_email"], "reviewer@hospital.org")

        # 4. Registration fails if email does not match invited email
        anon_csrf = self._get_csrf(anon_client)
        mismatch_resp = anon_client.post(
            "/api/auth/register/",
            {
                "invite_token": invite_token,
                "full_name": "Dr. Priya Nair",
                "official_email": "other@hospital.org",
                "contact_number": "+15551234567",
                "organization_name": "Metro Health",
                "department": "Medical Claims",
                "password": "StrongPassword!99",
                "confirm_password": "StrongPassword!99",
            },
            format="json",
            HTTP_X_CSRFTOKEN=anon_csrf,
        )
        self.assertEqual(mismatch_resp.status_code, 403)
        self.assertEqual(mismatch_resp.data["status"], "INVITATION_EMAIL_MISMATCH")

        # 5. Registration succeeds with matching email and valid payload
        reg_resp = anon_client.post(
            "/api/auth/register/",
            {
                "invite_token": invite_token,
                "full_name": "Dr. Priya Nair",
                "official_email": "reviewer@hospital.org",
                "contact_number": "+15551234567",
                "organization_name": "Metro Health",
                "department": "Medical Claims",
                "employee_id": "EMP-709",
                "password": "StrongPassword!99",
                "confirm_password": "StrongPassword!99",
            },
            format="json",
            HTTP_X_CSRFTOKEN=anon_csrf,
        )
        self.assertEqual(reg_resp.status_code, 201)
        self.assertEqual(reg_resp.data["reviewer"]["account_status"], "ACTIVE")
        self.assertEqual(reg_resp.data["reviewer"]["role"], "REVIEWER")
        self.assertEqual(reg_resp.data["reviewer"]["employee_id"], "EMP-709")

        # 6. Single-use check: same invite token cannot be reused
        reuse_invite_resp = anon_client.get(f"/api/auth/invitations/verify/?token={invite_token}")
        self.assertEqual(reuse_invite_resp.status_code, 409)

        # 7. New reviewer can log in and hit /api/auth/me/
        rev_login = self._login("reviewer@hospital.org", "StrongPassword!99", client=anon_client)
        self.assertEqual(rev_login.status_code, 200)
        me_resp = anon_client.get("/api/auth/me/")
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.data["reviewer"]["full_name"], "Dr. Priya Nair")

        # 8. Regular reviewer cannot access admin endpoints
        forbidden_admin = anon_client.get("/api/auth/admin/reviewers/")
        self.assertEqual(forbidden_admin.status_code, 403)

    def test_refresh_token_rotation_and_reuse_detection_and_logout(self):
        login_resp = self._login("admin@claimreview.org", "AdminPass!2026")
        self.assertEqual(login_resp.status_code, 200)
        old_refresh = login_resp.cookies["claimreview_refresh"].value

        csrf = self._get_csrf()
        refresh_resp = self.client.post("/api/auth/refresh/", {}, format="json", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(refresh_resp.status_code, 200)
        new_refresh = refresh_resp.cookies["claimreview_refresh"].value
        self.assertNotEqual(old_refresh, new_refresh)

        # Replaying old refresh token revokes the entire family
        replay_client = APIClient(enforce_csrf_checks=True)
        replay_csrf = self._get_csrf(replay_client)
        replay_client.cookies["claimreview_refresh"] = old_refresh
        replay_resp = replay_client.post(
            "/api/auth/refresh/", {}, format="json", HTTP_X_CSRFTOKEN=replay_csrf
        )
        self.assertEqual(replay_resp.status_code, 401)
        self.assertEqual(replay_resp.data["status"], "REFRESH_TOKEN_REUSED")

        # Family is revoked, so even new_refresh is now rejected
        csrf2 = self._get_csrf()
        after_reuse = self.client.post("/api/auth/refresh/", {}, format="json", HTTP_X_CSRFTOKEN=csrf2)
        self.assertEqual(after_reuse.status_code, 401)

        # Fresh login + logout revokes and clears cookies
        self._login("admin@claimreview.org", "AdminPass!2026")
        csrf3 = self._get_csrf()
        logout_resp = self.client.post("/api/auth/logout/", {}, format="json", HTTP_X_CSRFTOKEN=csrf3)
        self.assertEqual(logout_resp.status_code, 200)
        self.assertEqual(logout_resp.cookies["claimreview_access"].value, "")
        self.assertEqual(logout_resp.cookies["claimreview_refresh"].value, "")

    def test_admin_can_suspend_and_activate_reviewer_and_revoke_invitation(self):
        reviewer_id = str(uuid.uuid4())
        self.sb.tables["reviewers"].append(
            {
                "reviewer_id": reviewer_id,
                "official_email": "suspended@hospital.org",
                "password_hash": make_password("StrongPassword!99"),
                "full_name": "Alex Morgan",
                "contact_number": "+15559990000",
                "organization_name": "Metro Health",
                "department": "Cardiology",
                "employee_id": None,
                "role": "REVIEWER",
                "account_status": "ACTIVE",
                "created_at": datetime.now(timezone.utc).isoformat(),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
        )

        self._login("admin@claimreview.org", "AdminPass!2026")
        csrf = self._get_csrf()

        # Suspend reviewer
        suspend_resp = self.client.patch(
            f"/api/auth/admin/reviewers/{reviewer_id}/status/",
            {"account_status": "SUSPENDED"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(suspend_resp.status_code, 200)
        self.assertEqual(suspend_resp.data["reviewer"]["account_status"], "SUSPENDED")

        # Suspended reviewer login blocked
        blocked = self._login("suspended@hospital.org", "StrongPassword!99", client=APIClient(enforce_csrf_checks=True))
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.data["status"], "ACCOUNT_SUSPENDED")

        # Reactivate reviewer
        activate_resp = self.client.patch(
            f"/api/auth/admin/reviewers/{reviewer_id}/status/",
            {"account_status": "ACTIVE"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(activate_resp.status_code, 200)
        self.assertEqual(activate_resp.data["reviewer"]["account_status"], "ACTIVE")

        # Create & revoke invitation
        inv = self.client.post(
            "/api/auth/admin/invitations/",
            {"official_email": "revoked@hospital.org"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        inv_id = inv.data["invitation"]["invitation_id"]
        token = inv.data["invite_token"]
        rev_resp = self.client.post(
            f"/api/auth/admin/invitations/{inv_id}/revoke/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(rev_resp.status_code, 200)
        self.assertEqual(rev_resp.data["invitation"]["status"], "REVOKED")

        verify_revoked = APIClient().get(f"/api/auth/invitations/verify/?token={token}")
        self.assertEqual(verify_revoked.status_code, 403)

    def test_expired_invitation_is_rejected(self):
        self._login("admin@claimreview.org", "AdminPass!2026")
        csrf = self._get_csrf()
        inv = self.client.post(
            "/api/auth/admin/invitations/",
            {"official_email": "late@hospital.org"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        token = inv.data["invite_token"]
        inv_id = inv.data["invitation"]["invitation_id"]
        for row in self.sb.tables["reviewer_invitations"]:
            if row["invitation_id"] == inv_id:
                row["expires_at"] = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()

        verify_resp = APIClient().get(f"/api/auth/invitations/verify/?token={token}")
        self.assertEqual(verify_resp.status_code, 410)
        self.assertEqual(verify_resp.data["status"], "INVITATION_EXPIRED")

    def test_cli_create_admin_reviewer_bootstraps_and_prevents_duplicates(self):
        out = StringIO()
        call_command(
            "create_admin_reviewer",
            email="bootstrap-admin@claimreview.org",
            full_name="Bootstrap Admin",
            contact_number="+15550009999",
            organization="ClaimReview",
            department="Security",
            password="BootstrapStrong!2026",
            stdout=out,
        )
        self.assertIn("Administrator account created", out.getvalue())

        with self.assertRaises(CommandError):
            call_command(
                "create_admin_reviewer",
                email="bootstrap-admin@claimreview.org",
                full_name="Bootstrap Admin",
                contact_number="+15550009999",
                organization="ClaimReview",
                department="Security",
                password="BootstrapStrong!2026",
            )

    @patch("rfi_api.views.get_primary_client")
    @patch("rfi_api.views.process_case_pipeline")
    @patch("rfi_api.views.intake_uploaded_case")
    def test_authenticated_reviewer_upload_associates_reviewer_id(
        self, intake_mock, pipeline_mock, rfi_client_mock
    ):
        case_id = str(uuid.uuid4())
        self.sb.tables["claims_cases"].append(
            {"case_id": case_id, "case_number": "POL-AUTH-01", "uploaded_by_reviewer_id": None}
        )
        self.sb.tables["claim_documents"].append(
            {"doc_id": str(uuid.uuid4()), "case_id": case_id, "file_name": "report.pdf", "uploaded_by_reviewer_id": None}
        )
        rfi_client_mock.return_value = self.sb
        intake_mock.return_value = {"uploaded": ["report.pdf"], "replaced": []}
        pipeline_mock.return_value = {"success": True, "status": "PENDING_HUMAN_REVIEW", "_http_status": 202}

        self._login("admin@claimreview.org", "AdminPass!2026")
        csrf = self._get_csrf()
        upload = SimpleUploadedFile("report.pdf", b"pdf-bytes", content_type="application/pdf")
        resp = self.client.post(
            "/api/rfi/generate/",
            {"case_number": "POL-AUTH-01", "files": [upload]},
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.data["intake"]["uploaded_by_reviewer_id"], self.admin_id)
        self.assertEqual(self.sb.tables["claims_cases"][0]["uploaded_by_reviewer_id"], self.admin_id)
        self.assertEqual(self.sb.tables["claim_documents"][0]["uploaded_by_reviewer_id"], self.admin_id)

    @patch("rfi_api.views.get_primary_client")
    @patch("rfi_api.views.apply_decisions")
    def test_authenticated_reviewer_human_review_uses_authenticated_identity(
        self, apply_mock, rfi_client_mock
    ):
        rfi_client_mock.return_value = self.sb
        apply_mock.return_value = {"applied": 1, "released": False, "still_pending": 1}

        self._login("admin@claimreview.org", "AdminPass!2026")
        csrf = self._get_csrf()
        resp = self.client.post(
            "/api/pipeline/review/",
            {
                "case_number": "POL-AUTH-01",
                "decisions": [{"doc_id": "d1", "page": 1, "block_id": "b1", "action": "CONFIRM"}],
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(resp.status_code, 202)
        called_reviewer = apply_mock.call_args[0][3]
        self.assertIn(self.admin_id, called_reviewer)
        self.assertIn("System Admin", called_reviewer)

    def test_access_token_expiry_returns_401_and_refresh_restores_all_roles(self):
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        pw = make_password("RolePass!2026")
        reviewer_id = str(uuid.uuid4())
        uploader_id = str(uuid.uuid4())
        self.sb.tables["reviewers"].extend([
            {
                "reviewer_id": reviewer_id,
                "official_email": "reviewer@claimreview.org",
                "password_hash": pw,
                "full_name": "Role Reviewer",
                "contact_number": "+15550001111",
                "organization_name": "Insurer",
                "department": "Review",
                "role": "REVIEWER",
                "account_status": "ACTIVE",
                "created_at": now_iso,
                "updated_at": now_iso,
            },
            {
                "reviewer_id": uploader_id,
                "official_email": "coord@hospital.org",
                "password_hash": pw,
                "full_name": "Medical Coordinator",
                "contact_number": "+15550002222",
                "organization_name": "City Hospital",
                "department": "Records",
                "role": "UPLOADER",
                "account_status": "ACTIVE",
                "created_at": now_iso,
                "updated_at": now_iso,
            },
        ])

        role_matrix = [
            ("ADMIN", "admin@claimreview.org", "AdminPass!2026", "/api/auth/admin/reviewers/"),
            ("REVIEWER", "reviewer@claimreview.org", "RolePass!2026", "/api/auth/me/"),
            ("UPLOADER", "coord@hospital.org", "RolePass!2026", "/api/uploader/dashboard/"),
        ]

        with patch("uploader.views.get_primary_client", return_value=self.sb), \
             patch("uploader.views.ProcessingJob.objects.filter", return_value=[]):
            for expected_role, email, password, role_endpoint in role_matrix:
                client = APIClient(enforce_csrf_checks=True)
                login_resp = self._login(email, password, client=client)
                self.assertEqual(login_resp.status_code, 200)
                self.assertEqual(client.get(role_endpoint).status_code, 200)

                # Case 1: Expired access JWT still sent -> strict endpoints must return 401
                expired_access = jwt.encode(
                    {
                        "sub": login_resp.data["reviewer"]["reviewer_id"],
                        "email": email,
                        "role": expected_role,
                        "type": "access",
                        "jti": str(uuid.uuid4()),
                        "iat": int((now_dt - timedelta(minutes=20)).timestamp()),
                        "exp": int((now_dt - timedelta(minutes=5)).timestamp()),
                    },
                    settings.JWT_SECRET_KEY,
                    algorithm=settings.JWT_ALGORITHM,
                )
                client.cookies[settings.AUTH_ACCESS_COOKIE_NAME] = expired_access
                expired_resp = client.get(role_endpoint)
                self.assertEqual(expired_resp.status_code, 401)

                # Case 2: Browser evicted expired access cookie -> must return 401, not 403
                del client.cookies[settings.AUTH_ACCESS_COOKIE_NAME]
                missing_resp = client.get(role_endpoint)
                self.assertEqual(missing_resp.status_code, 401)

                # Refresh using HttpOnly refresh cookie + X-CSRFToken
                csrf = self._get_csrf(client=client)
                refresh_resp = client.post(
                    "/api/auth/refresh/",
                    {},
                    format="json",
                    HTTP_X_CSRFTOKEN=csrf,
                )
                self.assertEqual(refresh_resp.status_code, 200)
                self.assertEqual(refresh_resp.data["reviewer"]["role"], expected_role)
                self.assertIn(settings.AUTH_ACCESS_COOKIE_NAME, refresh_resp.cookies)
                self.assertIn(settings.AUTH_REFRESH_COOKIE_NAME, refresh_resp.cookies)

                # Original API request succeeds immediately after refresh
                restored_resp = client.get(role_endpoint)
                self.assertEqual(restored_resp.status_code, 200)

        # Case 3: Expired refresh token -> returns 401 REFRESH_TOKEN_EXPIRED and clears cookies
        exp_client = APIClient(enforce_csrf_checks=True)
        self._login("coord@hospital.org", "RolePass!2026", client=exp_client)
        self.sb.tables["reviewer_refresh_tokens"][-1]["expires_at"] = (now_dt - timedelta(minutes=1)).isoformat()
        csrf = self._get_csrf(client=exp_client)
        failed_refresh = exp_client.post(
            "/api/auth/refresh/",
            {},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(failed_refresh.status_code, 401)
        self.assertEqual(failed_refresh.data["status"], "REFRESH_TOKEN_EXPIRED")
        self.assertEqual(failed_refresh.cookies[settings.AUTH_ACCESS_COOKIE_NAME]["max-age"], 0)
        self.assertEqual(failed_refresh.cookies[settings.AUTH_REFRESH_COOKIE_NAME]["max-age"], 0)
