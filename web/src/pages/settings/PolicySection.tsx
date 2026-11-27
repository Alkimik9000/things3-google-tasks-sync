import { useState } from "react";
import { apiPut, errorMessage } from "../../api";
import { SelectField, ToggleField } from "../../components/Field";
import { CAPTURE_DATE_LABELS, POLICY_LABELS, policyChoiceLabel } from "../../labels";
import type { SectionProps } from "./sectionProps";

const OUTBOUND: string[] = ["out_create", "out_update", "out_move", "out_complete", "out_remove"];
const INBOUND: string[] = ["in_complete", "in_capture", "in_edit_title", "in_edit_notes", "in_edit_date", "in_reopen", "in_delete", "conflict"];

interface PolicySectionProps extends SectionProps {
  translator_configured: boolean;
  onTranslatorChange: (configured: boolean) => void;
}

function PolicyTable({ title, change_types, props }: { title: string; change_types: string[]; props: SectionProps }): JSX.Element {
  const { config, options, update } = props;
  return (
    <table className="table policy-table">
      <thead>
        <tr>
          <th scope="col">{title}</th>
          <th scope="col">What the sync does</th>
        </tr>
      </thead>
      <tbody>
        {change_types.map((change_type: string) => {
          const value: string = config.policy[change_type] ?? options.policy_defaults[change_type];
          return (
            <tr key={change_type}>
              <td>{POLICY_LABELS[change_type]}</td>
              <td>
                <select
                  className="input"
                  aria-label={POLICY_LABELS[change_type]}
                  value={value}
                  onChange={(event) => update({ policy: { ...config.policy, [change_type]: event.target.value } })}
                >
                  {options.policy_choices[change_type].map((choice: string) => (
                    <option key={choice} value={choice}>
                      {policyChoiceLabel(change_type, choice)}
                    </option>
                  ))}
                </select>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function TranslatorKey({ configured, onChange }: { configured: boolean; onChange: (configured: boolean) => void }): JSX.Element {
  const [key, setKey] = useState<string>("");
  const [problem, setProblem] = useState<string>("");

  const save = async (value: string): Promise<void> => {
    setProblem("");
    try {
      const result: { translator_configured: boolean } = await apiPut("/api/translator/key", { key: value });
      onChange(result.translator_configured);
      setKey("");
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    }
  };

  return (
    <div className="inline-field">
      <span>{configured ? "An OpenAI key is stored in your Keychain." : "Needs an OpenAI API key, stored in your Keychain."}</span>
      <input
        type="password"
        className="input"
        autoComplete="off"
        aria-label="OpenAI API key"
        placeholder={configured ? "Replace the key" : "Paste the key"}
        value={key}
        onChange={(event) => setKey(event.target.value)}
      />
      <button className="button button-small" disabled={key.trim() === ""} onClick={() => save(key)}>
        Store key
      </button>
      {configured ? (
        <button className="button button-small" onClick={() => save("")}>
          Remove key
        </button>
      ) : null}
      {problem ? <span className="field-error">{problem}</span> : null}
    </div>
  );
}

export function PolicySection(props: PolicySectionProps): JSX.Element {
  const { config, options, errors, update } = props;
  return (
    <section className="card" aria-labelledby="policy-title">
      <h2 id="policy-title">What happens when something changes</h2>
      <p className="muted">Things is the source of truth. A deletion on Google never deletes anything in Things.</p>
      <PolicyTable title="Changed in Things" change_types={OUTBOUND} props={props} />
      <PolicyTable title="Changed on Google" change_types={INBOUND} props={props} />
      {errors.policy ? (
        <span className="field-error" role="alert">
          {errors.policy}
        </span>
      ) : null}
      <h3>New tasks from Google</h3>
      <div className="field-grid">
        <SelectField
          label="If the Google task has a date"
          hint="In Things, a deadline and a When date mean different things."
          error={errors.capture_date_as}
          value={config.capture_date_as}
          options={options.capture_date_modes}
          labels={CAPTURE_DATE_LABELS}
          onChange={(value: string) => update({ capture_date_as: value })}
        />
      </div>
      <ToggleField
        label="Rewrite captured titles in my Things title format"
        hint="Sends only the new task's title to OpenAI. If that fails, the original title is kept."
        checked={config.translate_captured_titles}
        onChange={(checked: boolean) => update({ translate_captured_titles: checked })}
      />
      {config.translate_captured_titles ? <TranslatorKey configured={props.translator_configured} onChange={props.onTranslatorChange} /> : null}
    </section>
  );
}
