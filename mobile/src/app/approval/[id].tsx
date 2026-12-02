import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { ScrollView, View } from "react-native";
import { useApi } from "../../auth/session";
import { Body, Button, Card, Chip, ErrorText, Field, Screen, Title } from "../../components/ui";
import { describe } from "../../lib/drafts";
import { QUICK_TIMES, friendly } from "../../lib/time";
import { useLoad } from "../../lib/useLoad";

export default function ApprovalScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const client = useApi();
  const { data, error: loadError } = useLoad(() => client.approvals());
  const draft = data?.find((a) => a.id === id);

  const [editing, setEditing] = useState<Record<string, string> | null>(null);
  const [laterOpen, setLaterOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);

  async function act(name: string, run: () => Promise<unknown>, message: string) {
    setBusy(name);
    setError(null);
    try {
      const res = (await run()) as { status?: string } | null;
      if (res?.status === "waiting_for_you") {
        setEditing(null);
        setDone(null);
        router.replace({ pathname: "/approval/[id]", params: { id } }); // the edited draft is back for review
        return;
      }
      setDone(message);
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(null);
    }
  }

  if (done) {
    return (
      <Screen>
        <Title>{done}</Title>
        <Button title="Back" onPress={() => router.back()} />
      </Screen>
    );
  }
  if (!draft) {
    return (
      <Screen>
        <ErrorText>{loadError}</ErrorText>
        <Body muted>{data ? "This draft is no longer waiting. It may have been handled already." : "Loading…"}</Body>
      </Screen>
    );
  }

  const d = describe(draft);
  const fields = Object.entries(draft.args).filter(([, v]) => typeof v === "string") as [string, string][];

  return (
    <ScrollView contentContainerStyle={{ flexGrow: 1 }}>
      <Screen>
        <Title>{d.headline}</Title>
        {draft.deadline ? <Body muted>Needs an answer by {friendly(draft.deadline)}</Body> : null}

        <Card>
          {editing
            ? fields.map(([k]) => (
                <Field
                  key={k}
                  label={k}
                  value={editing[k]}
                  multiline={k === "body"}
                  style={k === "body" ? { minHeight: 140, textAlignVertical: "top" } : undefined}
                  onChangeText={(v) => setEditing({ ...editing, [k]: v })}
                />
              ))
            : fields.map(([k, v]) => (
                <View key={k} style={{ gap: 2 }}>
                  <Body muted>{k}</Body>
                  <Body>{v}</Body>
                </View>
              ))}
        </Card>

        <ErrorText>{error}</ErrorText>

        {editing ? (
          <View style={{ gap: 10 }}>
            <Button
              title="Save changes"
              busy={busy === "edit"}
              onPress={() => {
                const changed = Object.fromEntries(Object.entries(editing).filter(([k, v]) => draft.args[k] !== v));
                if (Object.keys(changed).length === 0) return setEditing(null);
                act("edit", () => client.decide(draft.id, { action: "edit", args: changed }), "Changes saved");
              }}
            />
            <Button title="Cancel" kind="secondary" onPress={() => setEditing(null)} />
          </View>
        ) : (
          <View style={{ gap: 10 }}>
            <Button
              title="Approve and send"
              busy={busy === "approve"}
              onPress={() =>
                act("approve", () => client.decide(draft.id, { action: "approve", content_hash: draft.content_hash }), "Sent")
              }
            />
            <Button title="Edit" kind="secondary" onPress={() => setEditing(Object.fromEntries(fields))} />
            <Button title="Ask me later" kind="secondary" onPress={() => setLaterOpen(!laterOpen)} />
            {laterOpen ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
                {QUICK_TIMES.map((q) => (
                  <Chip
                    key={q.label}
                    label={q.label}
                    onPress={() =>
                      act("delay", () => client.decide(draft.id, { action: "delay", until: q.at().toISOString() }), `I'll ask again ${friendly(q.at().toISOString())}`)
                    }
                  />
                ))}
              </View>
            ) : null}
            <Button
              title="Don't send"
              kind="danger"
              busy={busy === "reject"}
              onPress={() => act("reject", () => client.decide(draft.id, { action: "reject" }), "Dropped. Nothing was sent.")}
            />
          </View>
        )}
      </Screen>
    </ScrollView>
  );
}
