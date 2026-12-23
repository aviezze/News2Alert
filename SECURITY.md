# Security

News2Alert is a student project, but it is open on the web, so it is built to keep people's data safe.

## How data is kept safe

- Everyone signs in. Before sign-in, only the public front page shows.
- Prices, signals and sudden moves belong to the owner alone. Visitors see news, and nothing worked out from prices.
- Secrets — the database, Google, Gemini, the Telegram bot's token, the mail key — live only in environment variables, never in the code or in git. `.env` is git-ignored, and `.env.example` holds placeholder names.
- Passwords are kept only as a scrypt hash with a random salt. The database keeps only a SHA-256 hash of the sign-in token. The cookie that holds the token is `HttpOnly` and `SameSite=lax`, and is `Secure` behind https. Google sign-in stores no password at all.
- Caddy is the only way in. It caps request bodies at 64 KB and sets the usual headers: a content security policy, `nosniff`, and `frame-ancestors 'none'`.
- The live connection caps each incoming message at 64 KB and ends about 30 seconds after the reader signs out, changes their password, or deletes the account.

## Reporting a problem

Please open a GitHub issue. If it is something that could be misused, say so and leave the working details out until it is fixed.

## Known dependency note

- **lightgbm 4.7.0 — CVE-2026-92786.** A specially made LightGBM text model can cause an out-of-bounds write while SHAP values are worked out. 4.7.0 is the latest release, and no fixed version has been published yet. The one place that reads SHAP values — the price model's "what moved this forecast most" — runs on a model the app trains itself and keeps in its own Redis, which is reachable only from inside the server and never from the web. A stranger cannot reach this path. The version will be raised as soon as a fixed one is out.

Dependencies are checked with `pip-audit` (Python) and `npm audit` (the pages).
