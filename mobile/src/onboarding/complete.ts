import { router } from "expo-router";
import { api } from "../api/client";
import { finishPayload } from "./store";
import type { useOnboarding } from "./store";

type Store = ReturnType<typeof useOnboarding>;

/** After sign-in: save the onboarding, then Paystack for Pro and Max, or straight to the dashboard for Free. */
export async function completeOnboarding(token: string, ob: Store): Promise<void> {
  if (ob.analysis && ob.picks.length) {
    const { answers, picks } = finishPayload(ob);
    await api(token).finishOnboarding(answers, picks);
  }
}

export function goAfterSignIn(ob: Store) {
  if (ob.plan === "pro" || ob.plan === "max") router.replace("/pay");
  else router.replace("/");
}
