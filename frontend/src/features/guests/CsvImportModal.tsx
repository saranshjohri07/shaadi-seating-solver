import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Upload,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { FamilyGroup } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import {
  buildGuestCsvTemplate,
  GUEST_IMPORT_BATCH_SIZE,
  parseGuestCsvFile,
  triggerTextDownload,
  type GuestCsvParseResult,
} from "../../lib/csv";
import { formatCount, getErrorMessage } from "../../lib/format";
import {
  runGuestCsvImport,
  type GuestImportProgress,
  type GuestImportRunResult,
} from "./csvImportRunner";

export interface CsvImportModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
  families: FamilyGroup[];
}

export function CsvImportModal({ open, onClose, eventId, families }: CsvImportModalProps) {
  const { pushToast } = useToast();
  const { invalidateAfterGuestMutation } = useEventInvalidation();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [parsed, setParsed] = useState<GuestCsvParseResult | null>(null);
  const [isParsing, setIsParsing] = useState(false);
  const [parseError, setParseError] = useState<string | null>(null);
  const [isImporting, setIsImporting] = useState(false);
  const [progress, setProgress] = useState<GuestImportProgress | null>(null);
  const [rateLimitNotice, setRateLimitNotice] = useState<string | null>(null);
  const [importSummary, setImportSummary] = useState<GuestImportRunResult | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  useEffect(() => {
    if (!selectedFile) return;

    let cancelled = false;
    parseGuestCsvFile(selectedFile, families)
      .then((result) => {
        if (cancelled) return;
        setParsed(result);
        setParseError(null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setParsed(null);
        setParseError(getErrorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setIsParsing(false);
      });

    return () => {
      cancelled = true;
    };
  }, [selectedFile, families]);

  const resetState = () => {
    setSelectedFile(null);
    setDragging(false);
    setParsed(null);
    setIsParsing(false);
    setParseError(null);
    setIsImporting(false);
    setProgress(null);
    setRateLimitNotice(null);
    setImportSummary(null);
    setImportError(null);
    if (inputRef.current) inputRef.current.value = "";
  };

  const handleClose = () => {
    if (isImporting) return;
    resetState();
    onClose();
  };

  const acceptFile = (file: File | null | undefined) => {
    if (!file || isImporting) return;
    setImportSummary(null);
    setImportError(null);
    setProgress(null);
    setRateLimitNotice(null);
    setParseError(null);
    setParsed(null);
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setIsParsing(false);
      setSelectedFile(null);
      setParseError("Please choose a .csv file.");
      return;
    }
    setIsParsing(true);
    setSelectedFile(file);
  };

  const handleRemoveFile = () => {
    if (isImporting) return;
    setSelectedFile(null);
    setParsed(null);
    setParseError(null);
    setImportSummary(null);
    setImportError(null);
    setProgress(null);
    setRateLimitNotice(null);
    if (inputRef.current) inputRef.current.value = "";
  };

  const handleDownloadTemplate = () => {
    triggerTextDownload(buildGuestCsvTemplate(), "guest-import-template.csv");
  };

  const validRows = parsed?.validRows ?? [];
  const hasFileErrors = Boolean(parsed && parsed.fileErrors.length > 0);
  const canImport =
    Boolean(selectedFile) &&
    Boolean(parsed) &&
    !hasFileErrors &&
    validRows.length > 0 &&
    !isParsing &&
    !isImporting &&
    !importSummary &&
    !parseError;

  const handleUpload = async () => {
    if (!parsed || !canImport || isImporting) return;
    const rowsToImport = parsed.validRows;
    if (rowsToImport.length === 0) return;

    setIsImporting(true);
    setImportError(null);
    setImportSummary(null);
    setRateLimitNotice(null);
    setProgress({
      completedBatches: 0,
      totalBatches: Math.ceil(rowsToImport.length / GUEST_IMPORT_BATCH_SIZE),
      importedCount: 0,
      failedCount: 0,
      rateLimitRetries: 0,
    });

    try {
      const summary = await runGuestCsvImport({
        eventId,
        validRows: rowsToImport,
        totalCount: parsed.totalDataRows,
        onProgress: (nextProgress) => setProgress(nextProgress),
        onRateLimitRetry: (attempt, waitMs) => {
          setRateLimitNotice(
            `Rate limited (429). Retry ${attempt} in ${(waitMs / 1000).toFixed(1)}s…`,
          );
        },
      });
      setImportSummary(summary);

      if (summary.importedCount > 0) {
        // Invalidates all guest-list query keys so the table refetches immediately.
        await invalidateAfterGuestMutation(eventId);
      }

      const counts = `${formatCount(summary.importedCount)} imported, ${formatCount(summary.skippedCount)} skipped, ${formatCount(summary.failedCount)} failed`;
      if (summary.importedCount > 0 && summary.skippedCount === 0 && summary.failedCount === 0) {
        pushToast(`CSV import complete: ${counts}.`, "success");
      } else if (summary.importedCount > 0) {
        pushToast(`CSV import complete: ${counts}.`, "warning");
      } else {
        pushToast(`CSV import finished: ${counts}.`, "danger");
      }
    } catch (error) {
      const message = getErrorMessage(error);
      setImportError(message);
      pushToast(`CSV import failed: ${message}`, "danger");
    } finally {
      setIsImporting(false);
      setRateLimitNotice(null);
    }
  };

  const summaryTone = importSummary
    ? importSummary.importedCount > 0 &&
      importSummary.skippedCount === 0 &&
      importSummary.failedCount === 0
      ? "inline-alert--success"
      : importSummary.importedCount > 0
        ? "inline-alert--info"
        : "inline-alert--danger"
    : "inline-alert--info";

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title="Import guests from CSV"
      subtitle="Headers are trimmed and case-insensitive. We preview every row in your browser, then import only valid rows in small paced batches."
      size="lg"
      dismissible={!isImporting}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={isImporting}>
            {importSummary ? "Done" : "Cancel"}
          </Button>
          {importSummary ? null : (
            <Button variant="primary" onClick={() => void handleUpload()} disabled={!canImport}>
              {isImporting ? (
                <Loader2 size={15} className="icon-spin" aria-hidden="true" />
              ) : (
                <Upload size={15} aria-hidden="true" />
              )}
              <span>
                {isImporting
                  ? "Importing…"
                  : validRows.length > 0
                    ? `Import ${formatCount(validRows.length)} valid ${validRows.length === 1 ? "row" : "rows"}`
                    : "Import valid rows"}
              </span>
            </Button>
          )}
        </>
      }
    >
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "12px",
          flexWrap: "wrap",
          padding: "12px 14px",
          borderRadius: "8px",
          backgroundColor: "var(--surface-subtle)",
          border: "1px solid var(--border)",
        }}
      >
        <div>
          <p style={{ fontSize: "13px", fontWeight: 600, color: "var(--text)" }}>
            Start with the exact template
          </p>
          <p style={{ fontSize: "12px", color: "var(--muted)" }}>
            Create matching family groups first so guests link automatically.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={handleDownloadTemplate}>
          <Download size={14} aria-hidden="true" />
          <span>Download CSV template</span>
        </Button>
      </div>

      <div
        className={`dropzone${dragging ? " dropzone--active" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!isImporting) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          acceptFile(e.dataTransfer.files?.[0]);
        }}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          id="guest-csv-file"
          onChange={(e) => {
            acceptFile(e.target.files?.[0]);
            e.target.value = "";
          }}
          disabled={isImporting}
        />

        <span className="phase-card__icon" aria-hidden="true">
          <FileSpreadsheet size={20} />
        </span>

        <p className="dropzone__title">
          {isParsing
            ? "Parsing CSV…"
            : selectedFile
              ? "Ready to review"
              : "Choose a CSV file or drop it here"}
        </p>
        <p className="dropzone__hint">
          UTF-8 .csv with headers name, family_group, rsvp_status, warm_seating, wheelchair_access,
          preferred_zone
        </p>

        {selectedFile ? (
          <div className="file-chip">
            <span style={{ display: "inline-flex", alignItems: "center", gap: "8px", minWidth: 0 }}>
              <FileSpreadsheet size={16} aria-hidden="true" style={{ color: "var(--primary)" }} />
              <strong style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {selectedFile.name}
              </strong>
              <span style={{ color: "var(--muted)", whiteSpace: "nowrap" }} className="tabular-nums">
                ({Math.max(1, Math.round(selectedFile.size / 1024))} KB)
              </span>
            </span>
            <button
              type="button"
              className="icon-btn"
              onClick={handleRemoveFile}
              aria-label="Remove selected file"
              disabled={isImporting}
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => inputRef.current?.click()}
            disabled={isImporting}
          >
            <Upload size={14} aria-hidden="true" />
            <span>Browse CSV</span>
          </Button>
        )}
      </div>

      {parseError ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <div>
            <strong>{parseError}</strong>
          </div>
        </div>
      ) : null}

      {parsed && parsed.fileErrors.length > 0 ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <div style={{ width: "100%", minWidth: 0 }}>
            <strong>Could not use this CSV — fix these issues and re-upload.</strong>
            <ul className="csv-error-list">
              {parsed.fileErrors.map((item, index) => (
                <li key={`${item.label}-${index}`} className="csv-error-item">
                  <strong>{item.label}:</strong>
                  <span>{item.message}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      ) : null}

      {isImporting && progress ? (
        <div className="inline-alert inline-alert--info" role="status">
          <Loader2 size={16} aria-hidden="true" className="inline-alert__icon icon-spin" />
          <div>
            <strong>Importing valid rows…</strong>
            <p className="inline-alert__hint tabular-nums">
              Batch {Math.min(progress.completedBatches + 1, progress.totalBatches)} of{" "}
              {progress.totalBatches} • {formatCount(progress.importedCount)} imported •{" "}
              {formatCount(progress.failedCount)} failed
            </p>
            {rateLimitNotice ? <p className="inline-alert__hint">{rateLimitNotice}</p> : null}
          </div>
        </div>
      ) : null}

      {importError ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <div>
            <strong>Import failed: {importError}</strong>
          </div>
        </div>
      ) : null}

      {importSummary ? (
        <div className={`inline-alert ${summaryTone}`} role="status">
          {importSummary.importedCount > 0 ? (
            <CheckCircle2 size={16} aria-hidden="true" className="inline-alert__icon" />
          ) : (
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          )}
          <div style={{ width: "100%", minWidth: 0 }}>
            <strong>
              Import complete: {formatCount(importSummary.importedCount)} imported,{" "}
              {formatCount(importSummary.skippedCount)} skipped,{" "}
              {formatCount(importSummary.failedCount)} failed.
            </strong>
            <p className="inline-alert__hint tabular-nums">
              {formatCount(importSummary.totalCount)} total rows
              {importSummary.eventVersion !== null
                ? ` • Wedding input updated to version ${importSummary.eventVersion}`
                : ""}
              {importSummary.rateLimitRetries > 0
                ? ` • ${formatCount(importSummary.rateLimitRetries)} rate-limit ${importSummary.rateLimitRetries === 1 ? "retry" : "retries"}`
                : ""}
            </p>
            {importSummary.failures.length > 0 ? (
              <ul className="csv-error-list">
                {importSummary.failures.map((failure, index) => (
                  <li key={`${failure.rowNumbers.join("-")}-${index}`} className="csv-error-item">
                    <strong>
                      {failure.rowNumbers.length === 1
                        ? `Row ${failure.rowNumbers[0]}`
                        : `Rows ${failure.rowNumbers.join(", ")}`}
                      :
                    </strong>
                    <span>{failure.message}</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
      ) : null}

      {isParsing ? (
        <div className="inline-alert inline-alert--info" role="status">
          <Loader2 size={16} aria-hidden="true" className="inline-alert__icon icon-spin" />
          <div>
            <strong>Parsing file in your browser…</strong>
          </div>
        </div>
      ) : null}

      {parsed && parsed.fileErrors.length === 0 ? (
        <section className="csv-preview" aria-label="CSV preview">
          <div className="csv-preview__head">
            <div>
              <strong style={{ fontSize: "13px", color: "var(--text)" }}>Preview</strong>
              <p className="inline-alert__hint" style={{ marginTop: "2px" }}>
                <span className="tabular-nums">{formatCount(parsed.totalDataRows)}</span> rows •{" "}
                <span className="tabular-nums">{formatCount(parsed.validRows.length)}</span> ready •{" "}
                <span className="tabular-nums">{formatCount(parsed.invalidRows.length)}</span> with
                errors
              </p>
            </div>
            <Badge tone={parsed.invalidRows.length > 0 ? "warning" : "success"}>
              {parsed.invalidRows.length > 0
                ? `${formatCount(parsed.invalidRows.length)} skipped`
                : "All rows valid"}
            </Badge>
          </div>
          <div className="csv-preview__scroll">
            <table className="csv-preview-table">
              <thead>
                <tr>
                  <th>Row</th>
                  <th>Name</th>
                  <th>Family</th>
                  <th>RSVP</th>
                  <th>Needs</th>
                  <th>Zone</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {parsed.rows.map((row) => (
                  <tr
                    key={row.rowNumber}
                    className={row.valid ? undefined : "csv-preview-table__row--error"}
                  >
                    <td className="tabular-nums">{row.rowNumber}</td>
                    <td>
                      {row.name || <span className="csv-preview-empty">(blank)</span>}
                    </td>
                    <td>{row.familyGroupName || "—"}</td>
                    <td>{row.rsvpStatus}</td>
                    <td>
                      {[
                        row.warmSeating === "required" ? "Warm" : null,
                        row.wheelchairAccess ? "Wheelchair" : null,
                      ]
                        .filter(Boolean)
                        .join(", ") || "—"}
                    </td>
                    <td>{row.preferredZone ?? "—"}</td>
                    <td>
                      {row.valid ? (
                        <Badge tone="success">Ready</Badge>
                      ) : (
                        <div className="csv-preview-errors">
                          {row.errors.map((error, index) => (
                            <span key={`${error.field}-${index}`}>
                              <strong>{error.field}:</strong> {error.message}
                            </span>
                          ))}
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}

      <details style={{ fontSize: "13px" }}>
        <summary style={{ cursor: "pointer", fontWeight: 600, color: "var(--muted)" }}>
          Column format reference
        </summary>
        <div className="table-scroll" style={{ marginTop: "10px" }}>
          <table className="csv-spec-table">
            <thead>
              <tr>
                <th>Column</th>
                <th>Accepted values</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td><code>name</code></td>
                <td>Required guest name</td>
              </tr>
              <tr>
                <td><code>family_group</code></td>
                <td>Optional existing family name (exact match)</td>
              </tr>
              <tr>
                <td><code>rsvp_status</code></td>
                <td><code>confirmed</code>, <code>pending</code>, or <code>declined</code> (blank defaults to pending)</td>
              </tr>
              <tr>
                <td><code>warm_seating</code></td>
                <td><code>required</code> or <code>none</code> (blank defaults to none)</td>
              </tr>
              <tr>
                <td><code>wheelchair_access</code></td>
                <td><code>true</code> / <code>false</code> (also <code>1</code>/<code>0</code>, <code>yes</code>/<code>no</code>, <code>y</code>/<code>n</code>)</td>
              </tr>
              <tr>
                <td><code>preferred_zone</code></td>
                <td><code>warm</code>, <code>normal</code>, <code>draught</code>, or blank</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </Modal>
  );
}
