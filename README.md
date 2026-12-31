# Linus Romland’s webpages

One image, four entry points. Run separate instances for the public site and the **LAN/VPN-only** dashboard. Never publish the dashboard container port to the internet. TLS and network access rules belong at ingress; changing this repository does not change DNS, Caddy or Authentik.

| `INDEX_FILE` | What it serves |
| --- | --- |
| `linusromland.com.html` (default) | Personal homepage at `/`; `romland.dev` returns a permanent redirect to `https://linusromland.com` with the original path and query. |
| `dashboard.html` | Authentik sign-in and a searchable launcher grouped into Everyday, Media tools and Infrastructure. Newly assigned services appear under Other apps. Only the signed-in user’s apps are shown. See [dashboard setup](dashboard-setup.md). |
| `403.html` | Forbidden response for page requests, with shared assets still served normally. The public homepage instance also serves `/403.html` with HTTP 403. |
| `404.html` | Not-found response for page requests. The homepage and private dashboard also show this page for unknown URLs. |

Use the explicit file names above, not host-based switching between the public and private service. Front the public instance with Caddy for both public names, or redirect `romland.dev` directly at Caddy. For upstream website errors, serve the matching error page **without changing its original 403 or 404 status**. The browser also needs `/static/` on the same origin for styles and theme controls. Leave login redirects, API responses and other status codes alone.

All views share system/light/dark appearance. The manual choice is remembered per origin; reduced-motion preferences disable the signal animation. Each error response picks a headline for its status on the server, including when JavaScript is off.

## Local public preview

```sh
docker build -t webpages .
docker run --rm -p 127.0.0.1:8080:80 webpages
```

Open `http://localhost:8080/`, `/403.html` or any missing path such as `/404.html`. The default image listens on port 80; `PORT` overrides it. No identity-provider credentials are needed in public mode.

## Checks and publishing

Run `python -m pip install -r requirements.txt pytest` in a virtual environment, then `python -m pytest -q tests`. For a container smoke test, use the local preview command above and confirm `/` returns 200, `/403.html` returns 403 and `/dashboard.html` returns 404. The existing master workflow publishes to GHCR after merge. Pin the resulting image digest in the deployment repository when ready for rollout.
