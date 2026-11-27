import { FilterPicker } from "../../components/FilterPicker";
import type { ThingsStructure } from "../../types";
import type { SectionProps } from "./sectionProps";

interface ScopeSectionProps extends SectionProps {
  structure: ThingsStructure | null;
  structure_problem: string;
}

export function ScopeSection({ config, options, errors, update, structure, structure_problem }: ScopeSectionProps): JSX.Element {
  return (
    <section className="card" aria-labelledby="scope-title">
      <h2 id="scope-title">What to sync</h2>
      <p className="muted">Narrow the mirror by area, project or tag. Repeating templates and to-dos inside finished projects are never synced.</p>
      {structure_problem ? <p className="error-text">Things could not be read. {structure_problem}</p> : null}
      <div className="filter-grid">
        <FilterPicker
          title="Areas"
          mode={config.area_filter_mode}
          modes={options.filter_modes}
          selected={config.area_filter_uuids}
          options={(structure?.areas ?? []).map((area) => ({ value: area.uuid, label: area.title }))}
          error={errors.area_filter_mode}
          onModeChange={(mode: string) => update({ area_filter_mode: mode })}
          onSelectedChange={(selected: string[]) => update({ area_filter_uuids: selected })}
        />
        <FilterPicker
          title="Projects"
          mode={config.project_filter_mode}
          modes={options.filter_modes}
          selected={config.project_filter_uuids}
          options={(structure?.projects ?? []).map((project) => ({ value: project.uuid, label: project.title, detail: project.area }))}
          error={errors.project_filter_mode}
          onModeChange={(mode: string) => update({ project_filter_mode: mode })}
          onSelectedChange={(selected: string[]) => update({ project_filter_uuids: selected })}
        />
        <FilterPicker
          title="Tags"
          mode={config.tag_filter_mode}
          modes={options.filter_modes}
          selected={config.tag_filter_titles}
          options={(structure?.tags ?? []).map((tag: string) => ({ value: tag, label: tag }))}
          error={errors.tag_filter_mode}
          onModeChange={(mode: string) => update({ tag_filter_mode: mode })}
          onSelectedChange={(selected: string[]) => update({ tag_filter_titles: selected })}
        />
      </div>
    </section>
  );
}
