import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  X,
  XCircle,
} from "lucide-react";
import { JobStatus, OptimizationMode, type OptimizationJobResponse } from "../../api/types";
import { describeSolverStatus, getSolverBadgeTone } from "../../lib/snapshot";
import { Badge } from "../../components/Badge";

export interface JobStatusBannerProps {
  job: OptimizationJobResponse;
  onDismiss?: () => void;
}

export function JobStatusBanner({ job, onDismiss }: JobStatusBannerProps) {
  const isReflow = job.mode === OptimizationMode.REFLOW;
  const isActive = job.status === JobStatus.QUEUED || job.status === JobStatus.RUNNING;
  const isCompletedWithPlan = job.status === JobStatus.COMPLETED && Boolean(job.plan_id);
  const isNoPlan = job.status === JobStatus.COMPLETED && !job.plan_id;
  const isFailed = job.status === JobStatus.FAILED;
  const isStale = job.status === JobStatus.STALE;

  const variantClass = isActive
    ? "job-banner--active"
    : isCompletedWithPlan
      ? "job-banner--completed"
      : isNoPlan || isStale
        ? "job-banner--noplan"
        : "job-banner--failed";

  let title = "Optimization job update";
  let detail = "";

  if (job.status === JobStatus.QUEUED) {
    title = isReflow ? "Adaptive reflow queued" : "Seating generation queued";
    detail = `Waiting to start optimization for wedding input version ${job.input_version}.`;
  } else if (job.status === JobStatus.RUNNING) {
    title = isReflow ? "Reflowing seating plan…" : "Generating seating plan…";
    detail = isReflow
      ? `Adapting seating for wedding input version ${job.input_version} while minimizing guest movement.`
      : `Solving constraints for wedding input version ${job.input_version}. Status updates automatically.`;
  } else if (isCompletedWithPlan) {
    title = isReflow ? "Reflowed seating plan ready" : "Seating plan generated";
    detail = job.solver_status
      ? describeSolverStatus(job.solver_status)
      : "A new draft seating plan is ready to inspect below.";
  } else if (isNoPlan) {
    title = "Completed with no valid seating plan";
    detail = job.solver_status
      ? describeSolverStatus(job.solver_status)
      : "The solver finished without publishing a seating plan.";
  } else if (isStale) {
    title = "Job became outdated before publishing";
    detail =
      job.error ||
      "Guest, venue, or rule inputs changed while this job was running. Review the latest state and generate again deliberately.";
  } else if (isFailed) {
    title = isReflow ? "Adaptive reflow failed" : "Seating generation failed";
    detail = job.error || "The optimization job could not be completed.";
  }

  return (
    <section
      className={`job-banner ${variantClass} panel-enter`}
      role={isFailed || isNoPlan ? "alert" : "status"}
      aria-live="polite"
    >
      <div className="job-banner__top">
        <div className="job-banner__head">
          <div style={{ marginTop: "2px", flexShrink: 0 }} aria-hidden="true">
            {isActive ? (
              <Loader2 size={18} className="icon-spin" style={{ color: "var(--primary)" }} />
            ) : isCompletedWithPlan ? (
              <CheckCircle2 size={18} style={{ color: "var(--success)" }} />
            ) : isNoPlan || isStale ? (
              <AlertTriangle size={18} style={{ color: "var(--warning)" }} />
            ) : (
              <XCircle size={18} style={{ color: "var(--danger)" }} />
            )}
          </div>
          <div>
            <p className="job-banner__title">{title}</p>
            <p className="job-banner__detail">{detail}</p>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "6px", flexWrap: "wrap" }}>
          <Badge tone="neutral" className="tabular-nums">
            v{job.input_version}
          </Badge>
          {job.solver_status ? (
            <Badge tone={getSolverBadgeTone(job.solver_status)}>{job.solver_status}</Badge>
          ) : (
            <Badge tone={isActive ? "primary" : "neutral"}>{job.status}</Badge>
          )}
          {!isActive && onDismiss ? (
            <button
              type="button"
              className="icon-btn"
              onClick={onDismiss}
              aria-label="Dismiss job status"
            >
              <X size={15} aria-hidden="true" />
            </button>
          ) : null}
        </div>
      </div>

      {job.diagnostics.length > 0 ? (
        <ul className="job-diagnostics" aria-label="Solver diagnostics">
          {job.diagnostics.map((line, index) => (
            <li key={`${index}-${line}`}>{line}</li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
