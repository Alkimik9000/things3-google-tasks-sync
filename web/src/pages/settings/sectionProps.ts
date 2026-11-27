import type { ConfigOptions, SyncConfig } from "../../types";

// What every settings section receives: the draft, the choices, the errors, and a way to edit.
export interface SectionProps {
  config: SyncConfig;
  options: ConfigOptions;
  errors: Record<string, string>;
  update: (patch: Partial<SyncConfig>) => void;
}
