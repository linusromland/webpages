# Private dashboard setup

The dashboard is a confidential OpenID Connect client. On `/`, it signs the visitor in with Authentik and reads that user's launchable applications. It doesn't accept identity headers from the browser or reverse proxy. The public site does not need these settings.

## In Authentik

1. Use **Authentik 2026.11 or later**, served at the root of an HTTPS origin. In **Applications → Applications → New Application**, create an application (e.g. slug `dashboard`) with an **OAuth2/OIDC** provider. Set client type **Confidential**, grant type **Authorization Code**, an RSA signing key (RS256), no token encryption, and the default **per-provider issuer**. Set a short access-token lifetime (e.g. 5 minutes).
2. Add the **strict**, exact redirect URI `https://dashboard.example.com/oauth/callback`, replacing the hostname. Do not leave it blank or use a wildcard. Set the application's launch URL to `https://dashboard.example.com/`.
3. Select the built-in scope mappings **OpenID 'openid'**, **OpenID 'profile'** and **authentik API access** (`goauthentik.io/api`). Enable **Include claims in ID token** for the username. The dashboard requests exactly `openid profile goauthentik.io/api`; it never requests offline access. No admin API token, service account, view-application permission, or custom scope expression is needed.
4. Bind the dashboard application to the people/groups who should be able to sign in. Bind each target application to its own allowed users/groups. **Unbound applications may be accessible to everyone**, depending on instance settings. Check the result using ordinary users, not a superuser.
5. Set the **Launch URL** and optionally the description on Grafana, Proxmox and other applications. Use a valid HTTPS target, or an Authentik-root-relative path. Hidden applications, the dashboard itself and unsafe/missing links are omitted. The launcher only supplies links: configure Grafana, Proxmox etc. as separate Authentik relying parties or behind an Authentik proxy/outpost if their launches should also use SSO. Authorization remains each target's responsibility.

For the existing homelab, select the same **private-app sign-in flow** used by Grafana and Proxmox and an authorization flow that binds the same strict MFA stage. That lets their authorization flows reuse the recent eligible MFA check in the same browser. Launching an app does not bypass its group checks or guarantee silent login after that window; Proxmox may still require choosing its Authentik realm.
Every dashboard view calls `GET /api/v3/core/applications/@accessible/?only_with_launch_url=true` with the signed-in user's **access token**, not an ID token. Authentik evaluates policies for the bearer identity. Its own policy cache may delay changes; request/IP-based policies see the backend request, not the visitor's browser request. No `for_user` override is sent. **Do not substitute `/api/v3/core/applications/`**: since 2026.11 it is an administrative, permission-based list and does *not* evaluate launch policies. There is deliberately no fallback. `goauthentik.io/api` is delegated access with the user's API privileges, **not** an endpoint-limited read-only scope: protect the private container, client secret and session directory accordingly.

Sources: [2026.11 API change](https://docs.goauthentik.io/releases/2026.11/#the-applications-list-no-longer-evaluates-policies), [Authentik OAuth2 endpoints, issuer and scopes](https://docs.goauthentik.io/add-secure-apps/providers/oauth2/), [built-in scope mappings](https://github.com/goauthentik/authentik/blob/main/blueprints/system/providers-oauth2.yaml), [policy-filtered app listing implementation](https://github.com/goauthentik/authentik/blob/main/authentik/core/api/applications.py).

## Private container

Supply the following **only to the private deployment** in addition to its mode setting (see [README](README.md)).

| Variable | Value |
| --- | --- |
| `AUTHENTIK_ISSUER` | Exact per-provider issuer, including the final slash, e.g. `https://auth.example.com/application/o/dashboard/`. Check the `issuer` field in the provider's OpenID configuration. Global issuer mode is not supported. |
| `AUTHENTIK_CLIENT_ID` | Client ID from the dashboard's OAuth2 provider. |
| `AUTHENTIK_CLIENT_SECRET` | Client secret from that provider. Inject via your deployment's secret manager; do not put it in Git, an image, a URL or browser code. |
| `DASHBOARD_CALLBACK_URL` | Exact registered external callback, e.g. `https://dashboard.example.com/oauth/callback`. Host, port and path must match. |
| `DASHBOARD_SESSION_DIR` | Optional. Defaults to `/tmp/romland-dashboard-sessions`. Use a dedicated private directory owned by the process (mode `0700`); the parent directory must exist and be writable if the app needs to create it. |

Terminate HTTPS at your trusted reverse proxy, redirect HTTP to HTTPS there, and don't expose the private container's HTTP port directly. Forward the external dashboard path unchanged. Allow outbound HTTPS from the backend to the Authentik token, JWKS and application-list endpoints (no redirect, bot challenge or interactive proxy login). Ensure Authentik's TLS certificate is trusted; use `REQUESTS_CA_BUNDLE` for a private CA if needed. Keep Flask/debug and HTTP wire logging off; if you enable proxy/Gunicorn access logs, omit query strings on `/oauth/callback` and never log `Authorization`, cookies, request/response bodies or OAuth redirects.

Use a **single container replica**, optionally with multiple Gunicorn workers sharing its session directory. The private service runs `dashboard:app` with Python 3.11+ and the packages in `requirements.txt`. Keep the session directory outside web roots and backups, preferably on a private tmpfs. The browser receives a random, host-only `Secure`, `HttpOnly`, `SameSite=Lax` session ID. State, nonce, PKCE verifier and short-lived access token stay on the server. Sessions are not refreshed on reads; sign-in is repeated after the access token or 15-minute server session expires. Directory eviction/replacement requires sign-in again. There is no separate dashboard logout route or Single Logout integration. To switch accounts, sign out of Authentik **and** clear the dashboard cookie (or use a new browser profile).

## Verify before routing production traffic

- Offline, in a Python virtual environment with `python -m pip install -r requirements.txt`, run `python -m unittest discover -s tests -p test_dashboard.py`. The tests use isolated temporary session storage and an in-process HTTPS transport fixture; no real client credentials or network calls are required.
- In a fresh browser session, open the private `/`. Expect an Authentik **code** request with `state`, `nonce`, an S256 challenge and the exact callback; after sign-in expect `/`, a username and only that user's apps. Use a second browser profile with different policy bindings. Check a user with no launchable apps, a user denied dashboard access, and direct access to a protected target.
- In browser developer tools, verify `Cache-Control: private, no-store` on HTML/redirects and an opaque `__Host-dashboard` cookie. No access/ID tokens or client secret belong in browser storage, URLs or HTML. A direct callback without a matching login should return 403. If the Authentik app-list service is unavailable, the dashboard should show a 503, not a cached or partial catalog.
- For a 403 after login, check dashboard policies, scope mapping, signing key, issuer, provider client ID, browser cookie acceptance and clock sync. For a 503, check the Authentik version, proxy routes, CA trust and network reachability. Directory reads have timeouts, a 20-page cap and a 2 MiB limit per page; over-limit and malformed responses fail closed.
