import { SelectField, ToggleField } from "../../components/Field";
import { CHECKLIST_LABELS, COMPLETION_LABELS, DATE_RULE_LABELS } from "../../labels";
import type { MappingSample } from "../../types";
import type { SectionProps } from "./sectionProps";

interface MappingSectionProps extends SectionProps {
  samples: MappingSample[] | null;
  checking: boolean;
  can_check: boolean;
  onShowExamples: () => Promise<void>;
}

const DATE_SOURCE_NOTES: Record<string, string> = { deadline: "the Things deadline", when: "the Things When date" };

function SampleCard({ sample }: { sample: MappingSample }): JSX.Element {
  return (
    <li className="sample">
      <p className="sample-title" dir="auto">
        {sample.title}
      </p>
      <p className="muted small">
        {sample.list} · {sample.due ? "Date " + sample.due + " (" + (DATE_SOURCE_NOTES[sample.date_source] ?? sample.date_source) + ")" : "No date"}
        {sample.shortened ? " · shortened to fit Google" : ""}
      </p>
      <pre className="sample-notes" dir="auto">
        {sample.notes}
      </pre>
    </li>
  );
}

function SampleList({ samples }: { samples: MappingSample[] }): JSX.Element {
  if (samples.length === 0) {
    return <p className="muted">No to-do is mirrored with these settings, so there is nothing to show.</p>;
  }
  return (
    <ul className="sample-list" aria-label="Examples of your to-dos as Google tasks">
      {samples.map((sample: MappingSample) => (
        <SampleCard key={sample.things_uuid} sample={sample} />
      ))}
    </ul>
  );
}

export function MappingSection({ config, options, errors, update, samples, checking, can_check, onShowExamples }: MappingSectionProps): JSX.Element {
  return (
    <section className="card" aria-labelledby="mapping-title">
      <h2 id="mapping-title">How a to-do appears on Google</h2>
      <div className="field-grid">
        <SelectField
          label="Google date"
          hint="Google Tasks has one date per task and no time of day."
          error={errors.date_rule}
          value={config.date_rule}
          options={options.date_rules}
          labels={DATE_RULE_LABELS}
          onChange={(value: string) => update({ date_rule: value })}
        />
        <SelectField
          label="Checklist items"
          hint={
            config.checklist_mode === "subtasks"
              ? "One-way: tick items in Things. A subtask ticked or edited on the phone is put back at the next sync."
              : undefined
          }
          error={errors.checklist_mode}
          value={config.checklist_mode}
          options={options.checklist_modes}
          labels={CHECKLIST_LABELS}
          onChange={(value: string) => update({ checklist_mode: value })}
        />
        <SelectField
          label="When a to-do is completed in Things"
          error={errors.completion_on_google}
          value={config.completion_on_google}
          options={options.completion_modes}
          labels={COMPLETION_LABELS}
          onChange={(value: string) => update({ completion_on_google: value })}
        />
      </div>
      <ToggleField
        label="Add project, area, tags and both dates to the Google notes"
        hint="Shown under your own notes, below a “— Things —” line."
        checked={config.notes_context}
        onChange={(checked: boolean) => update({ notes_context: checked })}
      />
      <div className="row-between">
        <p className="muted">See a few of your own to-dos as they would appear on Google with the choices above. Nothing is saved or changed.</p>
        <button className="button" disabled={!can_check} onClick={onShowExamples}>
          {checking ? "Reading Things and Google" : samples ? "Refresh examples" : "Show examples"}
        </button>
      </div>
      {samples ? <SampleList samples={samples} /> : null}
    </section>
  );
}
