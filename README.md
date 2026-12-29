# Linus Romland’s webpages

One image, three entry points. Run separate instances for the public site and the **LAN/VPN-only** dashboard. Never publish the dashboard container port to the internet. TLS and network access rules belong at ingress; changing this repository does not change DNS, Caddy or Authentik.

| `INDEX_FILE` | What it serves |
| --- | --- |
| `linusromland.com.html` (default) | Personal homepage at `/`; `romland.dev` returns a permanent redirect to `https://linusromland.com` with the original path and query. |
| `dashboard.html` | Authentik sign-in and the current user’s app directory. Requires a confidential OIDC client; see [dashboard setup](dashboard-setup.md). |
| `403.html` | Forbidden response for page requests, with shared assets still served normally. The public homepage instance also serves `/403.html` with HTTP 403. |

Use the explicit file names above, not host-based switching between the public and private service. Front the public instance with Caddy for both public names, or redirect `romland.dev` directly at Caddy. To show the custom error when another service denies a request, configure ingress to serve the error page **without changing the original 403 to a 200 or redirect**. The browser also needs `/static/` on the same origin to load the error page’s styles and quote button. Do not replace login redirects, API errors or non-403 responses with the page.

The three views share system/light/dark appearance. The manual choice is remembered per origin; reduced-motion preferences disable the signal animation. The error message stays visible without JavaScript.

## Local public preview

```sh
docker build -t webpages .
docker run --rm -p 127.0.0.1:8080:80 webpages
```

Open `http://localhost:8080/` and `http://localhost:8080/403.html`. The default image listens on port 80; `PORT` overrides it. No identity-provider credentials are needed in public mode.

## Checks and publishing

Run `python -m pip install -r requirements.txt pytest` in a virtual environment, then `python -m pytest -q tests`. For a container smoke test, use the local preview command above and confirm `/` returns 200, `/403.html` returns 403 and `/dashboard.html` returns 404. The existing master workflow publishes to GHCR after merge. Pin the resulting image digest in the deployment repository when ready for rollout.
