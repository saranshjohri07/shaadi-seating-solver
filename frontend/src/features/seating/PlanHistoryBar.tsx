import { AlertTriangle, CheckCircle2 } from "lucide-react";
import type { SeatingPlanSummary } from "../../api/types";
import { Badge } from "../../components/Badge";
import { formatCount } from "../../lib/format";
import { getSolverBadgeTone } from "../../lib/snapshot";

export interface PlanHistoryBarProps {
  plans: SeatingPlanSummary[];
  selectedPlanId: string | null;
  onSelectPlan: (planId: string) => void;
}

export function PlanHistoryBar({
  plans,
  selectedPlanId,
  onSelectPlan,
}: PlanHistoryBarProps) {
  if (plans.length === 0) return null;

  return (
    <section className="plan-history" aria-label="Plan history">
      <div className="plan-history__head">
        <span className="plan-history__label">
          Saved plans ({formatCount(plans.length)})
        </span>
        <span style={{ fontSize: "12px", color: "var(--muted)" }}>
          Historical plans always render their own immutable input snapshot
        </span>
      </div>

      <div className="plan-history__strip" role="listbox" aria-label="Select a seating plan">
        {plans.map((plan, index) => {
          const isSelected = plan.plan_id === selectedPlanId;
          const isFinalized = plan.status === "finalized";
          return (
            <button
              key={plan.plan_id}
              type="button"
              role="option"
              aria-selected={isSelected}
              className={`plan-chip${isSelected ? " plan-chip--active" : ""}`}
              onClick={() => onSelectPlan(plan.plan_id)}
            >
              <div className="plan-chip__top">
                <span className="plan-chip__version tabular-nums">
                  Version {plan.input_version}
                </span>
                <span style={{ fontSize: "11px", color: "var(--muted)" }} className="tabular-nums">
                  #{index + 1}
                </span>
              </div>

              <div className="plan-chip__badges">
                <Badge tone={isFinalized ? "success" : "neutral"}>
                  {isFinalized ? "Finalized" : "Draft"}
                </Badge>
                {plan.outdated ? (
                  <Badge tone="warning" icon={<AlertTriangle size={11} />}>
                    Outdated
                  </Badge>
                ) : (
                  <Badge tone="success" icon={<CheckCircle2 size={11} />}>
                    Current
                  </Badge>
                )}
                <Badge tone={getSolverBadgeTone(plan.solver_status)}>
                  {plan.solver_status}
                </Badge>
              </div>

              <span className="plan-chip__meta tabular-nums">
                {plan.preference_score === null
                  ? "No applicable preferences"
                  : `Preference score: ${plan.preference_score.toFixed(1)}`}
              </span>
            </button>
          );
        })}
      </div>
    </section>
  );
}
