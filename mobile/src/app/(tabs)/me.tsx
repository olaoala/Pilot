import { router } from "expo-router";
import { ScrollView } from "react-native";
import { useApi, useSession } from "../../auth/session";
import { useOnboarding } from "../../onboarding/store";
import { Body, Button, Card, ErrorText, Screen } from "../../components/ui";
import { API_URL } from "../../config";
import { useLoad } from "../../lib/useLoad";

export default function Me() {
  const client = useApi();
  const { signOut } = useSession();
  const ob = useOnboarding();
  const me = useLoad(() => client.me());
  const usage = useLoad(() => client.usage());

  const signIns = me.data?.sign_ins ?? [];
  const u = usage.data;

  return (
    <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
      <Screen style={{ paddingTop: 8 }}>
        <Card>
          <Body muted>Plan</Body>
          <Body>
            {me.data ? me.data.plan[0].toUpperCase() + me.data.plan.slice(1) : "…"}
            {me.data?.paid_until ? ` · paid until ${new Date(me.data.paid_until).toLocaleDateString("en-GB")}` : ""}
          </Body>
          <Body muted>Signed in with</Body>
          {signIns.map((s) => (
            <Body key={`${s.provider}:${s.subject}`}>
              {s.provider === "phone"
                ? `Phone ${s.subject}`
                : s.provider === "google"
                  ? `Google ${s.email ?? ""}`
                  : s.provider === "guest"
                    ? "Test account (no sign-in)"
                    : s.subject}
            </Body>
          ))}
        </Card>
        {u ? (
          <Card>
            <Body muted>AI use this month</Body>
            <Body>
              {u.budget_usd == null
                ? `$${u.spent_usd.toFixed(2)} used`
                : `${Math.min(100, Math.round((u.spent_usd / u.budget_usd) * 100))}% of this month's allowance used`}
            </Body>
          </Card>
        ) : null}
        <ErrorText>{me.error ?? usage.error}</ErrorText>
        <Button title="Change plan" kind="secondary" onPress={() => router.push("/plans")} />
        <Button
          title="Redo onboarding"
          kind="secondary"
          onPress={() => {
            ob.reset();
            router.push("/onboarding");
          }}
        />
        <Button title="Sign out" kind="danger" onPress={signOut} />
        <Body muted>Server: {API_URL}</Body>
      </Screen>
    </ScrollView>
  );
}
