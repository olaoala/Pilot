import { useState } from "react";
import { Text, View } from "react-native";
import type { Answer, Question } from "../api/types";
import { Body, Button, Chip, Field, colors } from "./ui";

/** One onboarding question: multi-select or quick pick, plus "Other" with free text. */
export function QuestionField({
  question,
  value,
  onChange,
  extraOptions = [],
  allowCustom = false,
}: {
  question: Question;
  value: Answer | undefined;
  onChange: (a: Answer) => void;
  /** Options to add to the list (used for categories the person added). */
  extraOptions?: { id: string; label: string }[];
  /** Lets the person add their own option as a chip (step 3 categories). */
  allowCustom?: boolean;
}) {
  const picked = value?.picked ?? [];
  const [otherOpen, setOtherOpen] = useState(Boolean(value?.other));
  const [newItem, setNewItem] = useState("");
  const custom = value?.custom ?? [];

  function toggle(id: string) {
    let next: string[];
    if (question.type === "single") next = picked.includes(id) ? [] : [id];
    else next = picked.includes(id) ? picked.filter((p) => p !== id) : [...picked, id];
    onChange({ ...value, picked: next });
  }

  const options = [...question.options, ...extraOptions, ...custom.map((c) => ({ id: `custom:${c}`, label: c }))];

  return (
    <View style={{ gap: 10 }}>
      <Text style={{ fontSize: 17, fontWeight: "600", color: colors.ink }}>{question.label}</Text>
      <Body muted>{question.help ?? (question.type === "multi" ? "Pick all that apply." : "Pick one.")}</Body>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
        {options.map((o) => (
          <Chip key={o.id} label={o.label} selected={picked.includes(o.id)} onPress={() => toggle(o.id)} />
        ))}
        {question.other && !allowCustom ? (
          <Chip label="Other" selected={otherOpen} onPress={() => setOtherOpen(!otherOpen)} />
        ) : null}
      </View>
      {question.other && !allowCustom && otherOpen ? (
        <Field
          label="Other (type your own)"
          value={value?.other ?? ""}
          onChangeText={(t) => onChange({ ...value, picked, other: t })}
        />
      ) : null}
      {allowCustom ? (
        <View style={{ gap: 8 }}>
          <Field label="Add your own" placeholder="For example: Spiritual, Play" value={newItem} onChangeText={setNewItem} />
          <Button
            title="Add"
            kind="secondary"
            disabled={!newItem.trim()}
            onPress={() => {
              const name = newItem.trim();
              setNewItem("");
              if (custom.includes(name)) return;
              onChange({ ...value, picked: [...picked, `custom:${name}`], custom: [...custom, name] });
            }}
          />
        </View>
      ) : null}
    </View>
  );
}

/** Should this question be shown, given the answers so far? */
export function visible(q: Question, answers: Record<string, Answer>): boolean {
  if (!q.show_if) return true;
  return Object.entries(q.show_if).some(([qid, ids]) => (answers[qid]?.picked ?? []).some((p) => ids.includes(p)));
}
