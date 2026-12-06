import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { open } from "../api/client";
import type { PlanInfo } from "../api/types";
import { useSession } from "../auth/session";
import { Body, Button, CheckCircle, ErrorText, Heading, Pill, RobinSays, colors, type } from "../components/ui";
import { completeOnboarding, goAfterSignIn } from "../onboarding/complete";
import { useOnboarding } from "../onboarding/store";

const ROBIN_LINE: Record<string, string> = {
  free: "Free covers the basics. You can move up any time.",
  pro: "Pro fits what you want me to do. But it's your call.",
  max: "Max is for running a business with me.",
};

/** Free, Pro and Max as tabs: tap one to see what it does. Robin suggests; the person chooses. */
export default function Plans() {
  const ob = useOnboarding();
  const { token } = useSession();
  const suggested = ob.analysis?.suggested_plan ?? "free";
  const [plans, setPlans] = useState<PlanInfo[]>(ob.analysis?.plans ?? ob.questions?.plans ?? []);
  const [note, setNote] = useState(ob.analysis?.plans_note ?? "");
  const [sel, setSel] = useState<"free" | "pro" | "max">(ob.plan ?? suggested);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (plans.length) return;
    open
      .plans()
      .then((p) => {
        setPlans(p.plans);
        setNote(p.note);
      })
      .catch((e) => setError(e.message));
  }, [plans.length]);

  const p = plans.find((x) => x.id === sel);
  const dark = sel === "pro";

  async function choose() {
    ob.choosePlan(sel);
    if (!token) return router.push("/sign-in");
    // Already signed in (redoing onboarding, or changing plan from Me).
    setBusy(true);
    setError(null);
    try {
      await completeOnboarding(token, ob);
      goAfterSignIn({ ...ob, plan: sel });
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ padding: 24, gap: 24, flexGrow: 1 }}>
        <RobinSays>{ob.analysis && sel === suggested ? `${ROBIN_LINE[sel]} ${ob.analysis.reason}` : ROBIN_LINE[sel]}</RobinSays>
        <Heading title="Pick your plan" sub="Tap a plan to see what it does. You can change any time." />
        <View style={{ flexDirection: "row", backgroundColor: colors.line, borderRadius: 18, padding: 4, gap: 4 }}>
          {plans.map((x) => (
            <Pressable
              key={x.id}
              accessibilityRole="tab"
              accessibilityState={{ selected: x.id === sel }}
              onPress={() => setSel(x.id)}
              style={{
                flex: 1,
                flexDirection: "row",
                gap: 6,
                alignItems: "center",
                justifyContent: "center",
                paddingVertical: 12,
                borderRadius: 14,
                backgroundColor: x.id === sel ? colors.primary : "transparent",
              }}
            >
              <Text style={[type.strong, { color: x.id === sel ? colors.onPrimary : colors.muted }]}>{x.name}</Text>
              {x.id === suggested ? <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: colors.cape }} /> : null}
            </Pressable>
          ))}
        </View>
        {p ? (
          <View
            style={{
              backgroundColor: dark ? colors.primary : colors.card,
              borderRadius: 28,
              padding: 24,
              gap: 18,
              borderWidth: dark ? 0 : 1.5,
              borderColor: colors.line,
            }}
          >
            {sel === suggested ? <Pill label="Robin's pick for you" tone="cape" /> : null}
            <View style={{ gap: 4 }}>
              <Text style={[type.heading, dark && { color: colors.onPrimary }]}>{p.name}</Text>
              <Text style={[type.display, dark && { color: colors.onPrimary }]}>{p.price}</Text>
              <Text style={[type.small, { color: dark ? colors.cape : colors.muted }]}>{p.per}</Text>
            </View>
            <View style={{ height: 1, backgroundColor: dark ? "rgba(255,255,255,0.15)" : colors.line }} />
            {p.items.map((it) => (
              <View key={it} style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
                <CheckCircle on size={22} tone={dark ? colors.robin : colors.leaf} />
                <Body style={{ flex: 1, ...(dark ? { color: colors.onPrimary } : null) }}>{it}</Body>
              </View>
            ))}
          </View>
        ) : null}
        {note ? <Text style={[type.caption, { letterSpacing: 0, textAlign: "center" }]}>{note}</Text> : null}
        <View style={{ flex: 1 }} />
        <ErrorText>{error}</ErrorText>
        <Button title={sel === "free" ? "Start free" : `Continue with ${p?.name ?? ""}`} onPress={choose} busy={busy} />
      </ScrollView>
    </SafeAreaView>
  );
}
