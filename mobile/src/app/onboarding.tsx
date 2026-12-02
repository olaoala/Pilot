import { router } from "expo-router";
import { useEffect, useMemo, useState } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import type { Answers, Onboarding, Questions, Recommendation, TaskCard } from "../api/types";
import { useApi } from "../auth/session";
import { Body, Button, Card, ErrorText, Field, Screen, Title, colors } from "../components/ui";
import { QuestionField, visible } from "../components/QuestionField";

// Onboarding, step by step, as in the design doc "Autopilot: Onboarding and Free Tier Task Mapping".
// Step 1 (sign up) happened on the sign-in screen. Styling is plain on purpose; the redesign comes later.

const FREE_TASKS = 3;
type Step = 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9; // 9 = tomorrow's morning brief preview

export default function OnboardingScreen() {
  const client = useApi();
  const [qs, setQs] = useState<Questions | null>(null);
  const [step, setStep] = useState<Step>(2);
  const [answers, setAnswers] = useState<Answers>({});
  const [goal, setGoal] = useState<Record<string, string>>({});
  const [rec, setRec] = useState<Recommendation | null>(null);
  const [picks, setPicks] = useState<string[]>([]);
  const [taskSettings, setTaskSettings] = useState<Record<string, Answers>>({});
  const [done, setDone] = useState<Onboarding | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    client.onboardingQuestions().then(setQs).catch((e) => setError(e.message));
  }, [client]);

  const set = (id: string, a: Answers[string]) => setAnswers((prev) => ({ ...prev, [id]: a }));
  const cards = useMemo(() => [...(rec?.suggested ?? []), ...(rec?.more ?? [])], [rec]);
  const pickedCards = picks.map((id) => cards.find((c) => c.id === id)).filter(Boolean) as TaskCard[];

  if (!qs) {
    return (
      <Screen>
        <ErrorText>{error}</ErrorText>
        <Body muted>Loading…</Body>
      </Screen>
    );
  }

  const meta = qs.steps.find((s) => s.step === step);
  const stepQuestions = qs.questions.filter((q) => q.step === step && visible(q, answers));

  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  function goTo(next: Step) {
    setError(null);
    // Step 3 starts with categories ticked from the roles picked in step 2.
    if (next === 3 && !answers.categories && qs) {
      const roles = answers.role?.picked ?? [];
      const ticked = new Set([...(qs.category_defaults["*"] ?? []), ...roles.flatMap((r) => qs.category_defaults[r] ?? [])]);
      set("categories", { picked: [...ticked] });
    }
    setStep(next);
  }

  const kept = answers.categories?.picked ?? [];
  const custom = answers.categories?.custom ?? [];

  // ---- the step's body ----
  let body: React.ReactNode = null;
  let next: { title: string; onPress: () => void; disabled?: boolean } | null = null;

  if (step === 2) {
    body = stepQuestions.map((q) => <QuestionField key={q.id} question={q} value={answers[q.id]} onChange={(a) => set(q.id, a)} />);
    next = { title: "Next", onPress: () => goTo(3), disabled: !(answers.role?.picked.length || answers.role?.other) };
  } else if (step === 3) {
    body = stepQuestions.map((q) => (
      <QuestionField key={q.id} question={q} value={answers[q.id]} onChange={(a) => set(q.id, a)} allowCustom />
    ));
    next = { title: "Next", onPress: () => goTo(4), disabled: kept.length === 0 };
  } else if (step === 4) {
    const perCategory = qs.questions.filter(
      (q) => q.step === 4 && ((q.category && kept.includes(q.category)) || (q.category === "custom" && custom.length > 0)),
    );
    body = (
      <>
        {perCategory.map((q) => (
          <QuestionField
            key={q.id}
            question={q.category === "custom" ? { ...q, label: `${custom.join(", ")}: which of these take too much of your day?` } : q}
            value={answers[q.id]}
            onChange={(a) => set(q.id, a)}
          />
        ))}
        <Card>
          <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{qs.goal.label}</Text>
          <Body muted>Autopilot breaks it into its own tasks. They don't use your 3 task slots.</Body>
          {qs.goal.fields.map((f) => (
            <Field
              key={f.id}
              label={f.label}
              placeholder={f.placeholder}
              value={goal[f.id] ?? ""}
              onChangeText={(t) => setGoal({ ...goal, [f.id]: t })}
            />
          ))}
        </Card>
      </>
    );
    next = { title: "Next", onPress: () => goTo(5) };
  } else if (step === 5) {
    body = stepQuestions.map((q) => <QuestionField key={q.id} question={q} value={answers[q.id]} onChange={(a) => set(q.id, a)} />);
    next = {
      title: "See my suggested tasks",
      onPress: () =>
        run("rec", async () => {
          setRec(await client.recommend(answers));
          goTo(6);
        }),
    };
  } else if (step === 6 && rec) {
    const toggle = (c: TaskCard) => {
      if (c.locked) return;
      if (picks.includes(c.id)) setPicks(picks.filter((p) => p !== c.id));
      else if (picks.length < FREE_TASKS) setPicks([...picks, c.id]);
      else setError(`The free plan includes ${FREE_TASKS} tasks. Untick one to pick another.`);
    };
    body = (
      <>
        <Body>
          {picks.length} of {FREE_TASKS} picked
        </Body>
        <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>Suggested for you</Text>
        {rec.suggested.map((c) => (
          <TaskCardView key={c.id} card={c} picked={picks.includes(c.id)} onPress={() => toggle(c)} />
        ))}
        <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>More tasks</Text>
        {rec.more.map((c) => (
          <TaskCardView key={c.id} card={c} picked={picks.includes(c.id)} onPress={() => toggle(c)} />
        ))}
      </>
    );
    next = { title: "Next", onPress: () => goTo(7), disabled: picks.length === 0 };
  } else if (step === 7) {
    body = pickedCards.map((c) => (
      <Card key={c.id}>
        <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{c.name}</Text>
        {c.setup.length === 0 ? <Body muted>Nothing to set up for this one.</Body> : null}
        {c.setup.map((q) => (
          <QuestionField
            key={q.id}
            question={q}
            value={taskSettings[c.id]?.[q.id]}
            onChange={(a) => setTaskSettings({ ...taskSettings, [c.id]: { ...taskSettings[c.id], [q.id]: a } })}
          />
        ))}
      </Card>
    ));
    next = { title: "Next", onPress: () => goTo(8) };
  } else if (step === 8) {
    const toConnect = [...new Set(pickedCards.flatMap((c) => c.tools.filter((t) => t.sign_in).map((t) => t.tool)))];
    body = (
      <>
        <Card>
          <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>Apps your tasks need</Text>
          {toConnect.length === 0 ? (
            <Body muted>Your tasks only use Autopilot's built-in tools. Nothing to connect.</Body>
          ) : (
            <>
              {toConnect.map((t) => (
                <Body key={t}>• {t}</Body>
              ))}
              <Body muted>Connecting these comes with the real connectors. In this test, nothing gets connected.</Body>
            </>
          )}
        </Card>
        {stepQuestions.map((q) => (
          <QuestionField key={q.id} question={q} value={answers[q.id]} onChange={(a) => set(q.id, a)} />
        ))}
      </>
    );
    next = {
      title: "Finish",
      onPress: () =>
        run("finish", async () => {
          const out = await client.finishOnboarding(
            answers,
            picks.map((id) => ({ id, settings: taskSettings[id] ?? {} })),
            goal.goal?.trim() ? goal : null,
          );
          setDone(out);
          setStep(9);
        }),
    };
  } else if (step === 9 && done) {
    body = <BriefPreview done={done} />;
    next = { title: "Go to home", onPress: () => router.replace("/") };
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled">
          <Screen>
            {step <= 8 && meta ? (
              <View style={{ gap: 4 }}>
                <Body muted>Step {step} of 8</Body>
                <Title>{meta.title}</Title>
                <Body muted>{meta.purpose}</Body>
              </View>
            ) : (
              <View style={{ gap: 4 }}>
                <Body muted>You're set up</Body>
                <Title>Tomorrow's morning brief</Title>
                <Body muted>A preview of what you'll get, with the tasks you picked.</Body>
              </View>
            )}
            {body}
            <ErrorText>{error}</ErrorText>
            {next ? <Button title={next.title} onPress={next.onPress} disabled={next.disabled} busy={busy !== null} /> : null}
            {step > 2 && step <= 8 ? (
              <Button title="Back" kind="secondary" onPress={() => setStep((step - 1) as Step)} />
            ) : null}
          </Screen>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function Badge({ label, tone }: { label: string; tone: "green" | "amber" | "grey" }) {
  const c = { green: [colors.accentSoft, colors.accent], amber: ["#FFF4D6", "#7A5B00"], grey: ["#EEECE7", colors.muted] }[tone];
  return (
    <View style={{ backgroundColor: c[0], borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 }}>
      <Text style={{ color: c[1], fontWeight: "600", fontSize: 13 }}>{label}</Text>
    </View>
  );
}

function TaskCardView({ card, picked, onPress }: { card: TaskCard; picked: boolean; onPress: () => void }) {
  return (
    <Pressable onPress={onPress} disabled={card.locked}>
      <View
        style={{
          backgroundColor: colors.card,
          borderRadius: 16,
          borderWidth: picked ? 2 : 1,
          borderColor: picked ? colors.accent : colors.line,
          padding: 16,
          gap: 8,
          opacity: card.locked ? 0.6 : 1,
        }}
      >
        <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>
          {picked ? "✓ " : ""}
          {card.name}
        </Text>
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
          <Badge label={card.kind === "scheduled" ? "Scheduled" : "Repetitive"} tone="grey" />
          <Badge label={card.acts_text} tone="green" />
          {card.locked ? <Badge label="🔒 Paid plan" tone="grey" /> : null}
          {card.preview ? <Badge label={`Preview · live from ${card.available_from}`} tone="amber" /> : null}
        </View>
        <Body>Works through: {card.tools.map((t) => t.tool + (t.optional ? " (optional)" : "")).join(", ")}</Body>
        {card.tools
          .filter((t) => t.note)
          .map((t) => (
            <Body key={t.tool} muted>
              {t.note}
            </Body>
          ))}
        {card.missing ? <Body muted>{card.missing}</Body> : null}
      </View>
    </Pressable>
  );
}

function BriefPreview({ done }: { done: Onboarding }) {
  const client = useApi();
  const [error, setError] = useState<string | null>(null);
  const tryable = done.tasks.filter((t) => t.try_it);
  return (
    <>
      {done.goal ? (
        <Card>
          <Body muted>Your goal</Body>
          <Body>{done.goal.understood_as}</Body>
          <Body muted>Autopilot's tasks for it: {done.goal.tasks.join(", ")}</Body>
          {done.goal.made_by === "basic" ? (
            <Body muted>Filed by matching words, because the AI isn't switched on yet.</Body>
          ) : null}
        </Card>
      ) : null}
      <Card>
        <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{done.brief.title}</Text>
        <Body muted>{done.brief.arrives}</Body>
        {done.brief.lines.map((l, i) => (
          <View key={i} style={{ gap: 2 }}>
            <Body>{l.task}</Body>
            <Body muted>{l.line}</Body>
          </View>
        ))}
        <Body muted>{done.brief.wrap_up}</Body>
      </Card>
      {tryable.length ? (
        <Card>
          <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>Try an approval now</Text>
          <Body muted>These tasks ask you first. Try one to see the draft and approve it. Nothing really sends.</Body>
          {tryable.map((t) => (
            <Button
              key={t.template_id}
              title={`Try: ${t.name}`}
              kind="secondary"
              onPress={async () => {
                setError(null);
                try {
                  const res = await client.request(t.try_it);
                  if (res.status === "waiting_for_you") router.push({ pathname: "/approval/[id]", params: { id: res.id } });
                  else setError(("notices" in res && res.notices?.[0]) || "That didn't make a draft.");
                } catch (e) {
                  setError(e instanceof Error ? e.message : "That didn't work.");
                }
              }}
            />
          ))}
          <ErrorText>{error}</ErrorText>
        </Card>
      ) : null}
    </>
  );
}
