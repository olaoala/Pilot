import { router } from "expo-router";
import { useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView } from "react-native";
import { useApi } from "../../auth/session";
import { Body, Button, Card, ErrorText, Field, Screen } from "../../components/ui";

export default function Ask() {
  const client = useApi();
  const [instruction, setInstruction] = useState("");
  const [context, setContext] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notices, setNotices] = useState<string[] | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    setNotices(null);
    try {
      const res = await client.request(instruction.trim(), context.trim());
      if (res.status === "waiting_for_you") {
        setInstruction("");
        setContext("");
        router.push({ pathname: "/approval/[id]", params: { id: res.id } });
      } else {
        setNotices("notices" in res && res.notices?.length ? res.notices : ["Done."]);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <ScrollView contentContainerStyle={{ flexGrow: 1 }} keyboardShouldPersistTaps="handled">
        <Screen style={{ paddingTop: 8 }}>
          <Body muted>Tell Autopilot what to do. It drafts it and asks you before anything goes out.</Body>
          <Field
            label="What should I do?"
            placeholder="Email Tunde to confirm Friday's 2pm meeting"
            multiline
            style={{ minHeight: 90, textAlignVertical: "top" }}
            value={instruction}
            onChangeText={setInstruction}
          />
          <Field
            label="Anything to reply to? (optional)"
            placeholder="Paste the message you're answering"
            multiline
            style={{ minHeight: 90, textAlignVertical: "top" }}
            value={context}
            onChangeText={setContext}
          />
          <Button title="Draft it" onPress={submit} busy={busy} disabled={!instruction.trim()} />
          <ErrorText>{error}</ErrorText>
          {notices ? (
            <Card>
              {notices.map((n, i) => (
                <Body key={i}>{n}</Body>
              ))}
            </Card>
          ) : null}
        </Screen>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
