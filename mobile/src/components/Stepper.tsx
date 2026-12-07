import { Fragment } from "react";
import { Pressable, Text, View } from "react-native";
import { Tick, colors, type } from "./ui";

/** The tappable stepper at the top of onboarding. Done and current steps can be tapped to go back. */
export function Stepper({
  steps,
  current,
  reached,
  onGo,
}: {
  steps: string[];
  current: number;
  /** The furthest step reached; steps up to it can be tapped. */
  reached: number;
  onGo: (step: number) => void;
}) {
  return (
    <View style={{ gap: 12 }}>
      <View style={{ flexDirection: "row", alignItems: "center" }}>
        {steps.map((name, i) => {
          const n = i + 1;
          const done = n < current || (n <= reached && n !== current);
          const isCurrent = n === current;
          return (
            <Fragment key={name}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`Step ${n}, ${name}`}
                disabled={n > reached}
                onPress={() => onGo(n)}
                hitSlop={8}
                style={{
                  width: 28,
                  height: 28,
                  borderRadius: 14,
                  alignItems: "center",
                  justifyContent: "center",
                  backgroundColor: isCurrent ? colors.robin : done ? colors.primary : colors.card,
                  borderWidth: isCurrent || done ? 0 : 1.5,
                  borderColor: colors.line,
                }}
              >
                {done && !isCurrent ? (
                  <Tick size={10} />
                ) : (
                  <Text style={[type.caption, { color: isCurrent ? colors.onPrimary : colors.muted }]}>{n}</Text>
                )}
              </Pressable>
              {n < steps.length ? (
                <View style={{ flex: 1, height: 2, backgroundColor: n < Math.max(current, reached) ? colors.primary : colors.line }} />
              ) : null}
            </Fragment>
          );
        })}
      </View>
      <View style={{ flexDirection: "row", gap: 6 }}>
        <Text style={[type.caption, { color: colors.robin }]}>
          STEP {current} OF {steps.length}
        </Text>
        <Text style={type.caption}>·  {steps[current - 1]}</Text>
      </View>
    </View>
  );
}
