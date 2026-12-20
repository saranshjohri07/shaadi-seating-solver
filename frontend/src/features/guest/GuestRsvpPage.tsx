import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowRight,
  CalendarCheck,
  CheckCircle2,
  Clock,
  Loader2,
  XCircle,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { updateGuest } from "../../api/guests";
import {
  RSVPStatus,
  WarmRequirement,
  type Guest,
  type GuestUpdate,
  type Zone,
} from "../../api/types";
import type { GuestOutletContext } from "../../app/GuestShell";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { queryKeys } from "../../hooks/queryKeys";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { getErrorMessage } from "../../lib/format";

function rsvpBadge(status: RSVPStatus) {
  switch (status) {
    case RSVPStatus.CONFIRMED:
      return (
        <Badge tone="success" icon={<CheckCircle2 size={12} />}>
          Confirmed
        </Badge>
      );
    case RSVPStatus.DECLINED:
      return (
        <Badge tone="danger" icon={<XCircle size={12} />}>
          Declined
        </Badge>
      );
    default:
      return (
        <Badge tone="warning" icon={<Clock size={12} />}>
          Pending
        </Badge>
      );
  }
}

interface GuestRsvpFormProps {
  eventId: string;
  guest: Guest;
}

function GuestRsvpForm({ eventId, guest }: GuestRsvpFormProps) {
  const queryClient = useQueryClient();
  const { pushToast } = useToast();
  const { invalidateAfterGuestMutation } = useEventInvalidation();

  const [rsvpStatus, setRsvpStatus] = useState<RSVPStatus>(guest.rsvp_status);
  const [warmRequired, setWarmRequired] = useState<boolean>(
    guest.requirements.warm_seating === WarmRequirement.REQUIRED,
  );
  const [wheelchairAccess, setWheelchairAccess] = useState<boolean>(
    guest.requirements.wheelchair_access,
  );
  const [preferredZone, setPreferredZone] = useState<string>(
    guest.preferences.preferred_zone ?? "",
  );
  const [savedNotice, setSavedNotice] = useState<Guest | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const nextWarm = warmRequired ? WarmRequirement.REQUIRED : WarmRequirement.NONE;
  const nextZone = (preferredZone.trim() ? preferredZone : null) as Zone | null;

  const hasChanges =
    rsvpStatus !== guest.rsvp_status ||
    nextWarm !== guest.requirements.warm_seating ||
    wheelchairAccess !== guest.requirements.wheelchair_access ||
    nextZone !== guest.preferences.preferred_zone;

  const mutation = useMutation({
    mutationFn: async () => {
      // Send only explicitly modified fields on PATCH.
      const patch: GuestUpdate = {};
      if (rsvpStatus !== guest.rsvp_status) {
        patch.rsvp_status = rsvpStatus;
      }

      const reqPatch: NonNullable<GuestUpdate["requirements"]> = {};
      if (nextWarm !== guest.requirements.warm_seating) {
        reqPatch.warm_seating = nextWarm;
      }
      if (wheelchairAccess !== guest.requirements.wheelchair_access) {
        reqPatch.wheelchair_access = wheelchairAccess;
      }
      if (Object.keys(reqPatch).length > 0) {
        patch.requirements = reqPatch;
      }

      if (nextZone !== guest.preferences.preferred_zone) {
        patch.preferences = { preferred_zone: nextZone };
      }

      if (Object.keys(patch).length === 0) {
        return guest;
      }

      return updateGuest(eventId, guest.guest_id, patch);
    },
    onSuccess: async (updated) => {
      setErrorMessage(null);
      setSavedNotice(updated);
      queryClient.setQueryData(queryKeys.guest(eventId, guest.guest_id), updated);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: queryKeys.guest(eventId, guest.guest_id) }),
        invalidateAfterGuestMutation(eventId),
      ]);
      pushToast("RSVP details saved.", "success");
    },
    onError: (err) => {
      setSavedNotice(null);
      setErrorMessage(getErrorMessage(err));
    },
  });

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    setErrorMessage(null);
    setSavedNotice(null);
    mutation.mutate();
  };

  const tableHref = `/guest/${encodeURIComponent(eventId)}/${encodeURIComponent(guest.guest_id)}/table`;

  return (
    <section className="guest-card panel-enter" aria-labelledby="guest-rsvp-heading">
      <div className="guest-card__head">
        <div>
          <h2 id="guest-rsvp-heading" className="guest-card__title">
            Your RSVP
          </h2>
          <p className="guest-card__subtitle">
            Share your attendance and seating comfort needs for {guest.name}.
          </p>
        </div>
        {rsvpBadge(guest.rsvp_status)}
      </div>

      <form onSubmit={handleSubmit} className="form-stack" noValidate>
        <fieldset className="guest-fieldset">
          <legend className="field__label">Will you be attending?</legend>
          <div className="guest-rsvp-options" role="radiogroup" aria-label="Attendance response">
            {(
              [
                {
                  value: RSVPStatus.CONFIRMED,
                  label: "Yes, I will attend",
                  desc: "Include me in the seating plan",
                  icon: CheckCircle2,
                },
                {
                  value: RSVPStatus.PENDING,
                  label: "Not sure yet",
                  desc: "Keep my response pending",
                  icon: Clock,
                },
                {
                  value: RSVPStatus.DECLINED,
                  label: "Unable to attend",
                  desc: "No seat needed",
                  icon: XCircle,
                },
              ] as const
            ).map(({ value, label, desc, icon: Icon }) => {
              const active = rsvpStatus === value;
              return (
                <button
                  key={value}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  className={`guest-rsvp-option${active ? ` guest-rsvp-option--${value}` : ""}`}
                  onClick={() => {
                    setRsvpStatus(value);
                    setSavedNotice(null);
                  }}
                  disabled={mutation.isPending}
                >
                  <Icon size={18} aria-hidden="true" style={{ flexShrink: 0 }} />
                  <span className="guest-rsvp-option__text">
                    <span className="guest-rsvp-option__label">{label}</span>
                    <span className="guest-rsvp-option__desc">{desc}</span>
                  </span>
                </button>
              );
            })}
          </div>
        </fieldset>

        <div className="fieldset-box">
          <span className="fieldset-box__title">Seating comfort &amp; accessibility</span>

          <label className="checkbox-row guest-touch-row">
            <input
              type="checkbox"
              checked={warmRequired}
              onChange={(e) => {
                setWarmRequired(e.target.checked);
                setSavedNotice(null);
              }}
              disabled={mutation.isPending}
            />
            <span className="checkbox-row__text">
              <span className="checkbox-row__title">Warm seating required</span>
              <span className="checkbox-row__desc">
                Ensure seating in a warmer area away from cold draughts.
              </span>
            </span>
          </label>

          <label className="checkbox-row guest-touch-row">
            <input
              type="checkbox"
              checked={wheelchairAccess}
              onChange={(e) => {
                setWheelchairAccess(e.target.checked);
                setSavedNotice(null);
              }}
              disabled={mutation.isPending}
            />
            <span className="checkbox-row__text">
              <span className="checkbox-row__title">Wheelchair space required</span>
              <span className="checkbox-row__desc">
                Reserve a table that includes wheelchair space.
              </span>
            </span>
          </label>
        </div>

        <div className="field">
          <label htmlFor="guest-zone-select" className="field__label">
            Preferred seating zone
          </label>
          <select
            id="guest-zone-select"
            className="input-control guest-touch-select"
            value={preferredZone}
            onChange={(e) => {
              setPreferredZone(e.target.value);
              setSavedNotice(null);
            }}
            disabled={mutation.isPending}
          >
            <option value="">No preference</option>
            <option value="warm">Warm zone</option>
            <option value="normal">Normal zone</option>
            <option value="draught">Draught / cooler zone</option>
          </select>
          <span className="field__hint">
            We consider your preference whenever mandatory rules allow.
          </span>
        </div>

        {errorMessage ? (
          <div className="inline-alert inline-alert--danger" role="alert">
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
            <span>{errorMessage}</span>
          </div>
        ) : null}

        {savedNotice ? (
          <div className="inline-alert inline-alert--success" role="status">
            <CheckCircle2 size={16} aria-hidden="true" className="inline-alert__icon" />
            <div style={{ display: "flex", flexDirection: "column", gap: "8px", flex: 1 }}>
              <span>
                Your RSVP has been saved as{" "}
                <strong>
                  {savedNotice.rsvp_status === RSVPStatus.CONFIRMED
                    ? "Confirmed"
                    : savedNotice.rsvp_status === RSVPStatus.DECLINED
                      ? "Declined"
                      : "Pending"}
                </strong>
                .
              </span>
              {savedNotice.rsvp_status === RSVPStatus.CONFIRMED ? (
                <Link to={tableHref} className="btn btn--secondary btn--sm" style={{ alignSelf: "flex-start" }}>
                  <span>Check My Table</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              ) : null}
            </div>
          </div>
        ) : null}

        <Button
          type="submit"
          variant="primary"
          size="touch"
          fullWidth
          disabled={mutation.isPending || !hasChanges}
        >
          {mutation.isPending ? (
            <Loader2 size={16} className="icon-spin" aria-hidden="true" />
          ) : (
            <CalendarCheck size={16} aria-hidden="true" />
          )}
          <span>
            {mutation.isPending
              ? "Saving RSVP…"
              : hasChanges
                ? "Save RSVP"
                : "RSVP up to date"}
          </span>
        </Button>
      </form>
    </section>
  );
}

export function GuestRsvpPage() {
  const { event, guest } = useOutletContext<GuestOutletContext>();
  const formKey = [
    guest.guest_id,
    guest.rsvp_status,
    guest.requirements.warm_seating,
    String(guest.requirements.wheelchair_access),
    guest.preferences.preferred_zone ?? "none",
  ].join(":");

  return <GuestRsvpForm key={formKey} eventId={event.event_id} guest={guest} />;
}
