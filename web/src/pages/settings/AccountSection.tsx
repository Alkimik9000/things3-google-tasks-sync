import { useState } from "react";
import { apiPost, errorMessage } from "../../api";
import { Notice } from "../../components/Notice";
import type { AppStatus } from "../../types";

interface AccountSectionProps {
  status: AppStatus;
  refresh: () => Promise<void>;
}

export function AccountSection({ status, refresh }: AccountSectionProps): JSX.Element {
  const [problem, setProblem] = useState<string>("");
  const [confirming, setConfirming] = useState<boolean>(false);
  const google = status.google;

  const post = async (path: string): Promise<void> => {
    setProblem("");
    setConfirming(false);
    try {
      await apiPost(path);
    } catch (caught: unknown) {
      setProblem(errorMessage(caught));
    }
    await refresh();
  };

  return (
    <section className="card" aria-labelledby="account-title">
      <h2 id="account-title">Google account</h2>
      {problem ? <Notice tone="error">{problem}</Notice> : null}
      {status.jobs.sign_in_error ? <Notice tone="error">{status.jobs.sign_in_error}</Notice> : null}
      {!google.has_client_file ? (
        <Notice tone="error" title="The Google OAuth client file is missing">
          Run the checks in Diagnostics to see where it belongs.
        </Notice>
      ) : null}
      {google.signed_in ? (
        <div className="row-between">
          <p>
            Signed in. The sign-in is stored in your macOS Keychain.
            {!google.can_refresh ? " It cannot renew itself, so you will be asked to sign in again when it expires." : ""}
          </p>
          {confirming ? (
            <div className="button-row">
              <button className="button button-danger" onClick={() => post("/api/google/signout")}>
                Sign out and stop syncing
              </button>
              <button className="button" onClick={() => setConfirming(false)}>
                Stay signed in
              </button>
            </div>
          ) : (
            <button className="button" onClick={() => setConfirming(true)}>
              Sign out
            </button>
          )}
        </div>
      ) : (
        <div className="row-between">
          <p>{status.jobs.signing_in ? "Finish signing in on the Google page that opened in your browser." : "Not signed in."}</p>
          <button className="button button-primary" disabled={status.jobs.signing_in || !google.has_client_file} onClick={() => post("/api/google/signin")}>
            {status.jobs.signing_in ? "Waiting for Google" : "Sign in to Google"}
          </button>
        </div>
      )}
    </section>
  );
}
