import { router } from "expo-router";
import { Alert, Pressable, RefreshControl, ScrollView, Text, View } from "react-native";
import { useApi } from "../../auth/session";
import { Body, Button, Card, Divider, ErrorText, RobinAvatar, colors, type } from "../../components/ui";
import { useLoad } from "../../lib/useLoad";

/** The first dashboard: connect your apps, today's work, your goal. */
export default function Today() {
  const client = useApi();
  const state = useLoad(() => client.onboarding());
  const approvals = useLoad(() => client.approvals(), 30_000);
  const s = state.data;
  const name = s?.preferences?.name?.split(" ")[0] ?? "";
  const hour = new Date().getHours();
  const hello = hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
  const active = s?.tasks.filter((t) => t.status === "active") ?? [];
  const waiting = s?.tasks.filter((t) => t.status === "needs_plan") ?? [];
  const soon = s?.tasks.filter((t) => t.status === "coming_soon") ?? [];
  const apps = s?.apps ?? [];
  const toApprove = approvals.data?.length ?? 0;

  return (
    <ScrollView
      style={{ backgroundColor: colors.bg }}
      contentContainerStyle={{ padding: 24, gap: 20 }}
      refreshControl={<RefreshControl refreshing={state.loading} onRefresh={state.refresh} />}
    >
      <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
        <View style={{ flex: 1, gap: 4 }}>
          <Text style={type.caption}>
            {new Date().toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }).toUpperCase()}
          </Text>
          <Text style={type.title}>{name ? `${hello}, ${name}` : hello}</Text>
        </View>
        <RobinAvatar size={48} />
      </View>
      <ErrorText>{state.error}</ErrorText>

      {toApprove ? (
        <Pressable onPress={() => router.push("/approve")}>
          <View style={{ backgroundColor: colors.robinSoft, borderRadius: 20, padding: 16, flexDirection: "row", alignItems: "center" }}>
            <Text style={[type.strong, { flex: 1 }]}>{toApprove} waiting for your yes</Text>
            <Text style={[type.small, { color: colors.robin }]}>Review</Text>
          </View>
        </Pressable>
      ) : null}

      {apps.length ? (
        <View style={{ backgroundColor: colors.primary, borderRadius: 24, padding: 20, gap: 14 }}>
          <Text style={[type.heading, { color: colors.onPrimary }]}>Connect your apps so I can start</Text>
          <Text style={[type.small, { color: colors.cape }]}>
            {apps.filter((a) => a.connected).length} of {apps.length} connected
          </Text>
          {apps.map((a) => (
            <View key={a.name} style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <Body style={{ flex: 1, color: colors.onPrimary }}>{a.name}</Body>
              <Pressable
                onPress={() => Alert.alert(`Connect ${a.name}`, "Connecting apps arrives in the next update. Robin will ask for access then.")}
                style={{ backgroundColor: colors.robin, borderRadius: 999, paddingHorizontal: 14, paddingVertical: 6 }}
              >
                <Text style={[type.caption, { color: colors.onPrimary }]}>Connect</Text>
              </Pressable>
            </View>
          ))}
        </View>
      ) : null}

      {active.length ? (
        <Card>
          <Text style={[type.caption, { color: colors.robin }]}>WHAT I'M DOING FOR YOU</Text>
          {active.map((t, i) => (
            <View key={t.template_id} style={{ gap: 12 }}>
              {i ? <Divider /> : null}
              <View style={{ gap: 2 }}>
                <Text style={type.strong}>{t.name}</Text>
                <Text style={[type.small, { color: colors.muted }]}>
                  {t.category_label} · {t.acts_text}
                </Text>
              </View>
            </View>
          ))}
        </Card>
      ) : null}

      {waiting.length ? (
        <Card>
          <Text style={type.caption}>WAITING FOR A BIGGER PLAN</Text>
          {waiting.map((t) => (
            <Body key={t.template_id} muted>
              {t.name}
            </Body>
          ))}
          <Button title="See plans" kind="secondary" onPress={() => router.push("/plans")} />
        </Card>
      ) : null}

      {soon.length ? (
        <Card>
          <Text style={type.caption}>COMING SOON</Text>
          {soon.map((t) => (
            <Body key={t.template_id} muted>
              {t.name} · {t.available_from.split(" (")[0]}
            </Body>
          ))}
        </Card>
      ) : null}

      {s?.goal ? (
        <View style={{ backgroundColor: colors.leafSoft, borderRadius: 24, padding: 20, gap: 10 }}>
          <Text style={[type.caption, { color: colors.leaf }]}>YOUR GOAL</Text>
          <Text style={type.heading}>{s.goal.goal}</Text>
          <View style={{ height: 8, borderRadius: 4, backgroundColor: colors.card }}>
            <View style={{ width: "6%", height: 8, borderRadius: 4, backgroundColor: colors.leaf }} />
          </View>
          {s.goal.tasks?.[0] ? <Text style={[type.small, { color: colors.muted }]}>First step: {s.goal.tasks[0]}</Text> : null}
        </View>
      ) : null}

      {s ? (
        <Card>
          <Text style={type.caption}>TOMORROW'S BRIEF</Text>
          <Text style={type.strong}>{s.brief.arrives}</Text>
          {s.brief.lines.slice(0, 4).map((l) => (
            <Body key={l.task} muted>
              {l.line || l.task}
            </Body>
          ))}
        </Card>
      ) : null}
    </ScrollView>
  );
}
