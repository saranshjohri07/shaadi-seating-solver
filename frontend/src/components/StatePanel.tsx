import { useEffect, useState, type ReactNode } from "react";
import { AlertTriangle, Clock, Inbox, RefreshCw } from "lucide-react";
import {
  formatRetryCountdown,
  getRetryAfterSeconds,
  isRateLimitError,
} from "../lib/format";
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

function useRetryCountdown(initialSeconds: number | null): number {
  const activeBase = initialSeconds && initialSeconds > 0 ? initialSeconds : 0;
  const [state, setState] = useState<{ base: number; remaining: number }>({
    base: activeBase,
    remaining: activeBase,
  });

  const effectiveRemaining = state.base === activeBase ? state.remaining : activeBase;

  useEffect(() => {
    if (activeBase <= 0) return;

    const id = window.setInterval(() => {
      setState((prev) => {
        const current = prev.base === activeBase ? prev.remaining : activeBase;
        return { base: activeBase, remaining: Math.max(0, current - 1) };
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [activeBase]);

  return effectiveRemaining;
}

export interface ErrorStateProps {
  title?: string;
  message: string;
  error?: unknown;
  meta?: string;
  onRetry?: () => void;
  retryLabel?: string;
  action?: ReactNode;
}

export function ErrorState({
  title = "Unable to load data",
  message,
  error,
  meta,
  onRetry,
  retryLabel = "Retry request",
  action,
}: ErrorStateProps) {
  const rateLimited =
    isRateLimitError(error) || /\bHTTP 429\b|rate limit/i.test(message);
  const retryAfterSeconds = getRetryAfterSeconds(error);
  const remaining = useRetryCountdown(rateLimited ? retryAfterSeconds : null);

  const effectiveTitle = rateLimited ? "Too many requests right now" : title;
  const effectiveMeta =
    rateLimited && remaining > 0
      ? `Retry available in ${formatRetryCountdown(remaining)}.`
      : meta;

  return (
    <div
      className={`state-panel panel-enter ${
        rateLimited ? "state-panel--rate-limit" : "state-panel--error"
      }`}
      role="alert"
    >
      <div className="state-panel__icon" aria-hidden="true">
        {rateLimited ? <Clock size={20} /> : <AlertTriangle size={20} />}
      </div>
      <h2 className="state-panel__title">{effectiveTitle}</h2>
      <p className="state-panel__message">{message}</p>
      {effectiveMeta ? <p className="state-panel__meta tabular-nums">{effectiveMeta}</p> : null}
      {(onRetry || action) ? (
        <div className="state-panel__actions">
          {onRetry ? (
            <Button
              variant="secondary"
              onClick={onRetry}
              disabled={rateLimited && remaining > 0}
            >
              <RefreshCw size={15} aria-hidden="true" />
              <span>
                {rateLimited && remaining > 0
                  ? `Wait ${formatRetryCountdown(remaining)}`
                  : retryLabel}
              </span>
            </Button>
          ) : null}
          {action}
        </div>
      ) : null}
    </div>
  );
}

export interface InlineErrorAlertProps {
  message: string;
  error?: unknown;
  onDismiss?: () => void;
}

export function InlineErrorAlert({ message, error, onDismiss }: InlineErrorAlertProps) {
  const rateLimited =
    isRateLimitError(error) || /\bHTTP 429\b|rate limit/i.test(message);
  const retryAfterSeconds = getRetryAfterSeconds(error);
  const remaining = useRetryCountdown(rateLimited ? retryAfterSeconds : null);

  return (
    <div
      className={`inline-alert ${rateLimited ? "inline-alert--warning" : "inline-alert--danger"}`}
      role="alert"
      style={onDismiss ? { justifyContent: "space-between" } : undefined}
    >
      <div style={{ display: "flex", alignItems: "flex-start", gap: "10px", flex: 1 }}>
        {rateLimited ? (
          <Clock size={16} aria-hidden="true" className="inline-alert__icon" />
        ) : (
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
        )}
        <div>
          <span>{message}</span>
          {rateLimited && remaining > 0 ? (
            <p className="inline-alert__hint tabular-nums">
              Please wait {formatRetryCountdown(remaining)} before trying again.
            </p>
          ) : null}
        </div>
      </div>
      {onDismiss ? (
        <button
          type="button"
          className="icon-btn"
          onClick={onDismiss}
          aria-label="Dismiss alert"
        >
          ×
        </button>
      ) : null}
    </div>
  );
}
