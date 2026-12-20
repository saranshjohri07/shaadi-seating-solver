import { CalendarCheck, Clock, MapPin } from "lucide-react";
import { useOutletContext } from "react-router-dom";
import type { WeddingEvent } from "../api/types";
import { Badge } from "../components/Badge";

export interface GuestOutletContext {
  event: WeddingEvent;
  guestId: string;
}

export function GuestSectionPage({ section }: { section: "rsvp" | "table" }) {
  const { guestId } = useOutletContext<GuestOutletContext>();

  return (
    <section className="guest-card panel-enter">
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "8px",
          flexWrap: "wrap",
        }}
      >
        <div style={{ display: "inline-flex", alignItems: "center", gap: "10px" }}>
          <span
            className="phase-card__icon"
            style={{ width: "36px", height: "36px" }}
            aria-hidden="true"
          >
            {section === "rsvp" ? <CalendarCheck size={18} /> : <MapPin size={18} />}
          </span>
          <h2 style={{ fontSize: "20px" }}>
            {section === "rsvp" ? "RSVP & seating needs" : "Your table assignment"}
          </h2>
        </div>
        <Badge tone="gold" icon={<Clock size={12} />}>
          Coming in F4
        </Badge>
      </div>

      <p style={{ fontSize: "14px", color: "var(--muted)" }}>
        {section === "rsvp"
          ? "Guests will be able to confirm attendance, share warmth and wheelchair seating needs, and select a preferred zone right from this invitation view."
          : "Once a finalized seating plan is published for the latest wedding details, this page will display your assigned table and seating zone."}
      </p>

      <div
        style={{
          padding: "10px 12px",
          borderRadius: "8px",
          backgroundColor: "var(--surface-subtle)",
          border: "1px solid var(--border)",
          fontSize: "12px",
          color: "var(--muted)",
          overflowWrap: "anywhere",
        }}
      >
        Guest reference: <strong style={{ color: "var(--text)" }}>{guestId}</strong>
      </div>
    </section>
  );
}
