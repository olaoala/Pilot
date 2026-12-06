import { Redirect, router } from "expo-router";
import { useEffect } from "react";
import { Tabs } from "expo-router/js-tabs";
import { ActivityIndicator, View } from "react-native";
import { useApi, useSession } from "../../auth/session";
import { colors, fonts } from "../../components/ui";

// Tabs grow with the plan: Outreach, Follow-ups, Contacts and Calls slot in here later.
export default function TabsLayout() {
  const { ready, token } = useSession();
  const client = useApi();

  // Signed in but never onboarded (an older account): onboarding first.
  useEffect(() => {
    if (!ready || !token) return;
    client
      .onboarding()
      .then((s) => {
        if (!s) router.replace("/welcome");
      })
      .catch(() => undefined);
  }, [ready, token, client]);
  if (!ready) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.robin} />
      </View>
    );
  }
  if (!token) return <Redirect href="/welcome" />;
  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: colors.robin,
        tabBarInactiveTintColor: colors.muted,
        tabBarLabelStyle: { fontFamily: fonts.semibold, fontSize: 11 },
        headerTitleStyle: { fontFamily: fonts.bold, color: colors.ink },
        headerStyle: { backgroundColor: colors.bg },
        headerShadowVisible: false,
        sceneStyle: { backgroundColor: colors.bg },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "Today", headerShown: false }} />
      <Tabs.Screen name="approve" options={{ title: "To approve" }} />
      <Tabs.Screen name="ask" options={{ title: "Ask" }} />
      <Tabs.Screen name="reminders" options={{ title: "Reminders" }} />
      <Tabs.Screen name="inbox" options={{ title: "Updates" }} />
      <Tabs.Screen name="me" options={{ title: "Me" }} />
    </Tabs>
  );
}
