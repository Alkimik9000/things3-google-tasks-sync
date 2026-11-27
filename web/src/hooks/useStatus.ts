import { useCallback, useEffect, useRef, useState } from "react";
import { apiGet, errorMessage } from "../api";
import type { AppStatus } from "../types";

const BUSY_INTERVAL_MS: number = 1000;
const IDLE_INTERVAL_MS: number = 4000;

export interface StatusState {
  status: AppStatus | null;
  error: string;
  refresh: () => Promise<void>;
}

// Polls the status endpoint: quickly while something is running, slowly otherwise.
export function useStatus(): StatusState {
  const [status, setStatus] = useState<AppStatus | null>(null);
  const [error, setError] = useState<string>("");
  const timer = useRef<number | undefined>(undefined);
  const isBusy = useRef<boolean>(false);
  isBusy.current = Boolean(status?.current_run) || Boolean(status?.jobs.signing_in);

  const refresh = useCallback(async (): Promise<void> => {
    try {
      const latest: AppStatus = await apiGet<AppStatus>("/api/status");
      setStatus(latest);
      setError("");
    } catch (caught: unknown) {
      setError(errorMessage(caught));
    }
  }, []);

  useEffect((): (() => void) => {
    let cancelled: boolean = false;
    const tick = async (): Promise<void> => {
      await refresh();
      if (!cancelled) {
        timer.current = window.setTimeout(tick, isBusy.current ? BUSY_INTERVAL_MS : IDLE_INTERVAL_MS);
      }
    };
    void tick();
    return (): void => {
      cancelled = true;
      window.clearTimeout(timer.current);
    };
  }, [refresh]);

  return { status, error, refresh };
}
