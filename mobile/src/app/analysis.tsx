import { Redirect, router } from "expo-router";
import { ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Body, Button, Card, Chip, Chips, RobinAvatar, colors, type } from "../components/ui";
import { useOnboarding } from "../onboarding/store";

/** Robin's analysis: "Hello there", what it heard, and what it will take on. */
export default function Analysis() {
  const ob = useOnboarding();
  const a = ob.analysis;
  if (!a) return <Redirect href="/onboarding" />;
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ padding: 24, gap: 24, flexGrow: 1 }}>
        <View style={{ alignItems: "center", gap: 18, paddingTop: 24 }}>
          <RobinAvatar size={80} />
          <Text style={[type.display, { textAlign: "center" }]}>{a.greeting}</Text>
          <Body muted style={{ textAlign: "center" }}>{a.summary}</Body>
        </View>
        <Card>
          <Text style={[type.caption, { color: colors.robin }]}>WHAT I'LL TAKE ON</Text>
          {a.take_on.map((t) => (
            <View key={t} style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
              <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.robin }} />
              <Body style={{ flex: 1 }}>{t}</Body>
            </View>
          ))}
        </Card>
        {a.goal ? (
          <View style={{ backgroundColor: colors.leafSoft, borderRadius: 24, padding: 20, gap: 6 }}>
            <Text style={[type.caption, { color: colors.leaf }]}>YOUR GOAL</Text>
            <Text style={type.heading}>{a.goal}</Text>
            {a.goal_deadline ? <Text style={[type.small, { color: colors.muted }]}>By {friendlyDate(a.goal_deadline)}</Text> : null}
          </View>
        ) : null}
        {a.tools.length ? (
          <Card>
            <Text style={type.caption}>YOUR TOOLS</Text>
            <Chips>
              {a.tools.map((t) => (
                <Chip key={t} label={t} onPress={() => undefined} />
              ))}
            </Chips>
          </Card>
        ) : null}
        <View style={{ flex: 1 }} />
        <Button title="See plans" onPress={() => router.push("/plans")} />
        <Button title="Change my answers" kind="secondary" onPress={() => router.back()} />
      </ScrollView>
    </SafeAreaView>
  );
}

function friendlyDate(iso: string): string {
  const d = new Date(`${iso}T12:00:00`);
  return isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
