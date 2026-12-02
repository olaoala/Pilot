import { router } from "expo-router";
import { FlatList, Pressable, RefreshControl, Text, View } from "react-native";
import type { Approval } from "../../api/types";
import { useApi } from "../../auth/session";
import { Body, Card, Empty, ErrorText, Screen, colors } from "../../components/ui";
import { describe } from "../../lib/drafts";
import { friendly } from "../../lib/time";
import { useLoad } from "../../lib/useLoad";

export default function ToApprove() {
  const client = useApi();
  const { data, error, loading, refresh } = useLoad(() => client.approvals(), 30_000);

  return (
    <Screen style={{ paddingTop: 8 }}>
      <ErrorText>{error}</ErrorText>
      <FlatList<Approval>
        data={data ?? []}
        keyExtractor={(a) => a.id}
        contentContainerStyle={{ gap: 12, flexGrow: 1 }}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}
        ListEmptyComponent={
          data ? <Empty title="Nothing waiting for you" hint="When Autopilot drafts something, it shows up here to approve." /> : undefined
        }
        renderItem={({ item }) => {
          const d = describe(item);
          return (
            <Pressable onPress={() => router.push({ pathname: "/approval/[id]", params: { id: item.id } })}>
              <Card>
                <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{d.headline}</Text>
                {d.detail ? <Body>{d.detail}</Body> : null}
                <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                  <Body muted>{item.status === "delayed" ? `Asking again ${friendly(item.remind_at)}` : "Tap to review"}</Body>
                  {item.deadline ? <Body muted>Until {friendly(item.deadline)}</Body> : null}
                </View>
              </Card>
            </Pressable>
          );
        }}
      />
    </Screen>
  );
}
