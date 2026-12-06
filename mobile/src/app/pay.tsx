import { router } from "expo-router";
import { useEffect, useState } from "react";
import { Linking, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { ApiError, open } from "../api/client";
import type { PlanInfo } from "../api/types";
import { useApi } from "../auth/session";
import { Button, Card, Chip, Chips, Divider, ErrorText, Heading, Note, RobinSays, colors, type } from "../components/ui";
import { useOnboarding } from "../onboarding/store";

/** Pro and Max: confirm, then pay in naira on Paystack's page. Robin never sees card details. */
export default function Pay() {
  const ob = useOnboarding();
  const client = useApi();
  const plan = ob.plan === "max" ? "max" : "pro";
  const [period, setPeriod] = useState<"month" | "week">(ob.period);
  const [info, setInfo] = useState<PlanInfo | null>(null);
  const [paymentsOn, setPaymentsOn] = useState<boolean | null>(null);
  const [isTest, setIsTest] = useState(false);
  const [reference, setReference] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    open
      .plans()
      .then((p) => {
        setInfo(p.plans.find((x) => x.id === plan) ?? null);
        setPaymentsOn(p.payments_on);
      })
      .catch((e) => setError(e.message));
    client
      .me()
      .then((me) => setIsTest(me.sign_ins.some((s) => s.provider === "guest")))
      .catch(() => undefined);
  }, [client, plan]);

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (e instanceof ApiError && e.status === 503) setPaymentsOn(false);
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const price = info ? (period === "month" ? info.month : info.week) : "…";
  const name = plan === "max" ? "Max" : "Pro";

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ padding: 24, gap: 24, flexGrow: 1 }}>
        <RobinSays>Almost done. Once this goes through, I'll get to work.</RobinSays>
        <Heading title="Confirm your plan" sub="You're paying in naira through Paystack." />
        <Card>
          <Line label={`Robin ${name}`} value={price ?? "…"} strong />
          <Line label="Billed" value={period === "month" ? "Monthly" : "Weekly"} />
          <Line label="Renews" value="No, you top up when it ends" />
          <Divider />
          <Line label="Total today" value={price ?? "…"} strong color={colors.robin} />
        </Card>
        <View style={{ gap: 14 }}>
          <Text style={type.heading}>Pay for</Text>
          <Chips>
            <Chip label={`A month · ${info?.month ?? ""}`} selected={period === "month"} onPress={() => setPeriod("month")} />
            <Chip label={`A week · ${info?.week ?? ""}`} selected={period === "week"} onPress={() => setPeriod("week")} />
          </Chips>
        </View>
        <Note tone="leaf">Secured by Paystack. Pay by card, bank transfer or USSD on Paystack's page. Robin never sees your card details.</Note>
        {paymentsOn === false ? (
          <Note>Payments aren't switched on yet. {isTest ? "As a test account, you can try this plan for free." : "You can start on Free and move up later."}</Note>
        ) : null}
        <View style={{ flex: 1 }} />
        <ErrorText>{paymentsOn === false ? null : error}</ErrorText>
        {paymentsOn === false ? (
          <>
            {isTest ? (
              <Button
                title={`Try ${name} free (test account)`}
                busy={busy}
                onPress={() => run(async () => {
                  await client.testUpgrade(plan);
                  router.replace("/");
                })}
              />
            ) : null}
            <Button title="Continue on Free for now" kind="secondary" onPress={() => router.replace("/")} />
          </>
        ) : reference ? (
          <>
            <Button
              title="I've paid"
              busy={busy}
              onPress={() => run(async () => {
                const r = await client.verifyPayment(reference);
                if (r.paid) router.replace("/");
                else setError("Paystack hasn't confirmed the payment yet. Give it a minute and try again.");
              })}
            />
            <Button title="Open Paystack again" kind="secondary" onPress={() => run(async () => {
              const r = await client.checkout(plan, period, ob.answers.email?.value);
              setReference(r.reference);
              await Linking.openURL(r.authorization_url);
            })} />
          </>
        ) : (
          <>
            <Button
              title="Pay with Paystack"
              busy={busy || paymentsOn === null}
              onPress={() => run(async () => {
                const r = await client.checkout(plan, period, ob.answers.email?.value);
                setReference(r.reference);
                await Linking.openURL(r.authorization_url);
              })}
            />
            <Button title="Back to plans" kind="secondary" onPress={() => router.replace("/plans")} />
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}

function Line({ label, value, strong, color }: { label: string; value: string; strong?: boolean; color?: string }) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
      <Text style={[strong ? type.body : type.small, { flex: 1, color: strong ? colors.ink : colors.muted }]}>{label}</Text>
      <Text style={[type.strong, color ? { color } : null]}>{value}</Text>
    </View>
  );
}
