# Autopilot: approval-gate prototype (Phase 1)

The first item on the critical path in the Build Timeline: prove that the agent
runtime can pause at the approval gate, survive a restart, and resume on the
user's yes, no, edit or delay. Test data only; `send_email` writes to a local
outbox and nothing leaves the machine.

## What it proves

| Requirement (System Architecture §4, §4A) | Where | Test |
|---|---|---|
| Read-only tools run without a prompt | `gate.py` | `test_read_only_tools_run_without_authorisation` |
| Acting tools never run without authorisation; the gate enforces it, not the model | `gate.py` | `test_acting_tool_without_authorisation_is_blocked` |
| Approval is tied to the exact content, so it cannot change after approval | `gate.py` (content hash) | `test_content_changed_after_approval_is_blocked`, `test_approving_a_stale_draft_does_not_send` |
| An edit cancels approval | `delegated.py` | `test_edit_needs_a_confirming_yes_then_sends_the_edit` |
| Pause with saved state; survives restarts | `delegated.py` + SQLite checkpointer | `test_pending_approval_survives_separate_processes` |
| Yes / no / delay | `delegated.py` | approve, reject and delay tests |
| No approval by the deadline: nothing sent, user told | `delegated.py` | `test_no_approval_by_deadline_sends_nothing_and_tells_user` |
| Scheduled tasks run on time, authorised by the stored instruction | `scheduled.py` | `test_scheduled_task_runs_on_time_without_asking` |
| Every execution links to its authorisation; append-only audit log | `gate.py` | `test_approve_sends_exactly_the_approved_content`, `test_audit_log_is_append_only` |

Runtime: LangGraph 1.2 (MIT licence) with `interrupt()` / `Command(resume=...)`
and `langgraph-checkpoint-sqlite`. One SQLite file per user holds checkpoints,
authorisations, pending approvals, the audit log and the outbox (decision 11A.6).

## Run it

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
pytest -q

# Each command is a separate process, so this also shows resume after restart.
python -m autopilot.cli --db demo.db propose T1 --to bola@example.com --about "Can we move Friday's delivery to Monday?"
python -m autopilot.cli --db demo.db pending
python -m autopilot.cli --db demo.db respond T1 edit --body "Hi Bola, can we move Friday's delivery to Monday?"
python -m autopilot.cli --db demo.db respond T1 approve
python -m autopilot.cli --db demo.db outbox
python -m autopilot.cli --db demo.db audit
```

## Design choices to confirm

- **Edit then confirm.** When the user edits a draft, the edited version comes
  back for one tap of "yes" before it sends. The alternative is to treat the
  user's own edit as approval and send at once.
- **Late yes = expired.** A yes that arrives after the deadline is treated as
  expiry, and nothing is sent.

## Claude drafting

`claude_drafter.py` asks Claude to turn a request into one proposed tool call,
using structured outputs. Claude Haiku 5.5 drafts on the free plan and Claude
Sonnet 5.5 on paid plans. Messages and pages from other people are passed in
`<untrusted>` tags as information only. The draft is checked (known tool, valid
JSON, required fields) and then waits at the gate like any other action. If the
model declines or returns something unusable, nothing is proposed and the user
is told. Set `ANTHROPIC_API_KEY` to use it; the tests use a stand-in client.

## Scheduler wake-up

`wakeup.tick(now)` does everything due at that moment: fires reminders with a
do it now / later / done / skip prompt, re-asks delayed approvals at their
remind-at time, expires approvals past their deadline (nothing is sent and the
user is told), and runs due scheduled tasks through the gate. Notifications go
to a local table until push and WhatsApp delivery exist. Each tick is safe to
repeat.

## Sign-in: Google or phone number

`auth.Accounts` is the accounts store. People sign in with Google or with a
phone number and a one-time code. There are no passwords and no email sign-in
(owner's decision, 28 Nov 2026, replacing the "email as backup" in the
architecture draft). One person has one account and can link both sign-ins to it.

- **Phone:** a 6-digit code by SMS. It expires in 10 minutes, allows 5 tries,
  only the newest code works, and each code works once. A number can ask for a
  code once a minute and 5 times an hour. Codes are stored hashed. Local Nigerian
  numbers (0803 123 4567) are accepted and stored as +234...
- **Google:** the app sends Google's ID token. `auth.google_verifier(client_id)`
  checks it with Google's library, and a verified email is required. Tokens are
  accepted only from our iOS and web apps' client IDs (`auth.GOOGLE_CLIENT_IDS`);
  Android joins once the Android app's signing key exists.
- **Sessions:** a random token, stored hashed, valid for 30 days, which can be
  signed out. `instance_path(token)` is the only route from a request to a user's
  data, and every new account gets its own instance database.

Codes are sent with Twilio (`sms_twilio.TwilioSmsSender`). Set
`TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` and either `TWILIO_MESSAGING_SERVICE_SID`
(recommended for Nigeria) or `TWILIO_FROM` in the environment; never commit them.

## Web API for the mobile app

`api.py` is a FastAPI app. Every endpoint except sign-in needs
`Authorization: Bearer <session token>`, and the token alone decides which
user's instance is opened, so one user can never reach another's drafts.

| Endpoint | What it does |
|---|---|
| `POST /auth/phone/start`, `/auth/phone/verify` | Text a code, then sign in with it |
| `POST /auth/google` | Sign in with a Google ID token |
| `POST /auth/link/phone`, `/auth/link/google` | Add a second sign-in to your account |
| `POST /auth/sign-out`, `GET /me`, `GET /usage` | Session, account and this month's AI spend |
| `POST /requests` | Claude drafts it; the draft waits for you |
| `GET /approvals`, `POST /approvals/{id}` | Pending drafts; approve (with the draft's `content_hash`), edit, reject or delay |
| `GET /reminders`, `POST /reminders` | Reminders, within the plan's limit |
| `GET /notifications?after=<id>` | New notifications (polling until push exists) |

Run the whole backend (API plus reminder runner) with `python -m autopilot.serve`.
Hosting is Fly.io for the backend: see `Dockerfile`, `fly.toml` and `DEPLOY.md`. For testing without a card,
`render.yaml` runs the same image on Render's free plan (data resets whenever it sleeps; see `DEPLOY.md`).
Netlify is for the website only, since the backend needs Python, a disk and an
always-on runner. You can also run the API alone with `uvicorn autopilot.api:app` after setting `ANTHROPIC_API_KEY`, the
Twilio settings and optionally `AUTOPILOT_DATA_DIR`. Interactive docs are at
`/docs`. Run `python -m autopilot.runner` alongside it for reminders and deadlines.

## Usage caps and cost tracking

`gateway.ModelGateway` sits between Autopilot and Claude. Every call records its
tokens and dollar cost per user (`model_usage` table), and `usage_report()` sums
the month. Before each call, the month's spend is checked against the plan's
model budget: $2.00 on free (the pilot's cost target), no cap on paid until pilot
data sets one. Costs are in US dollars because the provider bills in dollars;
subscriptions stay in naira. Prices live in `gateway.PRICES` and should be checked
against the live price list. The gateway has the same `messages.parse` shape as
the Anthropic client, so `ClaudeDrafter(plan, tools, gateway)` just works.

## Background runner

`python -m autopilot.runner --db user.db` calls `wakeup.tick` every minute for
each user's database (`--once` for a single tick from cron or a container
scheduler). A late or missed tick catches up on the next one, and one user's
error doesn't stop the others.

## Vendor MCP tools (plugin-first)

`mcp_tools.py` runs vendor MCP servers (GitHub, Notion, Linear, Jira, Exa and so
on) as clients inside the runtime, using the official MCP Python SDK (MIT). Each
tool is registered with the gate under `server.tool` and a read or acting mark
from Autopilot's own registry. Tools the registry doesn't list count as acting,
and vendor `readOnlyHint` annotations are never trusted to skip the gate.
We don't use the model provider's hosted MCP connector for acting tools, because
it runs calls where the gate can't see them.

`tests/test_mcp_gate.py` drives a stand-in tracker MCP server: reads run freely,
a `create_issue` pauses at the gate and reaches the server only after approval,
and a delete that falsely claims to be read-only is still blocked.

## Plan limits

`entitlements.py` has three plans, from "Robin plans draft: Free, Pro and Max" (draft numbers for
the pilot). Free: 1 goal, 3 automations, 5 active reminders, WhatsApp caps of 35 replies a day
and 35 self-started messages a month, Claude Haiku 5.5, and a $0.50 monthly AI cap. Pro (the
requirements doc's Personal plan): 5 goals, 15 automations, 50 reminders, 100 and 150 WhatsApp,
Sonnet 5.5, $4 cap. Max (the Business plan): unlimited goals, automations and reminders, 300 and
500 WhatsApp, stock tracking and business WhatsApp, Sonnet 5.5, $10 cap. `paid` stays, uncapped,
for accounts made before the tiers.

## Payments (Paystack, naira)

`billing.py` sells Pro and Max as prepaid weeks or months in naira (Pro ₦14,500 a month or
₦3,900 a week; Max ₦35,000 or ₦9,500; draft prices). The app opens Paystack's own page, so Robin
never sees card details. Paystack confirms through `POST /billing/paystack/webhook` (checked by
HMAC-SHA512 signature) and the app's `GET /billing/verify/{reference}`; either one upgrades the
plan once, after checking the amount. When the period ends the account goes back to Free, and
automations beyond Free's limit wait as "needs plan" until the person pays again.

Payments stay off until `PAYSTACK_SECRET_KEY` is set as a Fly secret (and optionally
`PAYSTACK_CALLBACK_URL`). Until then checkout says payments aren't on yet, and test accounts get
`POST /billing/test-upgrade` to try Pro and Max for free while test sign-in is on.

## Onboarding and test sign-in

`onboarding.py` follows the Figma design "Robin – Onboarding design" approved on 6 Dec 2026. All
of it happens before sign-in, in six steps: about you (name, birthday as day and month, age
range, phone, email, wake, sleep and brief times; the phone type is detected, never asked); what
you do (search about 80 jobs or add your own, follow-ups for every job group, then what you look
after outside work); what to automate (one merged list built from those answers, with the reason
for each); details (Robin sorts the picks into categories itself and asks only what each needs);
one goal with its own category; and the tools you use. Robin's analysis then greets the person,
sums up what it heard and suggests Free, Pro or Max; the person chooses, signs in, and pays on
Paystack for Pro or Max. `POST /onboarding/finish` stores everything; picks beyond the plan wait
as `needs_plan`, and picks from later phases as `coming_soon`. Not-yet-live automations are only
offered while test sign-in is on.

`POST /auth/guest` makes a throwaway test account when `AUTOPILOT_TEST_SIGNIN=1`
(on in `fly.toml` for now, capped by `AUTOPILOT_TEST_SIGNIN_LIMIT`, default 25).
Turn it off before launch.

## Mobile app

`mobile/` is the phone app (React Native with Expo, TypeScript). It signs in by phone code,
lists drafts to approve, lets you approve, edit, delay or drop each one, takes new requests,
and shows reminders and updates. See `mobile/README.md` to run it with Expo Go.

## Not yet built

The Android Google client ID (needs the app signing key), Google sign-in in the app (needs an
installable build), push notifications, real connectors,
per-user containers and the control plane come next in Phase 1.
