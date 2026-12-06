import { Redirect, router } from "expo-router";
import { useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, Text, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { auth } from "../api/client";
import { useSession } from "../auth/session";
import { Body, Button, Divider, ErrorText, Field, Pill, RobinAvatar, colors, type } from "../components/ui";
import { completeOnboarding, goAfterSignIn } from "../onboarding/complete";
import { useOnboarding } from "../onboarding/store";

export default function SignIn() {
  const { token, signIn } = useSession();
  const ob = useOnboarding();
  const fromOnboarding = Boolean(ob.analysis);
  const [phone, setPhone] = useState(ob.answers.phone_number?.value ?? "");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testSignIn, setTestSignIn] = useState(false);
  const finishing = useRef(false);

  useEffect(() => {
    auth
      .status()
      .then((s) => setTestSignIn(s.test_sign_in))
      .catch(() => undefined);
  }, []);

  if (token && !finishing.current) return <Redirect href="/" />;

  async function run(step: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await step();
    } catch (e) {
      finishing.current = false;
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  /** Save the onboarding under the new account, then on to Paystack or the dashboard. */
  async function done(newToken: string) {
    finishing.current = true;
    await completeOnboarding(newToken, ob);
    await signIn(newToken);
    if (fromOnboarding) goAfterSignIn(ob);
    else router.replace("/");
  }

  const sendCode = () =>
    run(async () => {
      const res = (await auth.startPhone(phone)) as { phone?: string };
      setSentTo(res.phone ?? phone);
      setCode("");
    });

  const verify = () =>
    run(async () => {
      const res = await auth.verifyPhone(sentTo ?? phone, code);
      await done(res.token);
    });

  const planName = ob.plan ? ob.plan[0].toUpperCase() + ob.plan.slice(1) : null;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <ScrollView contentContainerStyle={{ padding: 24, gap: 24, flexGrow: 1 }} keyboardShouldPersistTaps="handled">
          <View style={{ alignItems: "center", gap: 14, paddingTop: 40 }}>
            <RobinAvatar size={64} />
            <Text style={[type.display, { textAlign: "center" }]}>{fromOnboarding ? "Save your setup" : "Welcome back"}</Text>
            <Body muted style={{ textAlign: "center" }}>
              {fromOnboarding ? "Sign in so I remember everything you just told me." : "Sign in to pick up where you left off."}
            </Body>
            {fromOnboarding && planName ? (
              <Pill label={planName === "Free" ? "Free plan" : `${planName} plan · you'll pay after this`} />
            ) : null}
          </View>

          <View style={{ gap: 6 }}>
            <Button title="Continue with Google" kind="secondary" onPress={() => undefined} disabled />
            <Text style={[type.caption, { letterSpacing: 0, textAlign: "center" }]}>Google sign-in arrives with the installable app build.</Text>
          </View>

          <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <View style={{ flex: 1 }}>
              <Divider />
            </View>
            <Text style={[type.small, { color: colors.muted }]}>or</Text>
            <View style={{ flex: 1 }}>
              <Divider />
            </View>
          </View>

          {sentTo === null ? (
            <View style={{ gap: 16 }}>
              <Field
                label="Phone number"
                placeholder="0803 123 4567"
                keyboardType="phone-pad"
                autoComplete="tel"
                textContentType="telephoneNumber"
                value={phone}
                onChangeText={setPhone}
              />
              <Button title="Send me a code" onPress={sendCode} busy={busy} disabled={phone.trim().length < 7} />
            </View>
          ) : (
            <View style={{ gap: 16 }}>
              <Body>We texted a 6-digit code to {sentTo}.</Body>
              <Field
                label="Code"
                placeholder="123456"
                keyboardType="number-pad"
                autoComplete="sms-otp"
                textContentType="oneTimeCode"
                maxLength={6}
                value={code}
                onChangeText={setCode}
              />
              <Button title="Sign in" onPress={verify} busy={busy} disabled={code.length !== 6} />
              <Button title="Use a different number" kind="secondary" onPress={() => setSentTo(null)} />
            </View>
          )}

          <ErrorText>{error}</ErrorText>

          {testSignIn ? (
            <View style={{ gap: 6 }}>
              <Button
                title="Test without signing in"
                kind="secondary"
                busy={busy}
                onPress={() =>
                  run(async () => {
                    const res = await auth.guest();
                    await done(res.token);
                  })
                }
              />
              <Text style={[type.caption, { letterSpacing: 0, textAlign: "center" }]}>
                Makes a throwaway test account on the real server. Emails go to a test outbox, never out.
              </Text>
            </View>
          ) : null}
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
