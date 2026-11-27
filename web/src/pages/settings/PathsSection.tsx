import { Field } from "../../components/Field";
import type { AppPaths } from "../../types";
import type { SectionProps } from "./sectionProps";

interface PathsSectionProps extends SectionProps {
  paths: AppPaths | null;
  paths_problem: string;
}

function databaseHint(paths: AppPaths | null): string {
  if (!paths) {
    return "Leave empty to find it automatically.";
  }
  return paths.things_database ? "In use now: " + paths.things_database : "No Things database was found on this Mac.";
}

function clientFileHint(paths: AppPaths | null): string {
  if (!paths) {
    return "Leave empty to use the app's own folder.";
  }
  return (paths.credentials_found ? "In use now: " : "Expected, but missing: ") + paths.credentials_file;
}

export function PathsSection({ config, errors, update, paths, paths_problem }: PathsSectionProps): JSX.Element {
  return (
    <section className="card" aria-labelledby="paths-title">
      <h2 id="paths-title">Files and Things access</h2>
      {paths_problem ? <p className="warn-text">{paths_problem}</p> : null}
      <Field label="Things database" hint={databaseHint(paths)} error={errors.things_db_path}>
        <input
          className="input"
          dir="ltr"
          value={config.things_db_path}
          placeholder="Found automatically"
          spellCheck={false}
          onChange={(event) => update({ things_db_path: event.target.value })}
        />
      </Field>
      <Field label="Google OAuth client file" hint={clientFileHint(paths)} error={errors.credentials_path}>
        <input
          className="input"
          dir="ltr"
          value={config.credentials_path}
          placeholder="credentials.json in the app's folder"
          spellCheck={false}
          onChange={(event) => update({ credentials_path: event.target.value })}
        />
      </Field>
      {paths ? (
        <p className={paths.things_urls_enabled ? "muted" : "warn-text"}>
          {paths.things_urls_enabled
            ? "Things URLs are enabled, so a deadline removed on Google can be removed in Things."
            : "Things URLs are off. Removing a deadline in Things needs them: Things → Settings → General → Enable Things URLs."}
        </p>
      ) : null}
    </section>
  );
}
