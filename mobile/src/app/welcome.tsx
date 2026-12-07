import { router } from "expo-router";
import { Pressable, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Body, Button, RobinAvatar, colors, type } from "../components/ui";
import { useOnboarding } from "../onboarding/store";

const PROMISES: [string, string][] = [
  [colors.leaf, "Replies, follow-ups and reminders, drafted for you"],
  [colors.cape, "A morning brief that plans your day"],
  [colors.robin, "You approve everything before it happens"],
];

export default function Welcome() {
  const ob = useOnboarding();
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <ScrollView contentContainerStyle={{ flexGrow: 1, padding: 24, gap: 28 }}>
        <View style={{ alignItems: "center", gap: 18, paddingTop: 48 }}>
          <RobinAvatar size={112} />
          <View style={{ width: 170, height: 22, borderRadius: 11, backgroundColor: colors.capeSoft, marginTop: -6 }} />
          <Text style={[type.display, { fontSize: 34, lineHeight: 40 }]}>Meet Robin</Text>
          <Body muted style={{ textAlign: "center" }}>
            Your personal sidekick. Robin takes the repetitive things off your plate, and nothing goes out until you say yes.
          </Body>
        </View>
        <View style={{ flex: 1 }} />
        <View style={{ gap: 14 }}>
          {PROMISES.map(([c, t]) => (
            <View key={t} style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
              <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: c }} />
              <Text style={[type.small, { flex: 1 }]}>{t}</Text>
            </View>
          ))}
        </View>
        <Button
          title="Get started"
          onPress={() => {
            ob.reset();
            router.push("/onboarding");
          }}
        />
        <Pressable onPress={() => router.push("/sign-in")} style={{ alignItems: "center" }}>
          <Text style={[type.small, { color: colors.muted, textAlign: "center" }]}>
            Takes about 3 minutes. Already have an account? <Text style={{ color: colors.robin }}>Sign in</Text>
          </Text>
        </Pressable>
      </ScrollView>
    </SafeAreaView>
  );
}
