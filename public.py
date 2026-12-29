"""Public website and optional stand-alone error-page service."""

import os
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request, send_from_directory

ROOT = Path(__file__).parent


def create_app(error_status=None):
    app = Flask(__name__, template_folder=".")

    @app.before_request
    def canonical_domain():
        if error_status is None and request.host.partition(":")[0].lower() == "romland.dev":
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

    @app.errorhandler(403)
    @app.errorhandler(404)
    def error_page(error):
        return render_template("error.html", code=error.code), error.code, {"Cache-Control": "no-store"}

    if error_status is None:
        @app.get("/")
        def index():
            return send_from_directory(ROOT, "linusromland.com.html")

        @app.get("/403.html")
        def forbidden():
            abort(403)
        # /404.html and all other unknown paths use the normal 404 handler.
    else:
        @app.get("/")
        @app.get("/<path:path>")
        def standalone_error(path=""):
            abort(error_status)

    return app


app = create_app({"403.html": 403, "404.html": 404}.get(os.environ.get("INDEX_FILE")))
