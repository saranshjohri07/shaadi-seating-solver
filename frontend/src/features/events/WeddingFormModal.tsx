import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, Loader2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { createEvent, updateEvent } from "../../api/events";
import type { EventUpdate, WeddingEvent } from "../../api/types";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { getErrorMessage } from "../../lib/format";

export interface WeddingFormModalProps {
  open: boolean;
  onClose: () => void;
  /** When provided, edits this wedding; otherwise creates a new one. */
  event?: WeddingEvent | null;
  onSuccess?: (saved: WeddingEvent) => void;
}

interface WeddingFormFieldsProps {
  event?: WeddingEvent | null;
  onClose: () => void;
  onSuccess?: (saved: WeddingEvent) => void;
}

function WeddingFormFields({ event, onClose, onSuccess }: WeddingFormFieldsProps) {
  const isEditing = Boolean(event);
  const { pushToast } = useToast();
  const { invalidateAfterEventMetadataChange } = useEventInvalidation();

  const [name, setName] = useState(event?.name ?? "");
  const [weddingDate, setWeddingDate] = useState(event?.wedding_date ?? "");
  const [expectedGuests, setExpectedGuests] = useState(
    event ? String(event.expected_guests) : "0",
  );
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: async () => {
      const trimmedName = name.trim();
      const parsedExpected = Number(expectedGuests.trim() === "" ? "0" : expectedGuests);

      if (!trimmedName) {
        throw new Error("Please enter a wedding name.");
      }
      if (!Number.isInteger(parsedExpected) || parsedExpected < 0) {
        throw new Error("Expected guests must be a whole number of 0 or more.");
      }

      const normalizedDate = weddingDate.trim() ? weddingDate.trim() : null;

      if (!event) {
        return createEvent({
          name: trimmedName,
          wedding_date: normalizedDate,
          expected_guests: parsedExpected,
        });
      }

      const patch: EventUpdate = {};
      if (trimmedName !== event.name) patch.name = trimmedName;
      if (normalizedDate !== event.wedding_date) patch.wedding_date = normalizedDate;
      if (parsedExpected !== event.expected_guests) patch.expected_guests = parsedExpected;

      if (Object.keys(patch).length === 0) {
        return event;
      }

      return updateEvent(event.event_id, patch);
    },
    onSuccess: async (saved) => {
      await invalidateAfterEventMetadataChange(saved.event_id);
      pushToast(isEditing ? "Wedding details updated." : `"${saved.name}" created.`, "success");
      onSuccess?.(saved);
      onClose();
    },
    onError: (err) => {
      setServerError(getErrorMessage(err));
    },
  });

  const handleSubmit = (formEvent: FormEvent<HTMLFormElement>) => {
    formEvent.preventDefault();
    setFieldError(null);
    setServerError(null);

    if (!name.trim()) {
      setFieldError("Please enter a wedding name.");
      return;
    }

    const parsedExpected = Number(expectedGuests.trim() === "" ? "0" : expectedGuests);
    if (!Number.isInteger(parsedExpected) || parsedExpected < 0) {
      setFieldError("Expected guests must be a whole number of 0 or more.");
      return;
    }

    mutation.mutate();
  };

  return (
    <form id="wedding-form" onSubmit={handleSubmit} className="form-stack" noValidate>
      <div className="field">
        <label htmlFor="wedding-name" className="field__label">
          Wedding name
          <span className="field__required" aria-hidden="true">
            *
          </span>
        </label>
        <input
          id="wedding-name"
          type="text"
          className={`input-control${fieldError && !name.trim() ? " input-control--error" : ""}`}
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (fieldError) setFieldError(null);
          }}
          placeholder="e.g. Aditi & Rohan — Winter Reception"
          maxLength={140}
          autoFocus
          required
          disabled={mutation.isPending}
        />
      </div>

      <div className="form-grid-2">
        <div className="field">
          <label htmlFor="wedding-date" className="field__label">
            Wedding date
          </label>
          <input
            id="wedding-date"
            type="date"
            className="input-control"
            value={weddingDate}
            onChange={(e) => setWeddingDate(e.target.value)}
            disabled={mutation.isPending}
          />
          <span className="field__hint">Optional. Leave blank if undecided.</span>
        </div>

        <div className="field">
          <label htmlFor="wedding-expected-guests" className="field__label">
            Expected guests
          </label>
          <input
            id="wedding-expected-guests"
            type="number"
            min={0}
            step={1}
            inputMode="numeric"
            className="input-control tabular-nums"
            value={expectedGuests}
            onChange={(e) => {
              setExpectedGuests(e.target.value);
              if (fieldError) setFieldError(null);
            }}
            disabled={mutation.isPending}
          />
          <span className="field__hint">Planning target only; confirmed RSVPs drive seating.</span>
        </div>
      </div>

      {fieldError ? (
        <p className="field__error" role="alert">
          {fieldError}
        </p>
      ) : null}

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
                : "Creating…"
              : isEditing
                ? "Save details"
                : "Create wedding"}
          </span>
        </Button>
      </div>
    </form>
  );
}

export function WeddingFormModal({ open, onClose, event, onSuccess }: WeddingFormModalProps) {
  const isEditing = Boolean(event);
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={isEditing ? "Edit wedding details" : "Create a wedding"}
      subtitle={
        isEditing
          ? "Update the event name, date, or expected guest target."
          : "Start a fresh seating workspace for your celebration."
      }
      size="md"
    >
      <WeddingFormFields
        key={event ? `edit-${event.event_id}-${event.version}` : "create-new"}
        event={event}
        onClose={onClose}
        onSuccess={onSuccess}
      />
    </Modal>
  );
}
