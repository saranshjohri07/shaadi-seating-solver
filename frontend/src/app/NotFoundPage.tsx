import { ArrowLeft, Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { BrandMark } from "../components/BrandMark";
import { EmptyState } from "../components/StatePanel";

export function NotFoundPage() {
  return (
    <div className="selector-page">
      <header className="selector-header">
        <div className="selector-header__inner">
          <Link to="/" aria-label="The Perfect Seat home">
            <BrandMark />
          </Link>
        </div>
      </header>
      <main className="selector-main" style={{ justifyContent: "center" }}>
        <EmptyState
          icon={<Compass size={22} />}
          title="Page not found"
          message="The address you opened does not match an active Organizer or Guest Portal route."
          action={
            <Link to="/" className="btn btn--primary">
              <ArrowLeft size={15} aria-hidden="true" />
              <span>Go to wedding selector</span>
            </Link>
          }
        />
      </main>
    </div>
  );
}
