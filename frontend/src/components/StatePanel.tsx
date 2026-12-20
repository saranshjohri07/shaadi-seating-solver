import type { ReactNode } from "react";
import { AlertTriangle, Inbox, RefreshCw } from "lucide-react";
import { Button } from "./Button";

export interface LoadingStateProps {
  label?: string;
  cards?: number;
}

export function LoadingState({ label = "Loading data from the server…", cards = 3 }: LoadingStateProps) {
  return (
    <div role="status" aria-live="polite" className="skeleton-stack">
      <span className="sr-only">{label}</span>
      <div className="selector-grid">
        {Array.from({ length: cards }).map((_, index) => (
          <div key={index} className="skeleton-card" aria-hidden="true">
            <div className="skeleton-stack">
              <div className="skeleton-line" style={{ width: "68%", height: "18px" }} />
              <div className="skeleton-line" style={{ width: "44%" }} />
              <div className="skeleton-line" style={{ width: "55%" }} />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  message: string;
  action?: ReactNode;
}

export function EmptyState({ icon, title, message, action }: EmptyStateProps) {
  return (
    <div className="state-panel panel-enter" role="status">
      <div className="state-panel__icon" aria-hidden="true">
        {icon ?? <Inbox size={20} />}
      </div>
      <h2 className="state-panel__title">{title}</h2>
      <p className="state-panel__message">{message}</p>
      {action ? <div className="state-panel__actions">{action}</div> : null}
    </div>
  );
}

export interface ErrorStateProps {
  title?: string;
  message: string;
  meta?: string;
  onRetry?: () => void;
  retryLabel?: string;
  action?: ReactNode;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  meta,
  onRetry,
  retryLabel = "Retry request",
  action,
}: ErrorStateProps) {
  return (
    <div className="state-panel state-panel--error panel-enter" role="alert">
      <div className="state-panel__icon" aria-hidden="true">
        <AlertTriangle size={20} />
      </div>
      <h2 className="state-panel__title">{title}</h2>
      <p className="state-panel__message">{message}</p>
      {meta ? <p className="state-panel__meta">{meta}</p> : null}
      {(onRetry || action) ? (
        <div className="state-panel__actions">
          {onRetry ? (
            <Button variant="secondary" onClick={onRetry}>
              <RefreshCw size={15} aria-hidden="true" />
              <span>{retryLabel}</span>
            </Button>
          ) : null}
          {action}
        </div>
      ) : null}
    </div>
  );
}
