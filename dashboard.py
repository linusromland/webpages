"""Private Authentik application launcher (Gunicorn: dashboard:app)."""

import json
import os
import re
import stat
import time
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import requests
from authlib.common.errors import OAuthError
from authlib.integrations.flask_client import OAuth
from authlib.integrations.requests_client import OAuth2Session
from cachelib.file import FileSystemCache
from flask import Flask, abort, redirect, render_template, request, send_from_directory, session
from flask_session import Session

SCOPE = "openid profile goauthentik.io/api"
CALLBACK = "/oauth/callback"
TIMEOUT = (2, 4)  # connect and read timeouts, seconds
MAX_PAGE_BYTES = 2 * 1024 * 1024
# Presentation only: an app appears only if Authentik returned a valid launch link.
SECTIONS = {
    "Everyday": {"files": "NAS files", "homeassistant": "Smart home", "jellyfin": "Watch media"},
    "Media tools": {"radarr": "Movies", "sonarr": "TV series", "prowlarr": "Indexers", "qbittorrent": "Transfer queue"},
    "Infrastructure": {"proxmox": "Virtual machines", "grafana": "Metrics and logs"},
}


def group_apps(apps):
    remaining = {app["slug"]: app for app in apps}
    groups = {}
    for section, labels in SECTIONS.items():
        rows = [remaining.pop(slug) | {"icon": slug, "caption": caption}
                for slug, caption in labels.items() if slug in remaining]
        if rows:
            groups[section] = rows
    if remaining:
        groups["Other apps"] = [app | {"icon": "other", "caption": app["description"]}
                                for app in sorted(remaining.values(), key=lambda app: app["name"].casefold())]
    return groups


def https_url(value):
    """Accept only unambiguous HTTPS links, with no embedded credentials."""
    if not isinstance(value, str) or re.search(r"[\x00-\x20\x7f\\]", value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme == "https" and url.hostname and url.username is None:
            # Accessing port also checks its syntax and range.
            if url.port is None or url.port > 0:
                return url
    except ValueError:
        pass
    return None


def launcher_entry(item, origin, dashboard_slug):
    slug, name, url = item.get("slug"), item.get("name"), item.get("launch_url")
    if not slug or not name or not isinstance(url, str) or slug == dashboard_slug or item.get("meta_hide"):
        return None
    # Some authentik providers return an IdP-relative launch path (e.g. SAML).
    if url.startswith("/") and not url.startswith("//"):
        url = origin + url
    if not https_url(url):
        return None
    description = item.get("meta_description") or ""
    return {"slug": slug, "name": name, "url": url, "description": description}


def list_apps(origin, dashboard_slug, access_token):
    # Never follow a next URL (or an HTTP redirect) with the user's token.
    endpoint = origin + "/api/v3/core/applications/@accessible/"
    deadline = time.monotonic() + 10
    apps = []
    with OAuth2Session(token={"access_token": access_token}, default_timeout=TIMEOUT) as http:
        http.headers["Accept"] = "application/json"
        for page in range(1, 21):
            if time.monotonic() >= deadline:
                abort(503)
            with http.get(endpoint, params={"only_with_launch_url": "true", "page_size": 100, "page": page},
                          allow_redirects=False, stream=True) as response:
                if response.status_code in (401, 403):
                    session.clear()
                    abort(403)
                if response.status_code != 200:
                    abort(503)
                body = bytearray()
                for chunk in response.iter_content(64 * 1024):
                    if len(body) + len(chunk) > MAX_PAGE_BYTES or time.monotonic() >= deadline:
                        abort(503)
                    body.extend(chunk)
            try:
                payload = json.loads(body)
                results, next_page = payload["results"], payload["pagination"]["next"]
                if not isinstance(results, list) or type(next_page) is not int:
                    abort(503)
                for item in results:
                    if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("slug", "name")):
                        abort(503)
                    if entry := launcher_entry(item, origin, dashboard_slug):
                        apps.append(entry)
            except (ValueError, KeyError, TypeError):
                abort(503)
            # An empty results page can precede a page of policy-allowed apps.
            if next_page == 0:
                return apps
            if next_page != page + 1:
                abort(503)
    abort(503)  # refuse an incomplete catalog


def create_app(env):
    app = Flask(__name__, template_folder=".")
    required = ("AUTHENTIK_ISSUER", "AUTHENTIK_CLIENT_ID", "AUTHENTIK_CLIENT_SECRET", "DASHBOARD_CALLBACK_URL")
    for key in required:
        if not env.get(key):
            raise RuntimeError(f"Set {key} for the private dashboard")
    issuer = https_url(env["AUTHENTIK_ISSUER"])
    if not issuer or issuer.query or issuer.fragment or not re.fullmatch(r"/application/o/[\w-]+/", issuer.path):
        raise ValueError("AUTHENTIK_ISSUER must be the HTTPS per-provider issuer ending in /application/o/<slug>/")
    callback = https_url(env["DASHBOARD_CALLBACK_URL"])
    if not callback or callback.path != CALLBACK or callback.query or callback.fragment:
        raise ValueError(f"DASHBOARD_CALLBACK_URL must be an absolute HTTPS URL ending in {CALLBACK}")
    origin = f"https://{issuer.netloc}"
    dashboard_slug = issuer.path.split("/")[-2]

    session_dir = Path(env.get("DASHBOARD_SESSION_DIR", "/tmp/romland-dashboard-sessions"))
    session_dir.mkdir(mode=0o700, exist_ok=True)
    directory = session_dir.lstat()
    if not stat.S_ISDIR(directory.st_mode) or directory.st_uid != os.geteuid() or directory.st_mode & 0o077:
        raise ValueError("DASHBOARD_SESSION_DIR must be a private directory owned by the dashboard process")
    app.config.update(
        SESSION_TYPE="cachelib", SESSION_CACHELIB=FileSystemCache(str(session_dir)),
        SESSION_COOKIE_NAME="__Host-dashboard", SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        SESSION_REFRESH_EACH_REQUEST=False, PERMANENT_SESSION_LIFETIME=timedelta(minutes=15),
    )
    Session(app)
    provider = OAuth(app).register(
        "authentik", client_id=env["AUTHENTIK_CLIENT_ID"], client_secret=env["AUTHENTIK_CLIENT_SECRET"],
        issuer=issuer.geturl(), authorize_url=origin + "/application/o/authorize/",
        access_token_url=origin + "/application/o/token/", jwks_uri=issuer.geturl() + "jwks/",
        id_token_signing_alg_values_supported=["RS256"],
        client_kwargs={"scope": SCOPE, "code_challenge_method": "S256", "default_timeout": TIMEOUT, "max_redirects": 0},
    )

    @app.after_request
    def private_response(response):
        if request.endpoint not in {"static", "favicon"}:
            response.headers["Cache-Control"] = "private, no-store"
            response.vary.add("Cookie")
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(403)
    @app.errorhandler(404)
    def error_page(error):
        return render_template("error.html", code=error.code), error.code

    @app.errorhandler(503)
    @app.errorhandler(requests.RequestException)
    def unavailable(_error):
        return ('<title>Dashboard temporarily unavailable</title><h1>Dashboard temporarily unavailable</h1>'
                '<p>We couldn’t reach the app directory. <a href="/">Try again</a> in a moment.</p>',
                503, {"Retry-After": "15"})

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(app.root_path, "favicon.ico")

    @app.get("/")
    def dashboard():
        if session.get("expires_at", 0) <= time.time():
            if "access_token" in session:
                session.clear()
            return provider.authorize_redirect(callback.geturl())
        apps = list_apps(origin, dashboard_slug, session["access_token"])
        return render_template("dashboard.html", username=session["username"], groups=group_apps(apps))

    @app.get(CALLBACK)
    def finish_login():
        if not request.args.get("code") or not request.args.get("state"):
            if request.args.get("error") in {"server_error", "temporarily_unavailable"}:
                abort(503)
            abort(403)
        try:
            # Authlib validates the saved state and the signed ID token (including nonce, iss and aud).
            token = provider.authorize_access_token()
        except OAuthError as error:
            if error.error in {"server_error", "temporarily_unavailable", "invalid_client"}:
                abort(503)
            abort(403)
        except ValueError:  # malformed response from the provider
            abort(503)
        claims = token.get("userinfo") or {}
        if not token.get("id_token") or not claims.get("sub") or not token.get("access_token"):
            abort(403)
        expires_at = token.get("expires_at")
        if not isinstance(expires_at, int) or expires_at <= time.time():
            abort(403)
        session.clear()
        session.update(username=claims.get("preferred_username") or claims.get("name") or claims["sub"],
                       access_token=token["access_token"], expires_at=expires_at)
        app.session_interface.regenerate(session)
        return redirect("/")

    return app


app = create_app(os.environ)
