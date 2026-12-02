import { useState } from "react";
import { FlatList, RefreshControl, View } from "react-native";
import type { Reminder } from "../../api/types";
import { useApi } from "../../auth/session";
import { Body, Button, Card, Chip, Empty, ErrorText, Field, Screen } from "../../components/ui";
import { QUICK_TIMES, friendly } from "../../lib/time";
import { useLoad } from "../../lib/useLoad";

export default function Reminders() {
  const client = useApi();
  const { data, error: loadError, loading, refresh } = useLoad(() => client.reminders());
  const [text, setText] = useState("");
  const [when, setWhen] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function add() {
    setBusy(true);
    setError(null);
    try {
      await client.addReminder(text.trim(), QUICK_TIMES[when].at().toISOString());
      setText("");
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const upcoming = (data ?? []).filter((r) => r.status === "scheduled");
  const past = (data ?? []).filter((r) => r.status !== "scheduled").reverse();

  return (
    <Screen style={{ paddingTop: 8 }}>
      <Card>
        <Field label="Remind me to…" placeholder="Call the landlord" value={text} onChangeText={setText} />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {QUICK_TIMES.map((q, i) => (
            <Chip key={q.label} label={q.label} selected={i === when} onPress={() => setWhen(i)} />
          ))}
        </View>
        <Button title="Add reminder" onPress={add} busy={busy} disabled={!text.trim()} />
        <ErrorText>{error}</ErrorText>
      </Card>
      <ErrorText>{loadError}</ErrorText>
      <FlatList<Reminder>
        data={[...upcoming, ...past]}
        keyExtractor={(r) => String(r.id)}
        contentContainerStyle={{ gap: 10, flexGrow: 1 }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}
        ListEmptyComponent={data ? <Empty title="No reminders yet" hint="The free plan keeps up to 5 active at once." /> : undefined}
        renderItem={({ item }) => (
          <Card>
            <Body>{item.text}</Body>
            <Body muted>{item.status === "scheduled" ? friendly(item.due_at) : `Done, ${friendly(item.due_at)}`}</Body>
          </Card>
        )}
      />
    </Screen>
  );
}
