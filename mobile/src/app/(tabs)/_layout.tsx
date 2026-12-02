import { Redirect, router } from "expo-router";
import { useEffect } from "react";
import { Tabs } from "expo-router/js-tabs";
import { ActivityIndicator, View } from "react-native";
import { useApi, useSession } from "../../auth/session";
import { colors } from "../../components/ui";

// Tabs grow with the plan: Outreach, Follow-ups, Contacts and Calls slot in here later.
export default function TabsLayout() {
  const { ready, token } = useSession();
  const client = useApi();

  // First run: onboarding comes before home.
  useEffect(() => {
    if (!ready || !token) return;
    client
      .onboarding()
      .then((s) => {
        if (!s) router.replace("/onboarding");
      })
      .catch(() => undefined);
  }, [ready, token, client]);
  if (!ready) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.accent} />
      </View>
    );
  }
  if (!token) return <Redirect href="/sign-in" />;
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.accent,
        headerStyle: { backgroundColor: colors.bg },
        headerShadowVisible: false,
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "To approve" }} />
      <Tabs.Screen name="ask" options={{ title: "Ask" }} />
      <Tabs.Screen name="reminders" options={{ title: "Reminders" }} />
      <Tabs.Screen name="inbox" options={{ title: "Updates" }} />
      <Tabs.Screen name="me" options={{ title: "Me" }} />
    </Tabs>
  );
}
