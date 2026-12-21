# Lee Kum Kee Website Performance

Password-protected GA4 dashboard for Lee Kum Kee website performance.

Dashboard: https://lkk-ga4-dashboard.terencefong622.workers.dev/

Visitors must enter the shared team password before the dashboard, snapshot files, or Ask Box are served.

## Login

The Cloudflare Worker checks `DASHBOARD_PASSWORD` before serving any dashboard file. After a successful sign-in, the browser keeps an HttpOnly session cookie for 7 days. Use **Sign out** in the header to clear it.

Each network has 3 password attempts. After the third incorrect password, login from that network is disabled for 12 hours. A correct password before that clears the count. Other networks can still sign in.

Set or rotate the password with Wrangler. Do not put the password in this repository, in chat logs you plan to keep, or in `ask-config.js`.

```bash
npx wrangler secret put DASHBOARD_PASSWORD
npx wrangler deploy
```

Optional: `DASHBOARD_SESSION_SECRET`. If it is omitted, the Worker signs sessions with the team password.

## Ask Box and OpenAI

The Ask Box can answer from the current dashboard filters. The OpenAI API key must stay on the Worker.

The Ask Box calls same-origin `/ask` on the Worker:

```text
https://lkk-ga4-dashboard.terencefong622.workers.dev/ask
```

`OPENAI_API_KEY` is stored as a Cloudflare Worker secret. Do not put the key in this repository, in `ask-config.js`, or in chat.

## Other previous pages

Clicking **See Other pages** asks the Worker for that product or recipe page’s previous pages in the selected dates. The Worker queries GA4 and returns the top 5 pages in the Other share.

`GA4_SERVICE_ACCOUNT_JSON` must stay a Worker secret. Do not put the service-account JSON in this repository, in the browser, or in chat.

```bash
npx wrangler secret put GA4_SERVICE_ACCOUNT_JSON
```

After signing in, a ready lookup returns `{"ok":true,"ga4":true}` from `/origin-other/health`.

### Publish a code change

A commit on this machine is pushed to GitHub and then deployed to the live Worker. Saving a file without committing does not publish it. The password and the OpenAI key stay in Cloudflare and are not part of the commit.

```bash
git commit -m "Describe the change"
```

The same two steps can be run directly:

```bash
sh scripts/publish.sh
```

`wrangler.toml` keeps the Worker name `lkk-ga4-dashboard`, serves the static dashboard, and sends every request through `cloudflare/ask-worker.js` so login can run first.

If the OpenAI secret is missing, add it in the Cloudflare dashboard under the Worker **Settings → Variables and Secrets**, named `OPENAI_API_KEY`. Optional: `OPENAI_MODEL` (default `gpt-4o-mini`).

Then check, after signing in:

```text
https://lkk-ga4-dashboard.terencefong622.workers.dev/ask/health
```

A ready proxy returns `{"ok":true,"openai":true}`.

Daily GA4 snapshot refresh still commits updated files to `main`. The live Worker only picks those files up after a new `npx wrangler deploy`. To automate that deploy, add a GitHub Actions secret named `CLOUDFLARE_API_TOKEN`.

### Local review

```bash
export OPENAI_API_KEY=your_key_here
export DASHBOARD_PASSWORD=your_team_password
python3 scripts/ask_server.py
```

Then open http://127.0.0.1:8080/ . Local pages keep using same-origin `/ask` and `/origin-other`. If `DASHBOARD_PASSWORD` is omitted, the local server stays open for development. Set `GA4_SERVICE_ACCOUNT_JSON` in the local environment to load Other pages on demand.
