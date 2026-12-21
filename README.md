# Lee Kum Kee Website Performance

Public static GA4 dashboard for Lee Kum Kee website performance.

Dashboard: https://terencefong62.github.io/lkk-ga4-dashboard/

The dashboard contains a published analytics snapshot and does not require visitor authentication.

## Ask Box and OpenAI

The Ask Box can answer from the current dashboard filters. GitHub Pages is a public static site, so the OpenAI API key must stay on a server.

GitHub Pages remains the public dashboard. The Ask Box calls the Cloudflare Worker proxy at:

```text
https://lkk-ga4-dashboard.terencefong622.workers.dev/ask
```

`OPENAI_API_KEY` is stored as a Cloudflare Worker secret. Do not put the key in this repository, in `ask-config.js`, or in chat.

### Deploy the Ask proxy

The secret alone does not add the `/ask` routes. After this branch is available, deploy the Worker code from the repo root:

```bash
npx wrangler login
npx wrangler deploy
```

`wrangler.toml` keeps the Worker name `lkk-ga4-dashboard`, serves the static dashboard, and sends `/ask` and `/ask/health` to `cloudflare/ask-worker.js`.

If the secret is missing, add it in the Cloudflare dashboard under the Worker **Settings → Variables and Secrets**, named `OPENAI_API_KEY`. Optional: `OPENAI_MODEL` (default `gpt-4o-mini`).

Then check:

```text
https://lkk-ga4-dashboard.terencefong622.workers.dev/ask/health
```

A ready proxy returns `{"ok":true,"openai":true}`.

### Local review

```bash
export OPENAI_API_KEY=your_key_here
python3 scripts/ask_server.py
```

Then open http://127.0.0.1:8080/ . Local pages keep using same-origin `/ask`, so the Python proxy remains available even when `ask-config.js` points at Cloudflare.
