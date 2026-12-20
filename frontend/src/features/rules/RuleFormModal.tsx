import {
  AlertTriangle,
  Check,
  Search,
  Split,
  UsersRound,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";
import {
  ConstraintPriority,
  ConstraintType,
  type FamilyGroup,
  type Guest,
} from "../../api/types";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";

export interface RuleDraftValues {
  type: ConstraintType;
  guest_ids: string[];
  priority: ConstraintPriority;
  weight: number;
}

export interface RuleFormModalProps {
  open: boolean;
  onClose: () => void;
  guests: Guest[];
  families: FamilyGroup[];
  initial?: RuleDraftValues | null;
  onSave: (values: RuleDraftValues) => void;
}

function RuleFormFields({
  guests,
  families,
  initial,
  onSave,
  onClose,
}: Omit<RuleFormModalProps, "open">) {
  const isEditing = Boolean(initial);
  const [type, setType] = useState<ConstraintType>(initial?.type ?? ConstraintType.TOGETHER);
  const [priority, setPriority] = useState<ConstraintPriority>(
    initial?.priority ?? ConstraintPriority.MANDATORY,
  );
  const [weight, setWeight] = useState<number>(initial?.weight ?? 1);
  const [selectedIds, setSelectedIds] = useState<string[]>(initial?.guest_ids ?? []);
  const [search, setSearch] = useState("");
  const [error, setError] = useState<string | null>(null);

  const familyNameById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const family of families) {
      map[family.family_group_id] = family.name;
    }
    return map;
  }, [families]);

  const guestById = useMemo(() => {
    const map: Record<string, Guest> = {};
    for (const guest of guests) {
      map[guest.guest_id] = guest;
    }
    return map;
  }, [guests]);

  const filteredGuests = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return guests;
    return guests.filter((guest) => {
      const familyName = guest.family_group_id
        ? familyNameById[guest.family_group_id] ?? ""
        : "";
      return (
        guest.name.toLowerCase().includes(q) || familyName.toLowerCase().includes(q)
      );
    });
  }, [guests, familyNameById, search]);

  const isSeparate = type === ConstraintType.SEPARATE;
  const maxGuestsReached = isSeparate && selectedIds.length >= 2;

  const toggleGuest = (guestId: string) => {
    setError(null);
    setSelectedIds((prev) => {
      if (prev.includes(guestId)) {
        return prev.filter((id) => id !== guestId);
      }
      if (isSeparate && prev.length >= 2) {
        return prev;
      }
      return [...prev, guestId];
    });
  };

  const handleTypeChange = (nextType: ConstraintType) => {
    setType(nextType);
    setError(null);
  };

  const handlePriorityChange = (nextPriority: ConstraintPriority) => {
    setPriority(nextPriority);
    if (nextPriority === ConstraintPriority.PREFERRED && weight === 1) {
      setWeight(5);
    }
    setError(null);
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);

    const uniqueIds = Array.from(new Set(selectedIds));
    if (uniqueIds.length < 2) {
      setError("Select at least two distinct guests for a seating rule.");
      return;
    }
    if (type === ConstraintType.SEPARATE && uniqueIds.length !== 2) {
      setError("A separation rule requires exactly two guests.");
      return;
    }
    if (!Number.isInteger(weight) || weight < 1 || weight > 100) {
      setError("Weight must be a whole number between 1 and 100.");
      return;
    }

    onSave({
      type,
      guest_ids: uniqueIds,
      priority,
      weight,
    });
    onClose();
  };

  return (
    <form onSubmit={handleSubmit} className="form-stack" noValidate>
      <div className="form-grid-2">
        <div className="field">
          <span className="field__label">Rule type</span>
          <div className="segmented segmented--2" role="radiogroup" aria-label="Rule type">
            <button
              type="button"
              role="radio"
              aria-checked={type === ConstraintType.TOGETHER}
              className={`segmented__option${type === ConstraintType.TOGETHER ? " segmented__option--primary" : ""}`}
              onClick={() => handleTypeChange(ConstraintType.TOGETHER)}
            >
              <UsersRound size={14} aria-hidden="true" />
              <span>Together</span>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={type === ConstraintType.SEPARATE}
              className={`segmented__option${type === ConstraintType.SEPARATE ? " segmented__option--declined" : ""}`}
              onClick={() => handleTypeChange(ConstraintType.SEPARATE)}
            >
              <Split size={14} aria-hidden="true" />
              <span>Separate</span>
            </button>
          </div>
          <span className="field__hint">
            {isSeparate ? "Requires exactly 2 guests." : "Select 2 or more guests."}
          </span>
        </div>

        <div className="field">
          <span className="field__label">Priority</span>
          <div className="segmented segmented--2" role="radiogroup" aria-label="Rule priority">
            <button
              type="button"
              role="radio"
              aria-checked={priority === ConstraintPriority.MANDATORY}
              className={`segmented__option${priority === ConstraintPriority.MANDATORY ? " segmented__option--primary" : ""}`}
              onClick={() => handlePriorityChange(ConstraintPriority.MANDATORY)}
            >
              <span>Mandatory</span>
            </button>
            <button
              type="button"
              role="radio"
              aria-checked={priority === ConstraintPriority.PREFERRED}
              className={`segmented__option${priority === ConstraintPriority.PREFERRED ? " segmented__option--pending" : ""}`}
              onClick={() => handlePriorityChange(ConstraintPriority.PREFERRED)}
            >
              <span>Preferred</span>
            </button>
          </div>
          <span className="field__hint">
            {priority === ConstraintPriority.MANDATORY
              ? "Must always be satisfied."
              : "Soft preference scored by weight."}
          </span>
        </div>
      </div>

      <div className="field">
        <label htmlFor="rule-weight" className="field__label">
          Weight (1–100)
        </label>
        <input
          id="rule-weight"
          type="number"
          min={1}
          max={100}
          step={1}
          inputMode="numeric"
          className="input-control tabular-nums"
          style={{ maxWidth: "160px" }}
          value={Number.isNaN(weight) ? "" : weight}
          onChange={(e) => setWeight(e.target.value === "" ? NaN : Number(e.target.value))}
        />
        <span className="field__hint">
          Higher weights prioritize preferred rules during optimization. Mandatory rules always
          require a valid weight between 1 and 100.
        </span>
      </div>

      <div className="field">
        <span className="field__label">
          Guests ({selectedIds.length}
          {isSeparate ? " / 2" : " selected"})
        </span>

        {selectedIds.length > 0 ? (
          <div className="rule-guests" aria-label="Selected guests">
            {selectedIds.map((guestId) => {
              const guest = guestById[guestId];
              return (
                <span key={guestId} className="guest-chip">
                  <span>{guest ? guest.name : guestId}</span>
                  <button
                    type="button"
                    className="guest-chip__remove"
                    onClick={() => toggleGuest(guestId)}
                    aria-label={`Remove ${guest ? guest.name : guestId}`}
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                </span>
              );
            })}
          </div>
        ) : null}

        <div className="guest-picker">
          <div className="guest-picker__search">
            <Search size={14} className="search-wrap__icon" aria-hidden="true" />
            <label htmlFor="rule-guest-search" className="sr-only">
              Search guests to add to this rule
            </label>
            <input
              id="rule-guest-search"
              type="search"
              className="input-control"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search guests by name or family…"
            />
          </div>

          <div className="guest-picker__list" role="listbox" aria-multiselectable="true">
            {filteredGuests.length === 0 ? (
              <p style={{ padding: "16px", fontSize: "13px", color: "var(--muted)", textAlign: "center" }}>
                No matching guests found.
              </p>
            ) : (
              filteredGuests.slice(0, 80).map((guest) => {
                const selected = selectedIds.includes(guest.guest_id);
                const disabled = !selected && maxGuestsReached;
                const familyName = guest.family_group_id
                  ? familyNameById[guest.family_group_id]
                  : null;
                return (
                  <button
                    key={guest.guest_id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    disabled={disabled}
                    className={`guest-picker__item${selected ? " guest-picker__item--selected" : ""}`}
                    onClick={() => toggleGuest(guest.guest_id)}
                  >
                    <span>
                      <span className="guest-picker__name">{guest.name}</span>
                      {familyName ? (
                        <span className="guest-picker__meta"> • {familyName}</span>
                      ) : null}
                    </span>
                    <span className="guest-picker__meta">
                      {selected ? (
                        <Check size={15} aria-hidden="true" style={{ color: "var(--primary)" }} />
                      ) : (
                        guest.rsvp_status
                      )}
                    </span>
                  </button>
                );
              })
            )}
            {filteredGuests.length > 80 ? (
              <p style={{ padding: "8px 12px", fontSize: "12px", color: "var(--muted)", textAlign: "center" }}>
                Showing first 80 guests — type to narrow search.
              </p>
            ) : null}
          </div>
        </div>
      </div>

      {error ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <span>{error}</span>
        </div>
      ) : null}

      <div style={{ display: "flex", justifyContent: "flex-end", gap: "8px", paddingTop: "8px" }}>
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" variant="primary">
          {isEditing ? "Update rule" : "Add rule"}
        </Button>
      </div>
    </form>
  );
}

export function RuleFormModal({
  open,
  onClose,
  guests,
  families,
  initial,
  onSave,
}: RuleFormModalProps) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={initial ? "Edit seating rule" : "Add seating rule"}
      subtitle="Rules are staged locally until you save the seating rules collection."
      size="md"
    >
      <RuleFormFields
        key={initial ? `edit-${initial.type}-${initial.guest_ids.join(",")}` : "create-rule"}
        guests={guests}
        families={families}
        initial={initial}
        onSave={onSave}
        onClose={onClose}
      />
    </Modal>
  );
}
