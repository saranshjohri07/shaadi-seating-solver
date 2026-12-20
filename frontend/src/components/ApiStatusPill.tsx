import { CheckCircle2, Loader2, WifiOff } from "lucide-react";
import type { HealthResponse } from "../api/types";
import { Badge } from "./Badge";

export interface ApiStatusPillProps {
  isLoading: boolean;
  isError: boolean;
  data?: HealthResponse;
  className?: string;
}

export function ApiStatusPill({ isLoading, isError, data, className }: ApiStatusPillProps) {
  if (isLoading) {
    return (
      <Badge
        tone="neutral"
        className={className}
        icon={<Loader2 size={13} className="icon-spin" />}
      >
        Checking API…
      </Badge>
    );
  }

  if (isError || !data) {
    return (
      <Badge tone="danger" className={className} icon={<WifiOff size={13} />}>
        API unreachable
      </Badge>
    );
  }

  const healthy = data.status.toLowerCase() === "healthy";
  return (
    <Badge
      tone={healthy ? "success" : "warning"}
      className={className}
      icon={<CheckCircle2 size={13} />}
    >
      API {data.status}
    </Badge>
  );
}
