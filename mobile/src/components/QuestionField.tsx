import { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import type { Answer, Option, Question } from "../api/types";
import { Caption, Chip, Chips, DateSelect, Field, Select, colors, fonts, type } from "./ui";

/** One question, drawn the way the design shows its type: chips, dropdown, date or text. */
export function QuestionField({
  question,
  value,
  onChange,
}: {
  question: Question;
  value: Answer | undefined;
  onChange: (a: Answer) => void;
}) {
  const picked = value?.picked ?? [];
  const [otherOpen, setOtherOpen] = useState(Boolean(value?.other));
  const t = question.type;

  if (t === "text" || t === "email" || t === "phone") {
    return (
      <Field
        label={question.label}
        help={question.help}
        placeholder={question.placeholder}
        value={value?.value ?? ""}
        onChangeText={(text) => onChange({ value: text })}
        keyboardType={t === "email" ? "email-address" : t === "phone" ? "phone-pad" : "default"}
        autoCapitalize={t === "text" ? "words" : "none"}
        autoComplete={t === "email" ? "email" : t === "phone" ? "tel" : question.id === "name" ? "name" : undefined}
      />
    );
  }
  if (t === "birthday" || t === "date") {
    return <DateSelect label={question.label} value={value?.value} yearless={t === "birthday"} onChange={(v) => onChange({ value: v })} />;
  }
  if (t === "dropdown") {
    return (
      <Select
        label={question.label}
        value={picked[0]}
        options={question.options ?? []}
        onChange={(id) => onChange({ picked: [id] })}
      />
    );
  }

  // single or multi: chips, plus "Other" with their own words
  function toggle(id: string) {
    const next = t === "single" ? (picked.includes(id) ? [] : [id]) : picked.includes(id) ? picked.filter((p) => p !== id) : [...picked, id];
    onChange({ ...value, picked: next });
  }
  return (
    <View style={{ gap: 14 }}>
      <Text style={type.heading}>{question.label}</Text>
      {question.help ? <Caption style={{ letterSpacing: 0 }}>{question.help}</Caption> : null}
      <Chips>
        {(question.options ?? []).map((o: Option) => (
          <Chip key={o.id} label={o.label} selected={picked.includes(o.id)} onPress={() => toggle(o.id)} />
        ))}
        {question.other ? <Chip label="Other" selected={otherOpen} onPress={() => setOtherOpen(!otherOpen)} /> : null}
      </Chips>
      {question.other && otherOpen ? (
        <TextInput
          placeholder="Tell Robin in your own words"
          placeholderTextColor={colors.muted}
          value={value?.other ?? ""}
          onChangeText={(other) => onChange({ ...value, picked, other })}
          style={{
            backgroundColor: colors.card,
            borderWidth: 1,
            borderColor: colors.line,
            borderRadius: 16,
            paddingHorizontal: 16,
            paddingVertical: 14,
            fontSize: 16,
            fontFamily: fonts.regular,
            color: colors.ink,
          }}
        />
      ) : null}
    </View>
  );
}

/** Step 2's job search: type a few letters, pick from the list, or add your own. */
export function JobSearch({
  question,
  value,
  popular,
  onChange,
}: {
  question: Question;
  value: Answer | undefined;
  popular: string[];
  onChange: (a: Answer) => void;
}) {
  const [q, setQ] = useState("");
  const jobs = question.options ?? [];
  const picked = value?.picked ?? [];
  const custom = value?.custom ?? [];
  const needle = q.trim().toLowerCase();
  const results = needle ? jobs.filter((j) => j.label.toLowerCase().includes(needle) && !picked.includes(j.id)).slice(0, 6) : [];
  const add = (id: string) => {
    onChange({ ...value, picked: [...picked, id], custom });
    setQ("");
  };
  const addOwn = () => {
    if (!q.trim()) return;
    onChange({ ...value, picked, custom: [...custom, q.trim()] });
    setQ("");
  };
  const label = (id: string) => jobs.find((j) => j.id === id)?.label ?? id;

  return (
    <View style={{ gap: 18 }}>
      <View style={{ gap: 8 }}>
        <Text style={[type.small, { color: colors.muted }]}>{question.label}</Text>
        <TextInput
          placeholder={question.placeholder}
          placeholderTextColor={colors.muted}
          value={q}
          onChangeText={setQ}
          onSubmitEditing={addOwn}
          returnKeyType="done"
          autoCorrect={false}
          style={{
            backgroundColor: colors.card,
            borderWidth: 1,
            borderColor: needle ? colors.primary : colors.line,
            borderRadius: 16,
            paddingHorizontal: 16,
            paddingVertical: 14,
            fontSize: 16,
            fontFamily: fonts.regular,
            color: colors.ink,
          }}
        />
      </View>
      {needle ? (
        <View style={{ backgroundColor: colors.card, borderRadius: 20, borderWidth: 1, borderColor: colors.line, overflow: "hidden" }}>
          {results.map((j) => (
            <Pressable key={j.id} onPress={() => add(j.id)} style={{ paddingVertical: 16, paddingHorizontal: 18, borderBottomWidth: 1, borderBottomColor: colors.line }}>
              <Text style={type.body}>{j.label}</Text>
            </Pressable>
          ))}
          <Pressable onPress={addOwn} style={{ paddingVertical: 16, paddingHorizontal: 18 }}>
            <Text style={[type.strong, { color: colors.robin }]}>Not here? Add “{q.trim()}” as your work</Text>
          </Pressable>
        </View>
      ) : null}
      {picked.length + custom.length ? (
        <View style={{ gap: 14 }}>
          <Text style={type.heading}>You picked</Text>
          <Chips>
            {picked.map((id) => (
              <Chip key={id} label={`${label(id)}  ×`} selected onPress={() => onChange({ ...value, picked: picked.filter((p) => p !== id), custom })} />
            ))}
            {custom.map((c) => (
              <Chip key={c} label={`${c}  ×`} selected onPress={() => onChange({ ...value, picked, custom: custom.filter((x) => x !== c) })} />
            ))}
          </Chips>
        </View>
      ) : null}
      {!needle ? (
        <View style={{ gap: 14 }}>
          <Text style={type.heading}>Popular</Text>
          <Chips>
            {popular
              .filter((id) => !picked.includes(id))
              .map((id) => (
                <Chip key={id} label={label(id)} onPress={() => add(id)} />
              ))}
          </Chips>
        </View>
      ) : null}
    </View>
  );
}
