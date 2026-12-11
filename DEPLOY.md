# Deploying the backend to Fly.io

This is a one-time setup. After it, each deploy is one command. Test data only
until the legal opinion fixes the hosting region (Build Timeline, Phase 0 gate).

## 1. Install and sign in

Install `flyctl` (https://fly.io/docs/flyctl/install/), then run:

    fly auth login

## 2. Create the app and its data disk

From the repo folder:

    fly launch --no-deploy --copy-config      # keeps fly.toml; pick a unique app name if asked
    fly volumes create autopilot_data --region jnb --size 1

The volume holds every account and every user's data. Fly takes daily snapshots
of it. A second copy (encrypted backups) comes before real users.

## 3. Add the secrets

These are stored encrypted on Fly and never go in the repo.

    fly secrets set ANTHROPIC_API_KEY=...        # optional at first: without it, drafting says "not switched on yet"
    fly secrets set TWILIO_ACCOUNT_SID=... TWILIO_AUTH_TOKEN=... TWILIO_MESSAGING_SERVICE_SID=...   # optional at first: without it, only Google sign-in works
    fly secrets set PAYSTACK_SECRET_KEY=sk_live_...   # optional at first: without it, Pro and Max checkout says payments are not on yet
    # Then in the Paystack dashboard, set the webhook URL to https://autopilot-api.fly.dev/billing/paystack/webhook

The Google client IDs are already in the code, because they aren't secret.

## 4. Deploy

    fly deploy

Check it's up: `https://<app-name>.fly.dev/healthz` should show `{"ok":true}`, and
`https://<app-name>.fly.dev/docs` lists every endpoint.

## Notes

- One machine runs both the API and the reminder runner, so it is set never to
  sleep. Expect roughly the price of Fly's smallest always-on machine plus 1 GB of
  disk; check fly.io/pricing for today's numbers.
- Logs: `fly logs`. Restart: `fly apps restart`.

## Free testing host: Render (no card)

Use this only for testing while Fly needs a card.

1. Sign in at https://render.com with GitHub, then choose **New > Blueprint** and pick this repo. Render reads `render.yaml` and makes a free web service called `robin-api`.
2. When it's live, copy its address (like `https://robin-api.onrender.com`) and check `<address>/healthz`.
3. Start the app against it: `EXPO_PUBLIC_API_URL=<address> npx expo start` in `mobile/` (or set `extra.apiUrl` in `mobile/app.json`).

Limits of the free plan: it sleeps after 15 minutes without requests and takes about a minute to wake, it keeps
nothing on disk (accounts and onboarding reset on every sleep or redeploy), and reminders don't fire while it's asleep.
Secrets such as `ANTHROPIC_API_KEY` go in the service's **Environment** page on Render, never in the repo.
