import { LayoutGrid } from "lucide-react";
import { PhasePlaceholder } from "../components/PhasePlaceholder";

export type PendingOrganizerSection = "seating";

export function OrganizerSectionPage({ section: _section }: { section: PendingOrganizerSection }) {
  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header>
        <h1 className="page-title">Seating plans</h1>
        <p className="page-subtitle">
          Generate seating, review snapshots, adapt to late RSVPs, finalize, and export.
        </p>
      </header>

      <PhasePlaceholder
        icon={<LayoutGrid size={20} />}
        title="Interactive seating map & adaptive reflow"
        phaseLabel="Upcoming (F3–F5)"
        summary="Generate an optimized seating chart, explore each table interactively, repair plans when RSVPs change, adjust drafts manually, finalize, and export to CSV."
        plannedItems={[
          "Interactive clickable venue map backed by immutable plan snapshots",
          "Side-by-side adaptive reflow comparison showing retained, moved, and new guests",
          "Manual move previews, lock/unlock controls on drafts, finalization, and CSV export",
        ]}
      />
    </div>
  );
}
