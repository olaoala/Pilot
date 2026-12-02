import { Redirect } from "expo-router";
import { useEffect, useState } from "react";
import { KeyboardAvoidingView, Platform, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { auth } from "../api/client";
import { DEMO_TOKEN } from "../api/demo";
import { useSession } from "../auth/session";
import { Body, Button, ErrorText, Field, Screen, Title, colors } from "../components/ui";

export default function SignIn() {
  const { token, signIn } = useSession();
  const [phone, setPhone] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testSignIn, setTestSignIn] = useState(false);

  useEffect(() => {
    auth
      .status()
      .then((s) => setTestSignIn(s.test_sign_in))
      .catch(() => undefined);
  }, []);

  if (token) return <Redirect href="/" />;

  async function run(step: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await step();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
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
      await signIn(res.token);
    });

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }}>
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        <Screen style={{ justifyContent: "center" }}>
          <Title>Autopilot</Title>
          <Body muted>Your assistant drafts the messages and reminders. Nothing goes out until you approve it.</Body>

          {sentTo === null ? (
            <View style={{ gap: 12 }}>
              <Field
                label="Phone number"
                placeholder="0803 123 4567"
                keyboardType="phone-pad"
                autoComplete="tel"
                textContentType="telephoneNumber"
                value={phone}
                onChangeText={setPhone}
              />
              <Button title="Text me a code" onPress={sendCode} busy={busy} disabled={phone.trim().length < 7} />
            </View>
          ) : (
            <View style={{ gap: 12 }}>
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

          <View style={{ gap: 6, marginTop: 12 }}>
            <Button title="Continue with Google" kind="secondary" onPress={() => undefined} disabled />
            <Body muted>Google sign-in arrives with the installable app build.</Body>
          </View>

          {testSignIn ? (
            <View style={{ gap: 6, marginTop: 12 }}>
              <Button
                title="Test without signing in"
                busy={busy}
                onPress={() =>
                  run(async () => {
                    const res = await auth.guest();
                    await signIn(res.token);
                  })
                }
              />
              <Body muted>Makes a throwaway test account on the real server. Emails go to a test outbox, never out.</Body>
            </View>
          ) : null}

          <View style={{ gap: 6, marginTop: 12 }}>
            <Button title="Try with sample data" kind="secondary" onPress={() => signIn(DEMO_TOKEN)} />
            <Body muted>Look around with made-up drafts and reminders. Nothing is sent.</Body>
          </View>
        </Screen>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}
