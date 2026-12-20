import { Navigate, Route, Routes } from "react-router-dom";
import { GuestsPage } from "../features/guests/GuestsPage";
import { OverviewPage } from "../features/overview/OverviewPage";
import { RulesPage } from "../features/rules/RulesPage";
import { VenuePage } from "../features/venue/VenuePage";
import { EventSelectorPage } from "./EventSelectorPage";
import { GuestPortalEntryPage } from "./GuestPortalEntryPage";
import { GuestSectionPage } from "./GuestSectionPage";
import { GuestShell } from "./GuestShell";
import { NotFoundPage } from "./NotFoundPage";
import { OrganizerSectionPage } from "./OrganizerSectionPage";
import { OrganizerShell } from "./OrganizerShell";

export function AppRouter() {
  return (
    <Routes>
      <Route path="/" element={<EventSelectorPage />} />

      <Route path="/organizer/:eventId" element={<OrganizerShell />}>
        <Route index element={<Navigate to="overview" replace />} />
        <Route path="overview" element={<OverviewPage />} />
        <Route path="guests" element={<GuestsPage />} />
        <Route path="venue" element={<VenuePage />} />
        <Route path="rules" element={<RulesPage />} />
        <Route path="seating" element={<OrganizerSectionPage section="seating" />} />
      </Route>

      <Route path="/guest" element={<GuestPortalEntryPage />} />

      <Route path="/guest/:eventId/:guestId" element={<GuestShell />}>
        <Route index element={<GuestSectionPage section="rsvp" />} />
        <Route path="table" element={<GuestSectionPage section="table" />} />
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
