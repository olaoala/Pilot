import { useState, type ReactNode } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
  type TextStyle,
  type ViewStyle,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

/** Robin's colours, from the Figma file "Robin – Onboarding design". */
export const colors = {
  bg: "#FBF9F6",
  card: "#FFFFFF",
  ink: "#17172B",
  muted: "#6E6B7B",
  line: "#ECE8E1",
  primary: "#1F2147",
  robin: "#E5533D",
  robinSoft: "#FDEEEA",
  cape: "#F6B93B",
  capeSoft: "#FEF5E1",
  leaf: "#2F7A5B",
  leafSoft: "#E6F2EC",
  onPrimary: "#FFFFFF",
  // Older names, still used by the approval screens.
  accent: "#1F2147",
  accentSoft: "#EFEEF5",
  danger: "#B4382A",
};

/** Plus Jakarta Sans, loaded in the root layout. */
export const fonts = {
  regular: "PlusJakartaSans_400Regular",
  medium: "PlusJakartaSans_500Medium",
  semibold: "PlusJakartaSans_600SemiBold",
  bold: "PlusJakartaSans_700Bold",
  extrabold: "PlusJakartaSans_800ExtraBold",
};

export const type = {
  display: { fontFamily: fonts.extrabold, fontSize: 30, lineHeight: 36, color: colors.ink, letterSpacing: -0.5 },
  title: { fontFamily: fonts.bold, fontSize: 26, lineHeight: 32, color: colors.ink, letterSpacing: -0.3 },
  heading: { fontFamily: fonts.bold, fontSize: 18, lineHeight: 26, color: colors.ink },
  body: { fontFamily: fonts.regular, fontSize: 16, lineHeight: 24, color: colors.ink },
  strong: { fontFamily: fonts.semibold, fontSize: 16, lineHeight: 22, color: colors.ink },
  small: { fontFamily: fonts.medium, fontSize: 14, lineHeight: 20, color: colors.ink },
  caption: { fontFamily: fonts.semibold, fontSize: 12, lineHeight: 16, color: colors.muted, letterSpacing: 0.4 },
} satisfies Record<string, TextStyle>;

export function Screen({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.screen, style]}>{children}</View>;
}

export function Title({ children }: { children: ReactNode }) {
  return <Text style={type.title}>{children}</Text>;
}

export function Body({ children, muted, style }: { children: ReactNode; muted?: boolean; style?: TextStyle }) {
  return <Text style={[type.body, muted && { color: colors.muted }, style]}>{children}</Text>;
}

export function Caption({ children, color, style }: { children: ReactNode; color?: string; style?: TextStyle }) {
  return <Text style={[type.caption, color ? { color } : null, style]}>{children}</Text>;
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

/** A soft panel for notes, like "Nothing gets connected yet". */
export function Note({ children, tone = "cape" }: { children: ReactNode; tone?: "cape" | "leaf" | "robin" }) {
  const bg = { cape: colors.capeSoft, leaf: colors.leafSoft, robin: colors.robinSoft }[tone];
  return (
    <View style={{ backgroundColor: bg, borderRadius: 16, paddingVertical: 14, paddingHorizontal: 16 }}>
      <Text style={type.small}>{children}</Text>
    </View>
  );
}

export function Pill({ label, tone = "robin" }: { label: string; tone?: "robin" | "cape" | "leaf" }) {
  const [bg, fg] = {
    robin: [colors.robinSoft, colors.robin],
    cape: [colors.cape, colors.ink],
    leaf: [colors.leafSoft, colors.leaf],
  }[tone];
  return (
    <View style={{ alignSelf: "flex-start", backgroundColor: bg, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 }}>
      <Text style={[type.caption, { color: fg }]}>{label}</Text>
    </View>
  );
}

export function Field(props: TextInputProps & { label: string; help?: string }) {
  const { label, help, style, ...rest } = props;
  return (
    <View style={{ gap: 8 }}>
      <Text style={[type.small, { color: colors.muted }]}>{label}</Text>
      <TextInput placeholderTextColor={colors.muted} style={[styles.input, style]} {...rest} />
      {help ? <Caption style={{ letterSpacing: 0 }}>{help}</Caption> : null}
    </View>
  );
}

export function Button({
  title,
  onPress,
  kind = "primary",
  busy,
  disabled,
}: {
  title: string;
  onPress: () => void;
  kind?: "primary" | "secondary" | "danger";
  busy?: boolean;
  disabled?: boolean;
}) {
  const off = disabled || busy;
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={off}
      style={({ pressed }) => [
        styles.button,
        kind === "primary" && { backgroundColor: colors.primary },
        kind === "secondary" && { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.line },
        kind === "danger" && { backgroundColor: "#F8E4E0" },
        (pressed || off) && { opacity: 0.55 },
      ]}
    >
      {busy ? (
        <ActivityIndicator color={kind === "primary" ? colors.onPrimary : colors.primary} />
      ) : (
        <Text
          style={[
            type.strong,
            kind === "primary" && { color: colors.onPrimary },
            kind === "danger" && { color: colors.danger },
          ]}
        >
          {title}
        </Text>
      )}
    </Pressable>
  );
}

/** A white tick, drawn so it doesn't depend on a font having the glyph. */
export function Tick({ size = 10, color = colors.onPrimary }: { size?: number; color?: string }) {
  return (
    <View
      style={{
        width: size * 0.5,
        height: size,
        borderRightWidth: 2,
        borderBottomWidth: 2,
        borderColor: color,
        transform: [{ rotate: "45deg" }],
        marginTop: -size * 0.2,
      }}
    />
  );
}

export function Chip({ label, onPress, selected }: { label: string; onPress: () => void; selected?: boolean }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={[styles.chip, selected && { backgroundColor: colors.primary, borderColor: colors.primary }]}
    >
      {selected ? <Tick size={10} /> : null}
      <Text style={[type.small, selected && { color: colors.onPrimary }]}>{label}</Text>
    </Pressable>
  );
}

export function Chips({ children }: { children: ReactNode }) {
  return <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 10 }}>{children}</View>;
}

/** A round check, ticked or empty. */
export function CheckCircle({ on, size = 26, tone = colors.robin }: { on: boolean; size?: number; tone?: string }) {
  return (
    <View
      style={{
        width: size,
        height: size,
        borderRadius: size / 2,
        alignItems: "center",
        justifyContent: "center",
        backgroundColor: on ? tone : "transparent",
        borderWidth: on ? 0 : 1.5,
        borderColor: colors.line,
      }}
    >
      {on ? <Tick size={size * 0.42} /> : null}
    </View>
  );
}

/** Robin: a red circle with a mask. */
export function RobinAvatar({ size = 40 }: { size?: number }) {
  const s = size / 40;
  return (
    <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: colors.robin, alignItems: "center", justifyContent: "center" }}>
      <View style={{ width: 26 * s, height: 10 * s, borderRadius: 5 * s, backgroundColor: colors.ink, flexDirection: "row", alignItems: "center", justifyContent: "space-around", paddingHorizontal: 3 * s }}>
        <View style={{ width: 7 * s, height: 4 * s, borderRadius: 2 * s, backgroundColor: colors.onPrimary }} />
        <View style={{ width: 7 * s, height: 4 * s, borderRadius: 2 * s, backgroundColor: colors.onPrimary }} />
      </View>
    </View>
  );
}

export function RobinSays({ children }: { children: ReactNode }) {
  return (
    <View style={{ flexDirection: "row", gap: 12, alignItems: "flex-start" }}>
      <RobinAvatar />
      <View style={styles.bubble}>
        <Text style={type.small}>{children}</Text>
      </View>
    </View>
  );
}

export function Heading({ title, sub }: { title: string; sub?: string }) {
  return (
    <View style={{ gap: 8 }}>
      <Text style={type.title}>{title}</Text>
      {sub ? <Body muted>{sub}</Body> : null}
    </View>
  );
}

export function Divider() {
  return <View style={{ height: 1, backgroundColor: colors.line }} />;
}

function Chevron() {
  return (
    <View
      style={{
        width: 8,
        height: 8,
        borderRightWidth: 1.5,
        borderBottomWidth: 1.5,
        borderColor: colors.ink,
        transform: [{ rotate: "45deg" }],
        marginTop: -4,
      }}
    />
  );
}

/** Bottom sheet with a list or custom content. */
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={{ flex: 1, backgroundColor: "rgba(23,23,43,0.35)" }} onPress={onClose} />
      <View style={[styles.sheet, { paddingBottom: 16 + insets.bottom }]}>
        <View style={{ alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.line }} />
        <Text style={type.heading}>{title}</Text>
        {children}
      </View>
    </Modal>
  );
}

/** A dropdown: shows the choice, opens a sheet to change it. */
export function Select({
  label,
  value,
  options,
  onChange,
  placeholder = "Choose",
}: {
  label: string;
  value: string | undefined;
  options: { id: string; label: string }[];
  onChange: (id: string) => void;
  placeholder?: string;
}) {
  const [open, setOpen] = useState(false);
  const current = options.find((o) => o.id === value);
  return (
    <View style={{ gap: 8, flex: 1 }}>
      <Text style={[type.small, { color: colors.muted }]}>{label}</Text>
      <Pressable accessibilityRole="button" onPress={() => setOpen(true)} style={[styles.input, styles.select]}>
        <Text numberOfLines={1} style={[type.body, { flex: 1 }, !current && { color: colors.muted }]}>
          {current?.label ?? placeholder}
        </Text>
        <Chevron />
      </Pressable>
      <Sheet open={open} onClose={() => setOpen(false)} title={label}>
        <ScrollView style={{ maxHeight: 380 }}>
          {options.map((o) => (
            <Pressable
              key={o.id}
              onPress={() => {
                onChange(o.id);
                setOpen(false);
              }}
              style={styles.sheetRow}
            >
              <Text style={[type.body, { flex: 1 }]}>{o.label}</Text>
              {o.id === value ? <CheckCircle on size={22} tone={colors.primary} /> : null}
            </Pressable>
          ))}
        </ScrollView>
      </Sheet>
    </View>
  );
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const pad = (n: number) => String(n).padStart(2, "0");

/** A date as dropdowns. `yearless` is for birthdays (value "MM-DD"); otherwise "YYYY-MM-DD". */
export function DateSelect({
  label,
  value,
  onChange,
  yearless,
}: {
  label: string;
  value: string | undefined;
  onChange: (v: string) => void;
  yearless?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const now = new Date();
  const parts = (value ?? "").split("-").map(Number);
  const [y, m, d] = yearless ? [0, parts[0], parts[1]] : parts;
  const [year, setYear] = useState(y || now.getFullYear());
  const [month, setMonth] = useState(m || now.getMonth() + 1);
  const [day, setDay] = useState(d || now.getDate());
  const shown = value ? `${d} ${MONTHS[(m || 1) - 1]}${yearless ? "" : ` ${y}`}` : undefined;
  const col = (items: { v: number; l: string }[], sel: number, set: (v: number) => void) => (
    <ScrollView style={{ flex: 1, maxHeight: 260 }} contentContainerStyle={{ gap: 6 }}>
      {items.map((it) => (
        <Pressable key={it.v} onPress={() => set(it.v)} style={[styles.dateCell, it.v === sel && { backgroundColor: colors.primary }]}>
          <Text style={[type.small, it.v === sel && { color: colors.onPrimary }]}>{it.l}</Text>
        </Pressable>
      ))}
    </ScrollView>
  );
  return (
    <View style={{ gap: 8, flex: 1 }}>
      <Text style={[type.small, { color: colors.muted }]}>{label}</Text>
      <Pressable accessibilityRole="button" onPress={() => setOpen(true)} style={[styles.input, styles.select]}>
        <Text numberOfLines={1} style={[type.body, { flex: 1 }, !shown && { color: colors.muted }]}>
          {shown ?? (yearless ? "Day and month" : "Pick a date")}
        </Text>
        <Chevron />
      </Pressable>
      <Sheet open={open} onClose={() => setOpen(false)} title={label}>
        <View style={{ flexDirection: "row", gap: 10 }}>
          {col(Array.from({ length: 31 }, (_, i) => ({ v: i + 1, l: String(i + 1) })), day, setDay)}
          {col(MONTHS.map((l, i) => ({ v: i + 1, l })), month, setMonth)}
          {yearless
            ? null
            : col(Array.from({ length: 4 }, (_, i) => ({ v: now.getFullYear() + i, l: String(now.getFullYear() + i) })), year, setYear)}
        </View>
        <Button
          title="Done"
          onPress={() => {
            const dd = Math.min(day, new Date(yearless ? 2024 : year, month, 0).getDate());
            onChange(yearless ? `${pad(month)}-${pad(dd)}` : `${year}-${pad(month)}-${pad(dd)}`);
            setOpen(false);
          }}
        />
      </Sheet>
    </View>
  );
}

export function ErrorText({ children }: { children: ReactNode }) {
  if (!children) return null;
  return <Text style={[type.small, { color: colors.danger }]}>{children}</Text>;
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <View style={styles.empty}>
      <Text style={type.heading}>{title}</Text>
      {hint ? <Body muted style={{ textAlign: "center" }}>{hint}</Body> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.bg, padding: 24, gap: 16 },
  input: {
    backgroundColor: colors.card,
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 16,
    paddingHorizontal: 16,
    paddingVertical: 14,
    fontSize: 16,
    fontFamily: fonts.regular,
    color: colors.ink,
  },
  select: { flexDirection: "row", alignItems: "center", gap: 10 },
  card: { backgroundColor: colors.card, borderRadius: 24, borderWidth: 1, borderColor: colors.line, padding: 20, gap: 14 },
  button: { borderRadius: 18, height: 56, paddingHorizontal: 16, alignItems: "center", justifyContent: "center" },
  chip: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    borderWidth: 1,
    borderColor: colors.line,
    backgroundColor: colors.card,
    borderRadius: 999,
    paddingHorizontal: 18,
    paddingVertical: 12,
  },
  bubble: {
    flex: 1,
    backgroundColor: colors.robinSoft,
    borderRadius: 18,
    borderTopLeftRadius: 4,
    paddingVertical: 12,
    paddingHorizontal: 16,
  },
  sheet: { backgroundColor: colors.bg, borderTopLeftRadius: 28, borderTopRightRadius: 28, padding: 20, gap: 16 },
  sheetRow: { flexDirection: "row", alignItems: "center", paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: colors.line },
  dateCell: { borderRadius: 12, paddingVertical: 10, alignItems: "center", backgroundColor: colors.card },
  empty: { alignItems: "center", paddingVertical: 48, gap: 8 },
});
