"""Public website and optional stand-alone forbidden-page service."""

import os
from pathlib import Path

from flask import Flask, redirect, request, send_from_directory

ROOT = Path(__file__).parent


def create_app(error_only=False):
    app = Flask(__name__)

    @app.before_request
    def canonical_domain():
        if not error_only and request.host.partition(":")[0].lower() == "romland.dev":
            target = request.environ.get("RAW_URI") or request.full_path.removesuffix("?")
            return redirect("https://linusromland.com/" + target.lstrip("/"), code=308)

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.get("/favicon.ico")
    def favicon():
        return send_from_directory(ROOT, "favicon.ico")

    @app.get("/403.html")
    def forbidden():
        return send_from_directory(ROOT, "403.html", conditional=False), 403

    @app.get("/")
    def index():
        return forbidden() if error_only else send_from_directory(ROOT, "linusromland.com.html")

    if error_only:
        app.add_url_rule("/<path:unused>", "denied", lambda unused: forbidden())

    return app


app = create_app(error_only=os.environ.get("INDEX_FILE") == "403.html")
