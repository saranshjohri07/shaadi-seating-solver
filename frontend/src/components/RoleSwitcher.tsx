import { Compass, Smartphone } from "lucide-react";
import { Link } from "react-router-dom";

export interface RoleSwitcherProps {
  activeRole: "organizer" | "guest";
  eventId?: string;
}

export function RoleSwitcher({ activeRole, eventId }: RoleSwitcherProps) {
  const encodedEventId = eventId ? encodeURIComponent(eventId) : null;
  const organizerHref = encodedEventId
    ? `/organizer/${encodedEventId}/overview`
    : "/organizer";
  const guestHref = encodedEventId ? `/guest/${encodedEventId}` : "/guest";

  return (
    <nav className="role-switcher" aria-label="Workspace role">
      <Link
        to={organizerHref}
        aria-current={activeRole === "organizer" ? "page" : undefined}
        className={`role-switcher__option${
          activeRole === "organizer" ? " role-switcher__option--active" : ""
        }`}
      >
        <Compass size={14} aria-hidden="true" />
        <span>Organizer</span>
      </Link>
      <Link
        to={guestHref}
        aria-current={activeRole === "guest" ? "page" : undefined}
        className={`role-switcher__option${
          activeRole === "guest" ? " role-switcher__option--active" : ""
        }`}
      >
        <Smartphone size={14} aria-hidden="true" />
        <span>Guest Preview</span>
      </Link>
    </nav>
  );
}
