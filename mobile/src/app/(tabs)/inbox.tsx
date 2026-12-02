import { router } from "expo-router";
import { FlatList, Pressable, RefreshControl } from "react-native";
import type { Notification } from "../../api/types";
import { useApi } from "../../auth/session";
import { Body, Card, Empty, ErrorText, Screen } from "../../components/ui";
import { describe } from "../../lib/drafts";
import { friendly } from "../../lib/time";
import { useLoad } from "../../lib/useLoad";

function words(n: Notification): string {
  switch (n.kind) {
    case "reminder":
      return `Reminder: ${n.text ?? ""}`;
    case "approval_nudge":
      return `Still waiting for you: ${describe({ tool: n.tool ?? "", args: n.args ?? {} }).headline}`;
    case "expired":
      return n.text || "A draft expired before you answered, so nothing was sent.";
    default:
      return n.text ?? n.kind;
  }
}

export default function Inbox() {
  const client = useApi();
  // Polls while open. Push notifications replace this once the app is installable.
  const { data, error, loading, refresh } = useLoad(() => client.notifications(), 20_000);
  const items = [...(data ?? [])].reverse();

  return (
    <Screen style={{ paddingTop: 8 }}>
      <ErrorText>{error}</ErrorText>
      <FlatList<Notification>
        data={items}
        keyExtractor={(n) => String(n.id)}
        contentContainerStyle={{ gap: 10, flexGrow: 1 }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}
        ListEmptyComponent={data ? <Empty title="No updates yet" hint="Reminders and nudges about drafts show up here." /> : undefined}
        renderItem={({ item }) => (
          <Pressable
            disabled={item.kind !== "approval_nudge" || !item.ref}
            onPress={() => item.ref && router.push({ pathname: "/approval/[id]", params: { id: item.ref } })}
          >
            <Card>
              <Body>{words(item)}</Body>
              <Body muted>{friendly(item.at)}</Body>
            </Card>
          </Pressable>
        )}
      />
    </Screen>
  );
}
