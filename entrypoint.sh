#!/bin/sh
set -eu
case "${INDEX_FILE:-linusromland.com.html}" in
  linusromland.com.html|403.html) module=public:app ;;
  dashboard.html) module=dashboard:app ;;
  *) printf '%s\n' 'Unknown INDEX_FILE. Use linusromland.com.html, dashboard.html or 403.html.' >&2; exit 64 ;;
esac
# Intentionally omit access logs: OIDC callback URLs contain one-time codes.
exec gunicorn --bind "0.0.0.0:${PORT:-80}" --workers 1 --threads 4 "$module"
