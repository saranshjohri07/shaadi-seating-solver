import type { ReactNode } from "react";

export type BadgeTone =
  | "neutral"
  | "primary"
  | "gold"
  | "success"
  | "warning"
  | "danger"
  | "info"
  | "warm"
  | "normal"
  | "draught";

export interface BadgeProps {
  tone?: BadgeTone;
  icon?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", icon, className = "", children }: BadgeProps) {
  return (
    <span className={`badge badge--${tone} ${className}`.trim()}>
      {icon ? <span aria-hidden="true" style={{ display: "inline-flex" }}>{icon}</span> : null}
      <span>{children}</span>
    </span>
  );
}
