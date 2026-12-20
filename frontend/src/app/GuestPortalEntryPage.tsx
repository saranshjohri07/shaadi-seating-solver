import { ArrowLeft, Smartphone, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { BrandMark } from "../components/BrandMark";

export function GuestPortalEntryPage() {
  return (
    <div className="guest-shell">
      <div className="guest-frame panel-enter">
        <header className="guest-invitation">
          <div className="guest-invitation__inner">
            <span className="guest-invitation__badge">
              <Sparkles size={12} aria-hidden="true" />
              <span>Demo guest preview</span>
            </span>
            <BrandMark size="sm" tone="light" />
            <h1 className="guest-invitation__title">Guest Portal</h1>
            <p className="guest-invitation__date">Mobile-first RSVP &amp; table preview</p>
          </div>
        </header>

        <section className="guest-card">
          <div style={{ display: "inline-flex", alignItems: "center", gap: "10px" }}>
            <span className="phase-card__icon" style={{ width: "38px", height: "38px" }} aria-hidden="true">
              <Smartphone size={18} />
            </span>
            <h2 style={{ fontSize: "20px" }}>Select a guest from your wedding</h2>
          </div>

          <p style={{ fontSize: "14px", color: "var(--muted)" }}>
            Open a wedding, go to <strong>Guests</strong>, and click the mobile preview icon next
            to any guest to experience their personalized RSVP and table view.
          </p>

          <p style={{ fontSize: "13px", color: "var(--muted)" }}>
            This preview uses synthetic data only and does not include guest sign-in.
          </p>

          <Link to="/" className="btn btn--primary btn--touch btn--block">
            <ArrowLeft size={16} aria-hidden="true" />
            <span>Back to weddings</span>
          </Link>
        </section>
      </div>
    </div>
  );
}
