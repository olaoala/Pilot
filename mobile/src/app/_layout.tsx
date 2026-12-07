import {
  PlusJakartaSans_400Regular,
  PlusJakartaSans_500Medium,
  PlusJakartaSans_600SemiBold,
  PlusJakartaSans_700Bold,
  PlusJakartaSans_800ExtraBold,
  useFonts,
} from "@expo-google-fonts/plus-jakarta-sans";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { ActivityIndicator, View } from "react-native";
import { SessionProvider } from "../auth/session";
import { colors, fonts } from "../components/ui";
import { OnboardingProvider } from "../onboarding/store";

export default function RootLayout() {
  const [loaded, failed] = useFonts({
    PlusJakartaSans_400Regular,
    PlusJakartaSans_500Medium,
    PlusJakartaSans_600SemiBold,
    PlusJakartaSans_700Bold,
    PlusJakartaSans_800ExtraBold,
  });
  if (!loaded && !failed) {
    return (
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.robin} />
      </View>
    );
  }
  return (
    <SessionProvider>
      <OnboardingProvider>
        <StatusBar style="dark" />
        <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bg } }}>
          <Stack.Screen name="(tabs)" />
          <Stack.Screen name="welcome" />
          <Stack.Screen name="onboarding" />
          <Stack.Screen name="analysis" />
          <Stack.Screen name="plans" />
          <Stack.Screen name="sign-in" />
          <Stack.Screen name="pay" />
          <Stack.Screen
            name="approval/[id]"
            options={{ headerShown: true, title: "Draft", presentation: "modal", headerTitleStyle: { fontFamily: fonts.bold } }}
          />
        </Stack>
      </OnboardingProvider>
    </SessionProvider>
  );
}
