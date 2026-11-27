import type { ReactNode } from "react";

export type NoticeTone = "info" | "ok" | "warn" | "error";

interface NoticeProps {
  tone: NoticeTone;
  title?: string;
  children?: ReactNode;
  action?: ReactNode;
}

// A message box. Errors are announced to screen readers immediately.
export function Notice({ tone, title, children, action }: NoticeProps): JSX.Element {
  return (
    <div className={"notice notice-" + tone} role={tone === "error" ? "alert" : "status"}>
      <div className="notice-body">
        {title ? <strong className="notice-title">{title}</strong> : null}
        {children ? <div>{children}</div> : null}
      </div>
      {action ? <div className="notice-action">{action}</div> : null}
    </div>
  );
}
