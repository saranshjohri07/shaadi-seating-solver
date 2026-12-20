import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  Scale,
  ShieldCheck,
  Split,
  Trash2,
  UsersRound,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import { ApiError } from "../../api/client";
import {
  listConstraints,
  replaceConstraints,
  validateEventReadiness,
} from "../../api/constraints";
import { getEvent } from "../../api/events";
import { listFamilies, listGuests } from "../../api/guests";
import {
  ConstraintPriority,
  ConstraintType,
  type Constraint,
  type ConstraintReplaceItem,
  type ReadinessReport,
  type WeddingEvent,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { CardHeader } from "../../components/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/StatePanel";
import { queryKeys } from "../../hooks/queryKeys";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import { formatCount, getErrorMessage } from "../../lib/format";
import { RuleFormModal, type RuleDraftValues } from "./RuleFormModal";

interface StagedRule {
  key: string;
  constraint_id: string | null;
  type: ConstraintType;
  guest_ids: string[];
  priority: ConstraintPriority;
  weight: number;
}

function toStagedRules(constraints: Constraint[]): StagedRule[] {
  return constraints.map((rule) => ({
    key: rule.constraint_id,
    constraint_id: rule.constraint_id,
    type: rule.type,
    guest_ids: [...rule.guest_ids],
    priority: rule.priority,
    weight: rule.weight,
  }));
}

function serializeRulesForDiff(rules: StagedRule[]): string {
  return JSON.stringify(
    rules.map((r) => ({
      id: r.constraint_id,
      type: r.type,
      priority: r.priority,
      weight: r.weight,
      guests: [...r.guest_ids].sort(),
    })),
  );
}

export function RulesPage() {
  const event = useOutletContext<WeddingEvent>();
  const { pushToast } = useToast();
  const { invalidateAfterConstraintsMutation, invalidateAfterEventMetadataChange } =
    useEventInvalidation();
  const newKeyCounter = useRef(1);

  const constraintsQuery = useQuery({
    queryKey: queryKeys.constraints(event.event_id),
    queryFn: ({ signal }) => listConstraints(event.event_id, signal),
  });

  const guestsQuery = useQuery({
    queryKey: queryKeys.guests(event.event_id),
    queryFn: ({ signal }) => listGuests(event.event_id, undefined, signal),
  });

  const familiesQuery = useQuery({
    queryKey: queryKeys.families(event.event_id),
    queryFn: ({ signal }) => listFamilies(event.event_id, signal),
  });

  const [draft, setDraft] = useState<StagedRule[] | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState<StagedRule | null>(null);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<ReadinessReport | null>(null);
  const [validateError, setValidateError] = useState<string | null>(null);

  const serverRules = useMemo(() => constraintsQuery.data ?? [], [constraintsQuery.data]);
  const baseline = useMemo(() => toStagedRules(serverRules), [serverRules]);
  const rules = draft ?? baseline;
  const guests = useMemo(() => guestsQuery.data ?? [], [guestsQuery.data]);
  const families = useMemo(() => familiesQuery.data ?? [], [familiesQuery.data]);

  const guestNameById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const guest of guests) {
      map[guest.guest_id] = guest.name;
    }
    return map;
  }, [guests]);

  const isDirty = useMemo(
    () => draft !== null && serializeRulesForDiff(draft) !== serializeRulesForDiff(baseline),
    [draft, baseline],
  );

  useEffect(() => {
    if (!isDirty) return;
    const handleBeforeUnload = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";
    };
    window.addEventListener("beforeunload", handleBeforeUnload);
    return () => window.removeEventListener("beforeunload", handleBeforeUnload);
  }, [isDirty]);

  const saveMutation = useMutation({
    mutationFn: async (rows: StagedRule[]) => {
      const payload: ConstraintReplaceItem[] = rows.map((row) => {
        const item: ConstraintReplaceItem = {
          type: row.type,
          guest_ids: Array.from(new Set(row.guest_ids)),
          priority: row.priority,
          weight: row.weight,
        };
        // Preserve existing server constraint IDs; omit constraint_id on new rules.
        if (row.constraint_id) {
          item.constraint_id = row.constraint_id;
        }
        return item;
      });
      return replaceConstraints(event.event_id, payload);
    },
    onSuccess: async (saved) => {
      setSaveError(null);
      setDraft(null);
      setReadiness(null);
      setValidateError(null);
      await invalidateAfterConstraintsMutation(event.event_id);
      pushToast(
        `Seating rules saved (${formatCount(saved.length)} ${saved.length === 1 ? "rule" : "rules"}).`,
        "success",
      );
    },
    onError: (err) => {
      setSaveError(getErrorMessage(err));
    },
  });

  const validateMutation = useMutation({
    mutationFn: async () => {
      // Always fetch fresh event version before running version-checked validation.
      const freshEvent = await getEvent(event.event_id);
      return validateEventReadiness(event.event_id, {
        event_version: freshEvent.version,
      });
    },
    onSuccess: async (report) => {
      setReadiness(report);
      setValidateError(null);
      await invalidateAfterEventMetadataChange(event.event_id);
    },
    onError: async (err) => {
      setValidateError(getErrorMessage(err));
      if (err instanceof ApiError && err.isConflict) {
        await invalidateAfterConstraintsMutation(event.event_id);
      }
    },
  });

  const handleOpenAdd = () => {
    setEditingRule(null);
    setModalOpen(true);
  };

  const handleOpenEdit = (rule: StagedRule) => {
    setEditingRule(rule);
    setModalOpen(true);
  };

  const handleSaveRuleFromModal = (values: RuleDraftValues) => {
    setSaveError(null);
    const source = draft ?? baseline;
    if (editingRule) {
      setDraft(
        source.map((item) =>
          item.key === editingRule.key
            ? {
                ...item,
                type: values.type,
                guest_ids: values.guest_ids,
                priority: values.priority,
                weight: values.weight,
              }
            : item,
        ),
      );
    } else {
      const tempKey = `new-rule-${newKeyCounter.current++}`;
      setDraft([
        ...source,
        {
          key: tempKey,
          constraint_id: null,
          type: values.type,
          guest_ids: values.guest_ids,
          priority: values.priority,
          weight: values.weight,
        },
      ]);
    }
  };

  const handleRemoveRule = (key: string) => {
    setSaveError(null);
    const source = draft ?? baseline;
    setDraft(source.filter((item) => item.key !== key));
  };

  const handleDiscard = () => {
    setDraft(null);
    setSaveError(null);
  };

  const isLoading = constraintsQuery.isPending || guestsQuery.isPending;
  const loadError = constraintsQuery.error ?? guestsQuery.error;
  const readinessIsStale = Boolean(readiness && readiness.event_version !== event.version);

  return (
    <div className="panel-enter" style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
      <header className="page-head">
        <div>
          <h1 className="page-title">Seating rules</h1>
          <p className="page-subtitle">
            Define mandatory and preferred together/separate relationships, then verify readiness
            before generating a seating plan.
          </p>
        </div>

        <div className="page-head__actions">
          <Button
            variant="secondary"
            onClick={handleOpenAdd}
            disabled={isLoading || saveMutation.isPending || guests.length < 2}
            title={guests.length < 2 ? "Add at least two guests to create a seating rule." : undefined}
          >
            <Plus size={15} aria-hidden="true" />
            <span>Add rule</span>
          </Button>
          {isDirty ? (
            <Button variant="ghost" onClick={handleDiscard} disabled={saveMutation.isPending}>
              <RotateCcw size={15} aria-hidden="true" />
              <span>Discard</span>
            </Button>
          ) : null}
          <Button
            variant="primary"
            onClick={() => saveMutation.mutate(rules)}
            disabled={!isDirty || saveMutation.isPending || isLoading}
          >
            {saveMutation.isPending ? (
              <Loader2 size={15} className="icon-spin" aria-hidden="true" />
            ) : (
              <Save size={15} aria-hidden="true" />
            )}
            <span>{saveMutation.isPending ? "Saving…" : "Save rules"}</span>
          </Button>
        </div>
      </header>

      {isDirty ? (
        <div className="unsaved-bar" role="status">
          <span className="unsaved-bar__info">
            <AlertTriangle size={15} aria-hidden="true" />
            <span>
              You have unsaved rule changes. Save before running the readiness check.
            </span>
          </span>
          <div className="unsaved-bar__actions">
            <Button variant="ghost" size="sm" onClick={handleDiscard} disabled={saveMutation.isPending}>
              Discard
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => saveMutation.mutate(rules)}
              disabled={saveMutation.isPending}
            >
              Save now
            </Button>
          </div>
        </div>
      ) : null}

      {saveError ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <span>{saveError}</span>
        </div>
      ) : null}

      {isLoading ? (
        <LoadingState label="Loading seating rules…" cards={3} />
      ) : loadError ? (
        <ErrorState
          title="Unable to load seating rules"
          message={getErrorMessage(loadError)}
          onRetry={() => {
            void constraintsQuery.refetch();
            void guestsQuery.refetch();
          }}
          retryLabel="Try again"
        />
      ) : (
        <div className="rules-layout">
          <section aria-label="Configured seating rules" style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
            {rules.length === 0 ? (
              <EmptyState
                icon={<Scale size={22} />}
                title="No seating rules yet"
                message={
                  guests.length < 2
                    ? "Add at least two guests first, then return here to keep loved ones together or separate pairs."
                    : "Create together or separate rules to express mandatory seating constraints and softer preferences."
                }
                action={
                  guests.length >= 2 ? (
                    <Button variant="primary" onClick={handleOpenAdd}>
                      <Plus size={15} aria-hidden="true" />
                      <span>Add first rule</span>
                    </Button>
                  ) : null
                }
              />
            ) : (
              <div className="rule-list">
                {rules.map((rule) => {
                  const isMandatory = rule.priority === ConstraintPriority.MANDATORY;
                  const isTogether = rule.type === ConstraintType.TOGETHER;

                  return (
                    <article
                      key={rule.key}
                      className={`rule-card ${isMandatory ? "rule-card--mandatory" : "rule-card--preferred"}`}
                    >
                      <div className="rule-card__top">
                        <div className="rule-card__badges">
                          <Badge
                            tone={isTogether ? "primary" : "danger"}
                            icon={
                              isTogether ? (
                                <UsersRound size={12} />
                              ) : (
                                <Split size={12} />
                              )
                            }
                          >
                            {isTogether ? "Sit together" : "Keep separate"}
                          </Badge>

                          <Badge tone={isMandatory ? "neutral" : "warning"}>
                            {isMandatory ? "Mandatory" : "Preferred"}
                          </Badge>

                          <Badge tone="neutral" className="tabular-nums">
                            Weight {rule.weight}
                          </Badge>

                          {!rule.constraint_id ? <Badge tone="gold">Unsaved</Badge> : null}
                        </div>

                        <div className="row-actions">
                          <button
                            type="button"
                            className="icon-btn"
                            onClick={() => handleOpenEdit(rule)}
                            aria-label="Edit rule"
                            title="Edit rule"
                            disabled={saveMutation.isPending}
                          >
                            <Pencil size={15} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            className="icon-btn icon-btn--danger"
                            onClick={() => handleRemoveRule(rule.key)}
                            aria-label="Remove rule"
                            title="Remove rule"
                            disabled={saveMutation.isPending}
                          >
                            <Trash2 size={15} aria-hidden="true" />
                          </button>
                        </div>
                      </div>

                      <div className="rule-guests" aria-label="Guests in this rule">
                        {rule.guest_ids.map((guestId) => (
                          <span key={guestId} className="guest-chip">
                            {guestNameById[guestId] ?? guestId}
                          </span>
                        ))}
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </section>

          <aside className="readiness-card" aria-label="Readiness check">
            <CardHeader
              title="Readiness check"
              subtitle={`Current wedding input version: ${event.version}`}
            />
            <div className="readiness-card__body">
              <Button
                variant="primary"
                fullWidth
                onClick={() => validateMutation.mutate()}
                disabled={isDirty || validateMutation.isPending}
              >
                {validateMutation.isPending ? (
                  <Loader2 size={16} className="icon-spin" aria-hidden="true" />
                ) : (
                  <ShieldCheck size={16} aria-hidden="true" />
                )}
                <span>
                  {validateMutation.isPending ? "Checking readiness…" : "Check readiness"}
                </span>
              </Button>

              {isDirty ? (
                <p style={{ fontSize: "12px", color: "var(--warning)" }}>
                  Save your rule changes before running readiness validation.
                </p>
              ) : null}

              {validateError ? (
                <div className="inline-alert inline-alert--danger" role="alert">
                  <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
                  <span>{validateError}</span>
                </div>
              ) : null}

              {readiness ? (
                <div style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                  <div
                    className={`inline-alert ${readiness.ready ? "inline-alert--success" : "inline-alert--danger"}`}
                    role="status"
                  >
                    {readiness.ready ? (
                      <CheckCircle2 size={16} aria-hidden="true" className="inline-alert__icon" />
                    ) : (
                      <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
                    )}
                    <div>
                      <strong>
                        {readiness.ready
                          ? "Passed necessary readiness checks"
                          : "Blockers must be resolved"}
                      </strong>
                      <p className="inline-alert__hint tabular-nums">
                        Checked against version {readiness.event_version}
                        {readinessIsStale ? " (newer version saved — check again)" : ""}
                      </p>
                    </div>
                  </div>

                  {readiness.blockers.length > 0 ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                      <span className="fieldset-box__title" style={{ color: "var(--danger)" }}>
                        Blockers ({readiness.blockers.length})
                      </span>
                      <ul className="readiness-list">
                        {readiness.blockers.map((blocker, idx) => (
                          <li
                            key={`${idx}-${blocker}`}
                            className="readiness-list__item readiness-list__item--blocker"
                          >
                            <AlertTriangle size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: "2px" }} />
                            <span>{blocker}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}

                  {readiness.warnings.length > 0 ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
                      <span className="fieldset-box__title" style={{ color: "var(--warning)" }}>
                        Warnings ({readiness.warnings.length})
                      </span>
                      <ul className="readiness-list">
                        {readiness.warnings.map((warning, idx) => (
                          <li
                            key={`${idx}-${warning}`}
                            className="readiness-list__item readiness-list__item--warning"
                          >
                            <AlertTriangle size={14} aria-hidden="true" style={{ flexShrink: 0, marginTop: "2px" }} />
                            <span>{warning}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              ) : (
                <p style={{ fontSize: "13px", color: "var(--muted)" }}>
                  Run a readiness check to verify capacity, warmth seats, wheelchair spaces, and
                  constraint consistency for the current wedding version.
                </p>
              )}

              <p className="readiness-note">
                <strong>Important:</strong> Passing readiness checks confirms necessary conditions
                only — it does not guarantee the optimization solver will find a feasible seating
                plan. When ready, open the <strong>Seating</strong> workspace to generate a plan.
              </p>
            </div>
          </aside>
        </div>
      )}

      <RuleFormModal
        open={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setEditingRule(null);
        }}
        guests={guests}
        families={families}
        initial={
          editingRule
            ? {
                type: editingRule.type,
                guest_ids: editingRule.guest_ids,
                priority: editingRule.priority,
                weight: editingRule.weight,
              }
            : null
        }
        onSave={handleSaveRuleFromModal}
      />
    </div>
  );
}
