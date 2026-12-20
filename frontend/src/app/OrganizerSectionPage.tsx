import { Compass, LayoutGrid, Scale } from "lucide-react";
import { PhasePlaceholder } from "../components/PhasePlaceholder";

export type PendingOrganizerSection = "venue" | "rules" | "seating";

interface SectionCopy {
  heading: string;
  subheading: string;
  phaseLabel: string;
  placeholderTitle: string;
  summary: string;
  plannedItems: string[];
}

const SECTION_COPY: Record<PendingOrganizerSection, SectionCopy> = {
  venue: {
    heading: "Venue tables",
    subheading: "Configure tables, thermal zones, wheelchair spaces, and layout positions.",
    phaseLabel: "Coming next (F2)",
    placeholderTitle: "Table layout & thermal zones",
    summary:
      "Design your room layout with warm, normal, and draught zones, set wheelchair space counts within each table's capacity, and mark unavailable tables.",
    plannedItems: [
      "Add, edit, and remove tables with capacity and wheelchair space validation",
      "Assign warm, normal, or draught zones for guest comfort",
      "Toggle table availability and arrange display positions on the floor grid",
    ],
  },
  rules: {
    heading: "Seating rules",
    subheading: "Define family and interpersonal rules and verify seating readiness.",
    phaseLabel: "Coming next (F2)",
    placeholderTitle: "Together & separate rules",
    summary:
      "Capture mandatory and preferred seating relationships — then run a readiness check before generating a seating plan.",
    plannedItems: [
      "Keep loved ones together or separate specific pairs",
      "Choose mandatory requirements or weighted soft preferences (1–100)",
      "Run server readiness checks to spot capacity or accessibility blockers",
    ],
  },
  seating: {
    heading: "Seating plans",
    subheading: "Generate seating, review snapshots, adapt to late RSVPs, finalize, and export.",
    phaseLabel: "Upcoming (F3–F5)",
    placeholderTitle: "Interactive seating map & adaptive reflow",
    summary:
      "Generate an optimized seating chart, explore each table interactively, repair plans when RSVPs change, adjust drafts manually, finalize, and export to CSV.",
    plannedItems: [
      "Interactive clickable venue map backed by immutable plan snapshots",
      "Side-by-side adaptive reflow comparison showing retained, moved, and new guests",
      "Manual move previews, lock/unlock controls on drafts, finalization, and CSV export",
    ],
  },
};

function SectionIcon({ section }: { section: PendingOrganizerSection }) {
  switch (section) {
    case "venue":
      return <Compass size={20} />;
    case "rules":
      return <Scale size={20} />;
    case "seating":
      return <LayoutGrid size={20} />;
  }
}

export function OrganizerSectionPage({ section }: { section: PendingOrganizerSection }) {
  const copy = SECTION_COPY[section];

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header>
        <h1 className="page-title">{copy.heading}</h1>
        <p className="page-subtitle">{copy.subheading}</p>
      </header>

      <PhasePlaceholder
        icon={<SectionIcon section={section} />}
        title={copy.placeholderTitle}
        phaseLabel={copy.phaseLabel}
        summary={copy.summary}
        plannedItems={copy.plannedItems}
      />
    </div>
  );
}
