"""Exercise the dashboard through Flask; replace only the remote HTTPS service."""

import importlib
import json
import os
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

import requests
from joserfc import jwt
from joserfc.jwk import RSAKey

IDP = "https://idp.example"
SITE = "https://dashboard.example"
CONFIG = {
    "AUTHENTIK_ISSUER": IDP + "/application/o/dashboard/",
    "AUTHENTIK_CLIENT_ID": "dashboard-client",
    "AUTHENTIK_CLIENT_SECRET": "unit-test-only",
    "DASHBOARD_CALLBACK_URL": SITE + "/oauth/callback",
}
CATALOG = "/api/v3/core/applications/@accessible/"


def response(data, status=200):
    result = requests.Response()
    result.status_code = status
    result.headers["Content-Type"] = "application/json"
    result._content = json.dumps(data).encode()
    result._content_consumed = True
    return result


class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, CONFIG | {"DASHBOARD_SESSION_DIR": directory}):
                cls.module = importlib.import_module("dashboard")
        cls.key = RSAKey.generate_key(parameters={"kid": "test-key"})

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.env = CONFIG | {"DASHBOARD_SESSION_DIR": directory.name}
        self.app = self.module.create_app(self.env)
        self.app.testing = True
        self.client = self.app.test_client()
        self.nonces = {}
        self.claim_overrides = {}
        self.api_status = 200
        self.api_next = 0
        self.api_calls = []
        transport = patch.object(requests.adapters.HTTPAdapter, "send", autospec=True, side_effect=self.remote)
        transport.start()
        self.addCleanup(transport.stop)

    def remote(self, adapter, prepared, **kwargs):
        url = urlsplit(prepared.url)
        self.assertEqual((url.scheme, url.netloc), ("https", "idp.example"))
        self.assertTrue(kwargs["timeout"])
        if url.path == "/application/o/token/":
            form = parse_qs(prepared.body)
            self.assertEqual(form["grant_type"], ["authorization_code"])
            self.assertEqual(form["redirect_uri"], [CONFIG["DASHBOARD_CALLBACK_URL"]])
            self.assertIn("code_verifier", form)
            user = form["code"][0]
            now = int(time.time())
            claims = {"sub": user, "preferred_username": user + "-user", "iat": now, "exp": now + 300,
                      "iss": CONFIG["AUTHENTIK_ISSUER"], "aud": CONFIG["AUTHENTIK_CLIENT_ID"],
                      "nonce": self.nonces[user]} | self.claim_overrides
            return response({"access_token": "delegated-" + user, "token_type": "Bearer", "expires_in": 300,
                             "id_token": jwt.encode({"alg": "RS256", "kid": "test-key"}, claims, self.key)})
        if url.path == "/application/o/dashboard/jwks/":
            return response({"keys": [self.key.as_dict(private=False)]})
        self.assertEqual(url.path, CATALOG)
        user = prepared.headers["Authorization"].removeprefix("Bearer delegated-")
        self.assertIn(user, self.nonces)
        query = parse_qs(url.query)
        page = int(query["page"][0])
        self.api_calls.append((user, page))
        if self.api_status != 200:
            return response({"detail": "sensitive upstream message"}, self.api_status)
        if page == 1:
            return response({"pagination": {"next": 2}, "results": []})
        apps = [{"name": user + "-only", "slug": "grafana", "launch_url": "/application/saml/launch/"},
                {"name": "Private dashboard", "slug": "dashboard", "launch_url": SITE},
                {"name": "Bad launch", "slug": "bad", "launch_url": "javascript:alert(1)"}]
        return response({"pagination": {"next": self.api_next}, "results": apps})

    def begin(self, client, user):
        start = client.get("/", base_url=SITE)
        url = urlsplit(start.location)
        self.assertEqual(url.netloc, "idp.example")
        params = parse_qs(url.query)
        self.assertEqual(params["response_type"], ["code"])
        self.assertEqual(set(params["scope"][0].split()), {"openid", "profile", "goauthentik.io/api"})
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.nonces[user] = params["nonce"][0]
        return "/oauth/callback?" + urlencode({"code": user, "state": params["state"][0]})

    def login(self, client, user):
        path = self.begin(client, user)
        finish = client.get(path, base_url=SITE)
        self.assertEqual(finish.status_code, 302)
        self.assertEqual(finish.location, "/")
        return finish

    def test_isolated_directories_after_login_and_sid_rotation(self):
        alice, bob = self.client, self.app.test_client()
        path = self.begin(alice, "alice")
        before = alice.get_cookie("__Host-dashboard", domain="dashboard.example").value
        first = alice.get(path, base_url=SITE)
        after = alice.get_cookie("__Host-dashboard", domain="dashboard.example").value
        self.assertNotEqual(before, after)
        self.assertNotIn("delegated-", after)
        old_browser = self.app.test_client()
        old_browser.set_cookie("__Host-dashboard", before, domain="dashboard.example")
        self.assertEqual(urlsplit(old_browser.get("/", base_url=SITE).location).netloc, "idp.example")
        for flag in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(flag, first.headers["Set-Cookie"])
        self.login(bob, "bob")
        for client, user, other in [(alice, "alice", "bob"), (bob, "bob", "alice")]:
            page = client.get("/", base_url=SITE)
            self.assertEqual(page.status_code, 200)
            self.assertIn("no-store", page.headers["Cache-Control"])
            text = page.get_data(as_text=True)
            for expected in [user + "-user", user + "-only", IDP + "/application/saml/launch/"]:
                self.assertIn(expected, text)
            for forbidden in [other + "-only", "javascript:alert", "Bad launch", "delegated-" + user]:
                self.assertNotIn(forbidden, text)
        self.assertEqual(self.api_calls, [("alice", 1), ("alice", 2), ("bob", 1), ("bob", 2)])

    def test_callback_cannot_be_submitted_from_another_browser_or_replayed(self):
        path = self.begin(self.client, "alice")
        self.assertEqual(self.app.test_client().get(path, base_url=SITE).status_code, 403)
        self.assertEqual(self.client.get(path, base_url=SITE).status_code, 302)
        self.assertEqual(self.client.get(path, base_url=SITE).status_code, 403)

    def test_wrong_nonce_issuer_or_audience_does_not_create_session(self):
        for field in ["nonce", "iss", "aud"]:
            with self.subTest(field=field):
                self.claim_overrides = {field: "not-the-requested-value"}
                path = self.begin(self.client, "alice")
                self.assertEqual(self.client.get(path, base_url=SITE).status_code, 403)
                retry = self.client.get("/", base_url=SITE)
                self.assertEqual(urlsplit(retry.location).netloc, "idp.example")

    def test_catalog_fails_closed_and_can_recover_after_outage(self):
        self.login(self.client, "alice")
        for status, next_page in [(404, 0), (502, 0), (200, "https://elsewhere.example/")]:
            self.api_status, self.api_next = status, next_page
            failed = self.client.get("/", base_url=SITE)
            self.assertEqual(failed.status_code, 503)
            self.assertNotIn(b"alice-only", failed.data)
            self.assertNotIn(b"sensitive upstream", failed.data)
        self.api_status, self.api_next = 200, 0
        self.assertIn(b"alice-only", self.client.get("/", base_url=SITE).data)
        self.api_status = 403
        denied = self.client.get("/", base_url=SITE)
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn(b"alice-only", denied.data)
        self.assertEqual(self.client.get("/", base_url=SITE).status_code, 302)

    def test_expired_access_requires_new_login_without_calling_catalog(self):
        self.login(self.client, "alice")
        with patch("time.time", return_value=time.time() + 301):
            page = self.client.get("/", base_url=SITE)
        self.assertEqual(urlsplit(page.location).netloc, "idp.example")
        self.assertEqual(self.api_calls, [])

    def test_callback_and_issuer_must_be_https(self):
        for key in ["DASHBOARD_CALLBACK_URL", "AUTHENTIK_ISSUER"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.module.create_app(self.env | {key: self.env[key].replace("https:", "http:")})
