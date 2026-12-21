# Lee Kum Kee Website Performance

Public static GA4 dashboard for Lee Kum Kee website performance.

Dashboard: https://terencefong62.github.io/lkk-ga4-dashboard/

The dashboard contains a published analytics snapshot and does not require visitor authentication.

## Ask Box and OpenAI

The Ask Box can answer from the current dashboard filters. GitHub Pages is a public static site, so the OpenAI API key must stay on a server.

Local review with your OpenAI account:

```bash
export OPENAI_API_KEY=your_key_here
python3 scripts/ask_server.py
```

Then open http://127.0.0.1:8080/ . The page posts questions to `/ask`. The key is read from the environment and is never written into `index.html` or `ask.js`.

The live GitHub Pages dashboard keeps using the on-page snapshot until a hosted proxy URL is set in `ask-config.js`:

```js
window.LKK_ASK_ENDPOINT = "https://your-ask-proxy.example/ask";
```

That proxy must keep `OPENAI_API_KEY` on the server and allow `https://terencefong62.github.io`.
