import { Field, NumberField, ToggleField } from "../../components/Field";
import type { AppStatus } from "../../types";
import type { SectionProps } from "./sectionProps";

export function SafetySection({ config, errors, update }: SectionProps): JSX.Element {
  return (
    <section className="card" aria-labelledby="safety-title">
      <h2 id="safety-title">Safety</h2>
      <ToggleField
        label="Always preview first"
        hint="The dashboard prepares a preview, and changes are applied from there. Scheduled syncs are not affected."
        checked={config.dry_run_default}
        onChange={(checked: boolean) => update({ dry_run_default: checked })}
      />
      <p className="muted">A sync that exceeds these limits stops and asks you to confirm.</p>
      <div className="field-grid">
        <NumberField
          label="Most removals or completions in one sync"
          error={errors.max_removals}
          value={config.max_removals}
          min={0}
          max={10000}
          onChange={(value: number) => update({ max_removals: value })}
        />
        <NumberField
          label="Most removals as % of mirrored tasks"
          error={errors.max_removal_percent}
          value={config.max_removal_percent}
          min={0}
          max={100}
          onChange={(value: number) => update({ max_removal_percent: value })}
        />
        <NumberField
          label="Stop if Things returns less than this % of last time"
          hint="Protects against an incomplete read of Things."
          error={errors.min_read_percent}
          value={config.min_read_percent}
          min={0}
          max={100}
          onChange={(value: number) => update({ min_read_percent: value })}
        />
        <NumberField
          label="State backups to keep"
          error={errors.backup_retention}
          value={config.backup_retention}
          min={1}
          max={500}
          onChange={(value: number) => update({ backup_retention: value })}
        />
      </div>
    </section>
  );
}

interface ScheduleSectionProps extends SectionProps {
  status: AppStatus;
}

function describeAgent(interval_minutes: number | null, last_exit_code: number | null): string {
  const loaded_text: string = "macOS has the launch agent loaded" + (interval_minutes ? ", every " + interval_minutes + " minutes." : ".");
  if (last_exit_code === null) {
    return loaded_text + " It has not started a sync yet.";
  }
  return loaded_text + " Its last start " + (last_exit_code === 0 ? "finished normally." : "ended with exit code " + last_exit_code + ".");
}

export function ScheduleSection({ config, errors, update, status }: ScheduleSectionProps): JSX.Element {
  const agent = status.schedule.agent;
  return (
    <section className="card" aria-labelledby="schedule-title">
      <h2 id="schedule-title">Schedule</h2>
      <ToggleField
        label="Sync automatically in the background"
        hint="Installs a macOS launch agent for your user. Turning this off removes it."
        checked={config.schedule_enabled}
        onChange={(checked: boolean) => update({ schedule_enabled: checked })}
      />
      {status.schedule.enabled && !agent.loaded ? (
        <p className="warn-text">The schedule is on, but macOS has not loaded the launch agent. Save the settings again, or run the checks in Diagnostics.</p>
      ) : null}
      {status.schedule.enabled && agent.loaded ? <p className="muted">{describeAgent(agent.interval_minutes, agent.last_exit_code)}</p> : null}
      {status.schedule.enabled && agent.loaded && agent.last_exit_code !== null && agent.last_exit_code !== 0 ? (
        <p className="warn-text">The last scheduled start failed. The reason is in the Logs page and in the schedule log, which Diagnostics can open.</p>
      ) : null}
      <div className="field-grid">
        <NumberField
          label="Every (minutes)"
          error={errors.schedule_interval_minutes}
          value={config.schedule_interval_minutes}
          min={5}
          max={1440}
          onChange={(value: number) => update({ schedule_interval_minutes: value })}
        />
        <Field label="Quiet hours start" hint="No scheduled syncs between these times. Leave both empty for none." error={errors.quiet_start}>
          <input type="time" className="input input-narrow" value={config.quiet_start} onChange={(event) => update({ quiet_start: event.target.value })} />
        </Field>
        <Field label="Quiet hours end" error={errors.quiet_end}>
          <input type="time" className="input input-narrow" value={config.quiet_end} onChange={(event) => update({ quiet_end: event.target.value })} />
        </Field>
      </div>
      <ToggleField
        label="Notify me when a scheduled sync needs attention"
        hint="Failures, safety stops and new review items. Successful syncs stay silent."
        checked={config.notify_on_attention}
        onChange={(checked: boolean) => update({ notify_on_attention: checked })}
      />
    </section>
  );
}
