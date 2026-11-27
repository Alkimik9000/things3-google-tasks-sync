import { FILTER_MODE_LABELS } from "../labels";

export interface FilterOption {
  value: string;
  label: string;
  detail?: string;
}

interface FilterPickerProps {
  title: string;
  mode: string;
  modes: string[];
  selected: string[];
  options: FilterOption[];
  error?: string;
  onModeChange: (mode: string) => void;
  onSelectedChange: (selected: string[]) => void;
}

// "All / only these / all except these" plus the list to pick from.
export function FilterPicker(props: FilterPickerProps): JSX.Element {
  const { title, mode, modes, selected, options, error } = props;
  const known: string[] = options.map((option: FilterOption) => option.value);
  const gone: string[] = selected.filter((value: string) => !known.includes(value));

  const toggle = (value: string): void => {
    props.onSelectedChange(selected.includes(value) ? selected.filter((other: string) => other !== value) : selected.concat([value]));
  };

  return (
    <fieldset className="filter">
      <legend>{title}</legend>
      <select className="input" aria-label={title + " filter"} value={mode} onChange={(event) => props.onModeChange(event.target.value)}>
        {modes.map((option: string) => (
          <option key={option} value={option}>
            {FILTER_MODE_LABELS[option] ?? option}
          </option>
        ))}
      </select>
      {mode !== "all" ? (
        <div className="filter-options">
          {options.length === 0 ? <p className="muted small">Nothing to choose from in Things.</p> : null}
          {options.map((option: FilterOption) => (
            <label key={option.value} className="check-row">
              <input type="checkbox" checked={selected.includes(option.value)} onChange={() => toggle(option.value)} />
              <span dir="auto">
                {option.label}
                {option.detail ? <span className="muted small"> · {option.detail}</span> : null}
              </span>
            </label>
          ))}
          {gone.length > 0 ? (
            <p className="warn-text small">
              {gone.length} selected {gone.length === 1 ? "entry no longer exists" : "entries no longer exist"} in Things.{" "}
              <button type="button" className="link-button" onClick={() => props.onSelectedChange(selected.filter((value: string) => known.includes(value)))}>
                Remove
              </button>
            </p>
          ) : null}
        </div>
      ) : null}
      {mode !== "all" && selected.length === 0 ? (
        <p className="warn-text small">{mode === "include" ? "Nothing is selected, so nothing would sync." : "Nothing is selected, so nothing is excluded."}</p>
      ) : null}
      {error ? (
        <span className="field-error" role="alert">
          {error}
        </span>
      ) : null}
    </fieldset>
  );
}
