import type { ReactNode } from "react";

interface FieldProps {
  label: string;
  hint?: string;
  error?: string;
  children: ReactNode;
}

// A labelled form control with optional help text and an inline error.
export function Field({ label, hint, error, children }: FieldProps): JSX.Element {
  return (
    <label className={"field" + (error ? " field-invalid" : "")}>
      <span className="field-label">{label}</span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
      {error ? (
        <span className="field-error" role="alert">
          {error}
        </span>
      ) : null}
    </label>
  );
}

interface SelectFieldProps {
  label: string;
  hint?: string;
  error?: string;
  value: string;
  options: string[];
  labels: Record<string, string>;
  onChange: (value: string) => void;
}

export function SelectField({ label, hint, error, value, options, labels, onChange }: SelectFieldProps): JSX.Element {
  return (
    <Field label={label} hint={hint} error={error}>
      <select className="input" value={value} onChange={(event) => onChange(event.target.value)}>
        {options.map((option: string) => (
          <option key={option} value={option}>
            {labels[option] ?? option}
          </option>
        ))}
      </select>
    </Field>
  );
}

interface NumberFieldProps {
  label: string;
  hint?: string;
  error?: string;
  value: number;
  min: number;
  max: number;
  onChange: (value: number) => void;
}

export function NumberField({ label, hint, error, value, min, max, onChange }: NumberFieldProps): JSX.Element {
  return (
    <Field label={label} hint={hint} error={error}>
      <input
        type="number"
        className="input input-narrow"
        value={Number.isFinite(value) ? value : ""}
        min={min}
        max={max}
        onChange={(event) => onChange(event.target.value === "" ? Number.NaN : Number(event.target.value))}
      />
    </Field>
  );
}

interface ToggleFieldProps {
  label: string;
  hint?: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}

export function ToggleField({ label, hint, checked, onChange }: ToggleFieldProps): JSX.Element {
  return (
    <label className="toggle">
      <input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span>
        <span className="field-label">{label}</span>
        {hint ? <span className="field-hint">{hint}</span> : null}
      </span>
    </label>
  );
}
