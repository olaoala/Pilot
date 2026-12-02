# Autopilot mobile app

React Native app (Expo SDK 58, TypeScript, Expo Router) that talks to the Autopilot server
at `https://autopilot-api.fly.dev` (set in `app.json` → `expo.extra.apiUrl`).

## Try it on your phone

1. Install **Expo Go** from the App Store or Play Store.
2. On a computer with Node 20+:
   ```
   cd mobile
   npm install
   npx expo start
   ```
3. Scan the QR code with the camera (iPhone) or with Expo Go (Android).

Phone sign-in needs the Twilio secrets set on the server. Google sign-in needs an installable
build (Expo Go can't do native Google sign-in), so the button is shown but switched off for now.
Drafting needs the Anthropic key on the server; without it the app says drafting isn't on yet.

## What's here

| Path | What it does |
| --- | --- |
| `src/app/_layout.tsx` | Root of the app: keeps the session and the screen stack. |
| `src/app/sign-in.tsx` | Phone number → 6-digit code sign-in. Google button waits for the installable build. |
| `src/app/(tabs)/index.tsx` | **To approve**: drafts waiting for you. |
| `src/app/approval/[id].tsx` | One draft: approve and send, edit, ask me later, or don't send. |
| `src/app/(tabs)/ask.tsx` | **Ask**: tell Autopilot what to do; it drafts and brings it back for approval. |
| `src/app/(tabs)/reminders.tsx` | **Reminders**: add one with a quick time, see what's coming up. |
| `src/app/(tabs)/inbox.tsx` | **Updates**: reminders that fired, nudges about drafts, drafts that expired. |
| `src/app/(tabs)/me.tsx` | **Me**: plan, how you're signed in, AI use this month, sign out. |
| `src/api/` | The server's endpoints and response shapes. |
| `src/auth/session.tsx` | Keeps the sign-in token in the phone's secure keychain. |
| `src/lib/drafts.ts` | Turns a draft into human words. Each new kind of action adds a line here. |
| `src/lib/time.ts`, `src/lib/useLoad.ts` | Quick-pick times and screen data loading. |
| `src/components/ui.tsx` | Shared buttons, cards, fields and colours. |

## Room to grow

The plan adds outreach, texting follow-ups, contacts, calls and delegation. Each becomes a tab in
`src/app/(tabs)/` and a line in `src/lib/drafts.ts`; anything that sends or calls still comes back
through the same approval screen, because the server's approval gate checks every acting step.

## Checks

```
npm run typecheck
```
