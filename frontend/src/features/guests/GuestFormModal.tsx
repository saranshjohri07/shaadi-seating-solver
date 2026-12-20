import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  XCircle,
} from "lucide-react";
import { useState, type FormEvent } from "react";
import { createGuest, updateGuest } from "../../api/guests";
import {
  RSVPStatus,
  WarmRequirement,
  type FamilyGroup,
  type Guest,
  type GuestUpdate,
  type Zone,
} from "../../api/types";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { getErrorMessage } from "../../lib/format";

export interface GuestFormModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
  families: FamilyGroup[];
  guest?: Guest | null;
}

interface GuestFormFieldsProps {
  eventId: string;
  families: FamilyGroup[];
  guest?: Guest | null;
  onClose: () => void;
}

function GuestFormFields({ eventId, families, guest, onClose }: GuestFormFieldsProps) {
  const isEditing = Boolean(guest);
  const { pushToast } = useToast();
  const { invalidateAfterGuestMutation } = useEventInvalidation();

  const [name, setName] = useState(guest?.name ?? "");
  const [familyGroupId, setFamilyGroupId] = useState<string>(guest?.family_group_id ?? "");
  const [rsvpStatus, setRsvpStatus] = useState<RSVPStatus>(guest?.rsvp_status ?? RSVPStatus.PENDING);
  const [warmRequired, setWarmRequired] = useState<boolean>(
    guest?.requirements.warm_seating === WarmRequirement.REQUIRED,
  );
  const [wheelchairAccess, setWheelchairAccess] = useState<boolean>(
    guest?.requirements.wheelchair_access ?? false,
  );
  const [preferredZone, setPreferredZone] = useState<string>(
    guest?.preferences.preferred_zone ?? "",
  );
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      const trimmedName = name.trim();
      if (!trimmedName) {
        throw new Error("Please enter the guest's name.");
      }

      const nextFamilyId = familyGroupId.trim() ? familyGroupId : null;
      const nextWarm = warmRequired ? WarmRequirement.REQUIRED : WarmRequirement.NONE;
      const nextZone = (preferredZone.trim() ? preferredZone : null) as Zone | null;

      if (!guest) {
        return createGuest(eventId, {
          name: trimmedName,
          family_group_id: nextFamilyId,
          rsvp_status: rsvpStatus,
          requirements: {
            warm_seating: nextWarm,
            wheelchair_access: wheelchairAccess,
          },
          preferences: {
            preferred_zone: nextZone,
          },
        });
      }

      // Send only explicitly changed keys on PATCH; null clears family or preferred zone.
      const patch: GuestUpdate = {};
      if (trimmedName !== guest.name) patch.name = trimmedName;
      if (nextFamilyId !== guest.family_group_id) patch.family_group_id = nextFamilyId;
      if (rsvpStatus !== guest.rsvp_status) patch.rsvp_status = rsvpStatus;

      const reqPatch: NonNullable<GuestUpdate["requirements"]> = {};
      if (nextWarm !== guest.requirements.warm_seating) reqPatch.warm_seating = nextWarm;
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
    onSuccess: async (saved) => {
      await invalidateAfterGuestMutation(eventId);
      pushToast(isEditing ? `Updated "${saved.name}".` : `Added "${saved.name}".`, "success");
      onClose();
    },
    onError: (err) => {
      setServerError(getErrorMessage(err));
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFieldError(null);
    setServerError(null);

    if (!name.trim()) {
      setFieldError("Please enter the guest's name.");
      return;
    }

    mutation.mutate();
  };

  return (
    <form onSubmit={handleSubmit} className="form-stack" noValidate>
      <div className="field">
        <label htmlFor="guest-name" className="field__label">
          Full name
          <span className="field__required" aria-hidden="true">
            *
          </span>
        </label>
        <input
          id="guest-name"
          type="text"
          className={`input-control${fieldError ? " input-control--error" : ""}`}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (fieldError) setFieldError(null);
          }}
          placeholder="e.g. Asha Sharma"
          autoFocus
          required
          disabled={mutation.isPending}
        />
        {fieldError ? (
          <p className="field__error" role="alert">
            {fieldError}
          </p>
        ) : null}
      </div>

      <div className="form-grid-2">
        <div className="field">
          <label htmlFor="guest-family" className="field__label">
            Family group
          </label>
          <select
            id="guest-family"
            className="input-control"
            value={familyGroupId}
            onChange={(e) => setFamilyGroupId(e.target.value)}
            disabled={mutation.isPending}
          >
            <option value="">No family group</option>
            {families.map((family) => (
              <option key={family.family_group_id} value={family.family_group_id}>
                {family.name}
              </option>
            ))}
          </select>
          <span className="field__hint">
            {families.length === 0
              ? "Add families from the Families button to group guests."
              : "Family grouping helps keep loved ones close."}
          </span>
        </div>

        <div className="field">
          <label htmlFor="guest-preferred-zone" className="field__label">
            Preferred zone
          </label>
          <select
            id="guest-preferred-zone"
            className="input-control"
            value={preferredZone}
            onChange={(e) => setPreferredZone(e.target.value)}
            disabled={mutation.isPending}
          >
            <option value="">No preference</option>
            <option value="warm">Warm zone</option>
            <option value="normal">Normal zone</option>
            <option value="draught">Draught / cooler zone</option>
          </select>
          <span className="field__hint">Soft preference — never overrides hard rules.</span>
        </div>
      </div>

      <div className="field">
        <span className="field__label">RSVP status</span>
        <div className="segmented" role="radiogroup" aria-label="RSVP status">
          {(
            [
              { value: RSVPStatus.CONFIRMED, label: "Confirmed", icon: CheckCircle2 },
              { value: RSVPStatus.PENDING, label: "Pending", icon: Clock },
              { value: RSVPStatus.DECLINED, label: "Declined", icon: XCircle },
            ] as const
          ).map(({ value, label, icon: Icon }) => {
            const active = rsvpStatus === value;
            return (
              <button
                key={value}
                type="button"
                role="radio"
                aria-checked={active}
                className={`segmented__option${active ? ` segmented__option--${value}` : ""}`}
                onClick={() => setRsvpStatus(value)}
                disabled={mutation.isPending}
              >
                <Icon size={14} aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
        <span className="field__hint">Only confirmed guests receive table assignments.</span>
      </div>

      <div className="fieldset-box">
        <span className="fieldset-box__title">Seating requirements (mandatory)</span>

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={warmRequired}
            onChange={(e) => setWarmRequired(e.target.checked)}
            disabled={mutation.isPending}
          />
          <span className="checkbox-row__text">
            <span className="checkbox-row__title">Warm seating required</span>
            <span className="checkbox-row__desc">
              Guest must be placed at a table marked as warm.
            </span>
          </span>
        </label>

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={wheelchairAccess}
            onChange={(e) => setWheelchairAccess(e.target.checked)}
            disabled={mutation.isPending}
          />
          <span className="checkbox-row__text">
            <span className="checkbox-row__title">Wheelchair space required</span>
            <span className="checkbox-row__desc">
              Guest must be seated at a table with available wheelchair space.
            </span>
          </span>
        </label>
      </div>

      {serverError ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <span>{serverError}</span>
        </div>
      ) : null}

      <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px", paddingTop: "8px" }}>
        <Button variant="secondary" onClick={onClose} disabled={mutation.isPending}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" disabled={mutation.isPending}>
          {mutation.isPending ? (
            <Loader2 size={15} className="icon-spin" aria-hidden="true" />
          ) : null}
          <span>
            {mutation.isPending
              ? isEditing
                ? "Saving…"
                : "Adding…"
              : isEditing
                ? "Save guest"
                : "Add guest"}
          </span>
        </Button>
      </div>
    </form>
  );
}

export function GuestFormModal({ open, onClose, eventId, families, guest }: GuestFormModalProps) {
  const isEditing = Boolean(guest);
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEditing ? `Edit ${guest?.name ?? "guest"}` : "Add a guest"}
      subtitle={
        isEditing
          ? "Changes to RSVP, needs, or preferences create a new wedding input version."
          : "Record RSVP status, warmth or wheelchair requirements, and zone preference."
      }
      size="md"
    >
      <GuestFormFields
        key={guest ? `edit-guest-${guest.guest_id}` : "create-guest"}
        eventId={eventId}
        families={families}
        guest={guest}
        onClose={onClose}
      />
    </Modal>
  );
}
