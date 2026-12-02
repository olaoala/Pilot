import { router } from "expo-router";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import type { ConnectorStatus, Setup, TaskPlan } from "../api/types";
import { useApi } from "../auth/session";
import { Body, Button, Card, ErrorText, Field, Screen, Title, colors } from "../components/ui";

// First run: introduce yourself, list what to take off your plate, see the tools picked.
// Styling is deliberately plain; the visual design comes later.

const MAX_TASKS = 3; // free plan

const KIND: Record<TaskPlan["kind"], string> = {
  reminder: "Reminder",
  scheduled: "Repeats on a schedule",
  delegated: "I draft it, you approve",
  suggestion: "Idea",
};

const STATUS: Record<ConnectorStatus, { label: string; bg: string; fg: string }> = {
  ready: { label: "Ready", bg: colors.accentSoft, fg: colors.accent },
  test: { label: "Test only", bg: "#FFF4D6", fg: "#7A5B00" },
  coming: { label: "Coming soon", bg: "#EEECE7", fg: colors.muted },
};

export default function SetupScreen() {
  const client = useApi();
  const [about, setAbout] = useState("");
  const [tasks, setTasks] = useState<string[]>([""]);
  const [result, setResult] = useState<Setup | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    client
      .getSetup()
      .then((s) => {
        if (s) {
          setResult(s);
          setAbout(s.about);
          setTasks(s.tasks);
        }
      })
      .catch(() => undefined)
      .finally(() => setLoaded(true));
  }, [client]);

  async function run(name: string, step: () => Promise<void>) {
    setBusy(name);
    setError(null);
    try {
      await step();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  const pick = () =>
    run("pick", async () => {
      setResult(await client.saveSetup(about.trim(), tasks.map((t) => t.trim()).filter(Boolean)));
    });

  const tryNow = (step: string, i: number) =>
    run(`try${i}`, async () => {
      const res = await client.request(step);
      if (res.status === "waiting_for_you") {
        router.push({ pathname: "/approval/[id]", params: { id: res.id } });
      } else {
        setError(("notices" in res && res.notices?.[0]) || "That didn't make a draft.");
      }
    });

  if (!loaded) return <Screen>{null}</Screen>;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled">
          {result ? (
            <Screen>
              <Title>Your tools</Title>
              <Body>{result.summary}</Body>
              {result.made_by === "basic" ? (
                <Card>
                  <Body muted>
                    Basic matching: the AI isn't switched on yet, so these were picked by matching words in your tasks.
                    With the AI on, Pilot reads what you wrote and picks properly.
                  </Body>
                </Card>
              ) : null}
              {result.plan.map((t, i) => (
                <Card key={i}>
                  <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{t.task}</Text>
                  <Body muted>{KIND[t.kind]}</Body>
                  <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                    {t.connectors.map((c) => (
                      <View
                        key={c.id}
                        style={{ backgroundColor: STATUS[c.status].bg, borderRadius: 999, paddingHorizontal: 12, paddingVertical: 6 }}
                      >
                        <Text style={{ color: STATUS[c.status].fg, fontWeight: "600" }}>
                          {c.name} · {STATUS[c.status].label}
                        </Text>
                      </View>
                    ))}
                  </View>
                  <Body>{t.why}</Body>
                  {t.first_step ? (
                    <Button
                      title="Try this now"
                      kind="secondary"
                      busy={busy === `try${i}`}
                      onPress={() => tryNow(t.first_step, i)}
                    />
                  ) : null}
                </Card>
              ))}
              <ErrorText>{error}</ErrorText>
              <Button title="Looks good, go to home" onPress={() => router.replace("/")} />
              <Button title="Change my answers" kind="secondary" onPress={() => setResult(null)} />
            </Screen>
          ) : (
            <Screen>
              <Title>Introduce yourself</Title>
              <Body muted>Tell Pilot who you are and what eats your time. It picks the tools for each task.</Body>
              <Field
                label="About you"
                placeholder="I run a small catering business in Lagos. Most orders come in on WhatsApp."
                multiline
                style={{ minHeight: 100, textAlignVertical: "top" }}
                value={about}
                onChangeText={setAbout}
              />
              {tasks.map((t, i) => (
                <Field
                  key={i}
                  label={`Task ${i + 1}`}
                  placeholder={
                    ["Reply to customers asking for prices", "Remind me to pay suppliers every Friday", "Email clients their invoices"][i]
                  }
                  value={t}
                  onChangeText={(v) => setTasks(tasks.map((x, j) => (j === i ? v : x)))}
                />
              ))}
              {tasks.length < MAX_TASKS ? (
                <Button title="Add another task" kind="secondary" onPress={() => setTasks([...tasks, ""])} />
              ) : (
                <Body muted>The free plan covers {MAX_TASKS} tasks.</Body>
              )}
              <ErrorText>{error}</ErrorText>
              <Button
                title="Pick my tools"
                busy={busy === "pick"}
                disabled={!about.trim() || !tasks.some((t) => t.trim())}
                onPress={pick}
              />
            </Screen>
          )}
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
