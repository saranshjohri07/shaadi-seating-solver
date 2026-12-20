import type { ReactNode } from "react";
import { Clock } from "lucide-react";
import { Badge } from "./Badge";

export interface PhasePlaceholderProps {
  icon: ReactNode;
  title: string;
  phaseLabel: string;
  summary: string;
  plannedItems: string[];
  action?: ReactNode;
}

export function PhasePlaceholder({
  icon,
  title,
  phaseLabel,
  summary,
  plannedItems,
  action,
}: PhasePlaceholderProps) {
  return (
    <section className="phase-card panel-enter" aria-label={title}>
      <div className="phase-card__head">
        <div className="phase-card__title-wrap">
          <div className="phase-card__icon" aria-hidden="true">
            {icon}
          </div>
          <div>
            <h2 className="phase-card__title">{title}</h2>
          </div>
        </div>
        <Badge tone="gold" icon={<Clock size={12} />}>
          {phaseLabel}
        </Badge>
      </div>

      <p className="phase-card__body">{summary}</p>

      <ul className="phase-list">
        {plannedItems.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>

      {action ? <div className="phase-card__foot">{action}</div> : null}
    </section>
  );
}
