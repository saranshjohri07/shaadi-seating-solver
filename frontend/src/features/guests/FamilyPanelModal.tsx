import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, Loader2, Plus, UsersRound } from "lucide-react";
import { useState, type FormEvent } from "react";
import { createFamily } from "../../api/guests";
import type { FamilyGroup } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { formatCount, getErrorMessage } from "../../lib/format";

export interface FamilyPanelModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
  families: FamilyGroup[];
  memberCounts: Record<string, number>;
}

export function FamilyPanelModal({
  open,
  onClose,
  eventId,
  families,
  memberCounts,
}: FamilyPanelModalProps) {
  const { pushToast } = useToast();
  const { invalidateFamilies } = useEventInvalidation();
  const [name, setName] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [serverError, setServerError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (familyName: string) => createFamily(eventId, { name: familyName }),
    onSuccess: async (created) => {
      await invalidateFamilies(eventId);
      setName("");
      setFieldError(null);
      setServerError(null);
      pushToast(`Family "${created.name}" added.`, "success");
    },
    onError: (err) => {
      setServerError(getErrorMessage(err));
    },
  });

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFieldError(null);
    setServerError(null);
    const trimmed = name.trim();
    if (!trimmed) {
      setFieldError("Please enter a family group name.");
      return;
    }
    mutation.mutate(trimmed);
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Family groups"
      subtitle="Create family groups before importing a CSV so guests match automatically by family name."
      size="md"
      footer={
        <Button variant="secondary" onClick={onClose}>
          Done
        </Button>
      }
    >
      <form onSubmit={handleSubmit} className="form-stack" noValidate>
        <div className="field">
          <label htmlFor="new-family-name" className="field__label">
            Add a family group
          </label>
          <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
            <input
              id="new-family-name"
              type="text"
              className={`input-control${fieldError ? " input-control--error" : ""}`}
              style={{ flex: 1, minWidth: "180px" }}
              value={name}
              onChange={(e) => {
                setName(e.target.value);
                if (fieldError) setFieldError(null);
              }}
              placeholder="e.g. Sharma"
              disabled={mutation.isPending}
            />
            <Button type="submit" variant="primary" disabled={mutation.isPending}>
              {mutation.isPending ? (
                <Loader2 size={15} className="icon-spin" aria-hidden="true" />
              ) : (
                <Plus size={15} aria-hidden="true" />
              )}
              <span>Add family</span>
            </Button>
          </div>
          {fieldError ? (
            <p className="field__error" role="alert">
              {fieldError}
            </p>
          ) : null}
        </div>

        {serverError ? (
          <div className="inline-alert inline-alert--danger" role="alert">
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
            <span>{serverError}</span>
          </div>
        ) : null}
      </form>

      <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <span className="fieldset-box__title">Existing families</span>
          <Badge tone="neutral" className="tabular-nums">
            {formatCount(families.length)}
          </Badge>
        </div>

        {families.length === 0 ? (
          <div
            style={{
              padding: "20px 16px",
              borderRadius: "8px",
              border: "1px dashed var(--border)",
              backgroundColor: "var(--surface-subtle)",
              textAlign: "center",
              fontSize: "13px",
              color: "var(--muted)",
            }}
          >
            <UsersRound
              size={20}
              aria-hidden="true"
              style={{ color: "var(--primary)", marginBottom: "6px" }}
            />
            <p>No family groups yet. Add your first family above.</p>
          </div>
        ) : (
          <div className="family-list" role="list">
            {families.map((family) => {
              const count = memberCounts[family.family_group_id] ?? 0;
              return (
                <div key={family.family_group_id} className="family-row" role="listitem">
                  <span className="family-row__name">{family.name}</span>
                  <Badge tone="neutral" className="tabular-nums">
                    {formatCount(count)} {count === 1 ? "guest" : "guests"}
                  </Badge>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <p style={{ fontSize: "12px", color: "var(--muted)" }}>
        Family names are permanent once created. Use clear, unique names for CSV matching.
      </p>
    </Modal>
  );
}
