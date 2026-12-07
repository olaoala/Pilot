import { router } from "expo-router";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, TextInput, View, type ScrollViewInstance } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { open } from "../api/client";
import type { Answer, AutomateList, AutomateOption, Question } from "../api/types";
import { JobSearch, QuestionField } from "../components/QuestionField";
import { Stepper } from "../components/Stepper";
import {
  Body,
  Button,
  Card,
  CheckCircle,
  DateSelect,
  Divider,
  ErrorText,
  Field,
  Heading,
  Note,
  Pill,
  RobinSays,
  Select,
  colors,
  fonts,
  type,
} from "../components/ui";
import { stepProblem, useOnboarding, visible } from "../onboarding/store";

// Robin's onboarding, as in the Figma design approved on 6 Dec 2026. It all happens before sign-in.
const STEPS = ["About you", "What you do", "Automate", "Details", "Goal", "Tools"];
const TONE: Record<string, "robin" | "cape" | "leaf"> = { work: "robin", money: "cape", home: "leaf", health: "leaf", farm: "leaf" };

export default function OnboardingScreen() {
  const ob = useOnboarding();
  const { questions: qs, answers } = ob;
  const [step, setStep] = useState(1);
  const [reached, setReached] = useState(1);
  const [list, setList] = useState<AutomateList | null>(null);
  const [showMore, setShowMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const scroll = useRef<ScrollViewInstance>(null);

  useEffect(() => {
    if (!qs) open.questions().then(ob.setQuestions).catch((e) => setError(e.message));
  }, [qs, ob.setQuestions]);

  // Step 3's list is built from steps 1 and 2, so rebuild it whenever we arrive there.
  useEffect(() => {
    if (step !== 3) return;
    setList(null);
    open.automate(answers).then(setList).catch((e) => setError(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step]);

  const name = (answers.name?.value ?? "").trim().split(" ")[0];
  const byId = useMemo(() => Object.fromEntries((qs?.questions ?? []).map((q) => [q.id, q])), [qs]);
  const field = (id: string) =>
    byId[id] ? <QuestionField key={id} question={byId[id]} value={answers[id]} onChange={(a) => ob.answer(id, a)} /> : null;

  if (!qs) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg, padding: 24, gap: 12 }}>
        <ErrorText>{error}</ErrorText>
        <Body muted>Getting Robin ready…</Body>
      </SafeAreaView>
    );
  }

  function go(n: number) {
    setError(null);
    setStep(n);
    setReached((r) => Math.max(r, n));
    scroll.current?.scrollTo({ y: 0, animated: false });
  }

  async function next() {
    const problem = stepProblem(step, ob);
    if (problem) return setError(problem);
    if (step < 6) return go(step + 1);
    setBusy(true);
    setError(null);
    try {
      ob.setAnalysis(await open.analyse(answers, ob.picks));
      router.push("/analysis");
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  // ---- each step ----
  let robin = "";
  let heading: ReactNode = null;
  let body: ReactNode = null;
  let cta = "Continue";

  if (step === 1) {
    robin = "Hi, I'm Robin! Let's start with you, so I can plan around your day.";
    heading = <Heading title="About you" />;
    body = (
      <>
        {field("name")}
        <Row>{field("birthday")}{field("age_range")}</Row>
        {field("phone_number")}
        {field("email")}
        <View style={{ gap: 14, marginTop: 8 }}>
          <Text style={type.heading}>Your day</Text>
          <Row>{field("wake")}{field("sleep")}</Row>
          {field("brief_time")}
        </View>
        <Text style={[type.caption, { letterSpacing: 0 }]}>
          We use your birthday to wish you well. Your phone type is detected automatically.
        </Text>
      </>
    );
  } else if (step === 2) {
    robin = name ? `Nice to meet you, ${name}. What keeps you busy?` : "Nice to meet you. What keeps you busy?";
    heading = <Heading title="What do you do?" sub="Search for your work. Pick more than one if you wear many hats." />;
    const followUps = qs.questions.filter((q) => q.step === 2 && q.card && visible(q, answers, qs));
    const cards = [...new Set(followUps.map((q) => q.card as string))];
    const life = byId.life;
    const lifeCards = cards.filter((c) => followUps.some((q) => q.card === c && q.show_if?.life));
    body = (
      <>
        <JobSearch question={byId.jobs} value={answers.jobs} popular={qs.popular_jobs} onChange={(a) => ob.answer("jobs", a)} />
        {cards.filter((c) => !lifeCards.includes(c)).map((c) => (
          <FollowUps key={c} title={c} questions={followUps.filter((q) => q.card === c)} />
        ))}
        {life ? field("life") : null}
        {lifeCards.map((c) => (
          <FollowUps key={c} title={c} questions={followUps.filter((q) => q.card === c)} />
        ))}
      </>
    );
  } else if (step === 3) {
    robin = "Here's what I can take off your plate, based on your work and your life.";
    heading = <Heading title="What would you like to automate?" sub="One list, built from your answers. Pick as many as you like." />;
    const row = (o: AutomateOption) => <OptionRow key={o.id} option={o} on={ob.picks.includes(o.id)} onPress={() => ob.togglePick(o)} />;
    body = !list ? (
      <Body muted>Robin is putting your list together…</Body>
    ) : (
      <>
        <View style={{ gap: 10 }}>{list.options.map(row)}</View>
        {list.more.length ? (
          <>
            <Pressable onPress={() => setShowMore(!showMore)}>
              <Text style={[type.strong, { color: colors.robin }]}>{showMore ? "Hide more ideas" : `More ideas (${list.more.length})`}</Text>
            </Pressable>
            {showMore ? <View style={{ gap: 10 }}>{list.more.map(row)}</View> : null}
          </>
        ) : null}
        <Field
          label="Something else?"
          placeholder="Tell Robin in your own words"
          value={answers.automate_other?.value ?? ""}
          onChangeText={(value) => ob.answer("automate_other", { value })}
        />
      </>
    );
    if (ob.picks.length) cta = `Continue · ${ob.picks.length} picked`;
  } else if (step === 4) {
    const picked = ob.picks.map((id) => ob.options[id]).filter(Boolean);
    const cats = [...new Set(picked.map((o) => o.category))];
    const labels = cats.map((c) => answers[`category_name_${c}`]?.value || picked.find((o) => o.category === c)!.category_label);
    robin = `I've sorted what you picked into ${joinList(labels)}. I just need a few details.`;
    heading = <Heading title="A few details" sub="Only what I need to do these well. Everything else is already set from your answers." />;
    body = cats.map((c, i) => (
      <CategoryCard key={c} id={c} label={labels[i]} options={picked.filter((o) => o.category === c)} />
    ));
  } else if (step === 5) {
    robin = "Now the big one. What do you want to make happen? I'll break it into steps and keep you on it.";
    heading = <Heading title="Your goal" sub="Just one to start. You can add more later." />;
    body = (
      <>
        {field("goal")}
        {field("goal_category")}
        <Row>{field("goal_deadline")}{field("goal_check_in")}</Row>
        <Note tone="leaf">Robin will suggest the first few steps once you've signed in. You can change them any time.</Note>
      </>
    );
  } else {
    robin = "Last one. What do you already use? I'll work with your tools, not around them.";
    heading = <Heading title="Your tools" sub="Pick what you use. You'll connect them after you sign in." />;
    body = (
      <>
        {qs.questions.filter((q) => q.step === 6).map((q) => field(q.id))}
        <Note>Nothing gets connected yet. I only ask for access once you've picked a plan and signed in.</Note>
      </>
    );
    cta = "See what Robin found";
  }

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView ref={scroll} contentContainerStyle={{ padding: 24, gap: 28, flexGrow: 1 }} keyboardShouldPersistTaps="handled">
          <Stepper steps={STEPS} current={step} reached={reached} onGo={go} />
          <RobinSays>{robin}</RobinSays>
          {heading}
          {body}
          <View style={{ flex: 1 }} />
          <ErrorText>{error}</ErrorText>
          <Button title={cta} onPress={next} busy={busy} />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

// ---- pieces that read the onboarding store ----
function FollowUps({ title, questions }: { title: string; questions: Question[] }) {
  const ob = useOnboarding();
  return (
    <Card style={{ gap: 18 }}>
      <Text style={[type.caption, { color: colors.robin }]}>{title.toUpperCase()}</Text>
      {questions.map((q) => (
        <QuestionField key={q.id} question={q} value={ob.answers[q.id]} onChange={(a) => ob.answer(q.id, a)} />
      ))}
    </Card>
  );
}

function CategoryCard({ id, label, options }: { id: string; label: string; options: AutomateOption[] }) {
  const ob = useOnboarding();
  const [renaming, setRenaming] = useState(false);
  return (
    <Card style={{ gap: 16 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        {renaming ? (
          <TextInput
            autoFocus
            defaultValue={label}
            onEndEditing={(e) => {
              ob.answer(`category_name_${id}`, { value: e.nativeEvent.text.trim() });
              setRenaming(false);
            }}
            style={{ flex: 1, fontFamily: fonts.semibold, fontSize: 14, color: colors.ink, borderBottomWidth: 1, borderColor: colors.line, paddingVertical: 4 }}
          />
        ) : (
          <>
            <Pill label={label.toUpperCase()} tone={TONE[id] ?? "robin"} />
            <View style={{ flex: 1 }} />
            <Pressable onPress={() => setRenaming(true)} hitSlop={8}>
              <Text style={[type.small, { color: colors.muted }]}>Rename</Text>
            </Pressable>
          </>
        )}
      </View>
      {options.map((o) => (
        <View key={o.id} style={{ gap: 12 }}>
          <Divider />
          <Text style={type.strong}>{o.name}</Text>
          {o.details.length ? (
            <View style={{ gap: 14 }}>
              {pairs(o.details).map((pair) => (
                <Row key={pair.map((d) => d.id).join()}>
                  {pair.map((d) => (
                    <Detail key={d.id} pick={o.id} q={d} />
                  ))}
                </Row>
              ))}
            </View>
          ) : (
            <Body muted>Nothing to set. Robin has what it needs.</Body>
          )}
        </View>
      ))}
    </Card>
  );
}

function Detail({ pick, q }: { pick: string; q: Question }) {
  const ob = useOnboarding();
  const v = ob.details[pick]?.[q.id];
  const set = (a: Answer) => ob.setDetail(pick, q.id, a);
  if (q.type === "date") return <DateSelect label={q.label} value={v?.value} onChange={(value) => set({ value })} />;
  if (q.type === "dropdown")
    return <Select label={q.label} value={v?.picked?.[0]} options={q.options ?? []} onChange={(id) => set({ picked: [id] })} />;
  return (
    <View style={{ flex: 1 }}>
      <QuestionField question={q} value={v} onChange={set} />
    </View>
  );
}

function Row({ children }: { children: ReactNode }) {
  return <View style={{ flexDirection: "row", gap: 12 }}>{children}</View>;
}

/** Dropdowns and dates sit two to a row; chip questions take a row of their own. */
function pairs(details: Question[]): Question[][] {
  const out: Question[][] = [];
  for (const d of details) {
    const last = out[out.length - 1];
    const small = d.type === "dropdown" || d.type === "date";
    if (small && last && last.length === 1 && (last[0].type === "dropdown" || last[0].type === "date")) last.push(d);
    else out.push([d]);
  }
  return out;
}

function joinList(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`;
}

function OptionRow({ option, on, onPress }: { option: AutomateOption; on: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked: on }}
      onPress={onPress}
      style={{
        flexDirection: "row",
        alignItems: "center",
        gap: 14,
        paddingVertical: 16,
        paddingHorizontal: 18,
        borderRadius: 20,
        backgroundColor: on ? colors.robinSoft : colors.card,
        borderWidth: on ? 1.5 : 1,
        borderColor: on ? colors.robin : colors.line,
      }}
    >
      <CheckCircle on={on} />
      <View style={{ flex: 1, gap: 4 }}>
        <Text style={type.strong}>{option.name}</Text>
        <Text style={[type.caption, { letterSpacing: 0 }]}>
          {option.why}
          {option.plan !== "free" ? ` · ${option.plan === "pro" ? "Pro" : "Max"}` : ""}
          {!option.live ? ` · coming in ${option.available_from.split(" (")[0]}` : ""}
        </Text>
      </View>
    </Pressable>
  );
}

