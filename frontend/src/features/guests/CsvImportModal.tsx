import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Loader2,
  Upload,
  X,
} from "lucide-react";
import { useRef, useState } from "react";
import { importGuestsCsv } from "../../api/guests";
import type { GuestImportResult } from "../../api/types";
import { Button } from "../../components/Button";
import { Modal } from "../../components/Modal";
import { useEventInvalidation } from "../../hooks/useEventInvalidation";
import { useToast } from "../../hooks/useToast";
import {
  buildGuestCsvTemplate,
  parseCsvErrorDetail,
  triggerTextDownload,
  type ParsedCsvErrorItem,
} from "../../lib/csv";
import { formatCount, getErrorMessage } from "../../lib/format";

export interface CsvImportModalProps {
  open: boolean;
  onClose: () => void;
  eventId: string;
}

export function CsvImportModal({ open, onClose, eventId }: CsvImportModalProps) {
  const { pushToast } = useToast();
  const { invalidateAfterGuestMutation } = useEventInvalidation();
  const inputRef = useRef<HTMLInputElement | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [result, setResult] = useState<GuestImportResult | null>(null);
  const [errorSummary, setErrorSummary] = useState<string | null>(null);
  const [errorItems, setErrorItems] = useState<ParsedCsvErrorItem[]>([]);

  const mutation = useMutation({
    mutationFn: (file: File) => importGuestsCsv(eventId, file),
    onSuccess: async (data) => {
      setResult(data);
      setErrorSummary(null);
      setErrorItems([]);
      setSelectedFile(null);
      if (inputRef.current) inputRef.current.value = "";
      await invalidateAfterGuestMutation(eventId);
      pushToast(
        `Imported ${formatCount(data.imported_count)} ${data.imported_count === 1 ? "guest" : "guests"}.`,
        "success",
      );
    },
    onError: (err) => {
      setResult(null);
      const parsed = parseCsvErrorDetail(getErrorMessage(err));
      setErrorSummary(parsed.summary);
      setErrorItems(parsed.items);
    },
  });

  const handleClose = () => {
    if (mutation.isPending) return;
    setSelectedFile(null);
    setResult(null);
    setErrorSummary(null);
    setErrorItems([]);
    setDragging(false);
    if (inputRef.current) inputRef.current.value = "";
    onClose();
  };

  const acceptFile = (file: File | null | undefined) => {
    if (!file) return;
    setResult(null);
    setErrorSummary(null);
    setErrorItems([]);
    setSelectedFile(file);
  };

  const handleDownloadTemplate = () => {
    triggerTextDownload(buildGuestCsvTemplate(), "guest-import-template.csv");
  };

  const handleUpload = () => {
    if (!selectedFile) return;
    setErrorSummary(null);
    setErrorItems([]);
    mutation.mutate(selectedFile);
  };

  return (
    <Modal
      open={open}
      onClose={handleClose}
      title="Import guests from CSV"
      subtitle="Upload a UTF-8 CSV with the exact six columns. Validation is all-or-nothing — no partial imports."
      size="lg"
      dismissible={!mutation.isPending}
      footer={
        <>
          <Button variant="secondary" onClick={handleClose} disabled={mutation.isPending}>
            {result ? "Done" : "Cancel"}
          </Button>
          <Button
            variant="primary"
            onClick={handleUpload}
            disabled={!selectedFile || mutation.isPending}
          >
            {mutation.isPending ? (
              <Loader2 size={15} className="icon-spin" aria-hidden="true" />
            ) : (
              <Upload size={15} aria-hidden="true" />
            )}
            <span>{mutation.isPending ? "Importing…" : "Import guests"}</span>
          </Button>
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
          <span>Download template</span>
        </Button>
      </div>

      <div
        className={`dropzone${dragging ? " dropzone--active" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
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
          onChange={(e) => acceptFile(e.target.files?.[0])}
          disabled={mutation.isPending}
        />

        <span className="phase-card__icon" aria-hidden="true">
          <FileSpreadsheet size={20} />
        </span>

        <p className="dropzone__title">
          {selectedFile ? "Ready to import" : "Choose a CSV file or drop it here"}
        </p>
        <p className="dropzone__hint">UTF-8 encoded .csv files with the six required headers</p>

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
              onClick={() => {
                setSelectedFile(null);
                if (inputRef.current) inputRef.current.value = "";
              }}
              aria-label="Remove selected file"
              disabled={mutation.isPending}
            >
              <X size={15} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <Button
            variant="secondary"
            size="sm"
            onClick={() => inputRef.current?.click()}
            disabled={mutation.isPending}
          >
            <Upload size={14} aria-hidden="true" />
            <span>Browse CSV</span>
          </Button>
        )}
      </div>

      {result ? (
        <div className="inline-alert inline-alert--success" role="status">
          <CheckCircle2 size={16} aria-hidden="true" className="inline-alert__icon" />
          <div>
            <strong>
              Successfully imported {formatCount(result.imported_count)}{" "}
              {result.imported_count === 1 ? "guest" : "guests"}.
            </strong>
            <p className="inline-alert__hint tabular-nums">
              Wedding input updated to version {result.event_version}.
            </p>
          </div>
        </div>
      ) : null}

      {errorSummary ? (
        <div className="inline-alert inline-alert--danger" role="alert">
          <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
          <div style={{ width: "100%", minWidth: 0 }}>
            <strong>{errorSummary}</strong>
            {errorItems.length > 0 ? (
              <ul className="csv-error-list">
                {errorItems.map((item, index) => (
                  <li key={`${item.label}-${index}`} className="csv-error-item">
                    <strong>{item.label}:</strong>
                    <span>{item.message}</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        </div>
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
                <td><code>confirmed</code>, <code>pending</code>, or <code>declined</code></td>
              </tr>
              <tr>
                <td><code>warm_seating</code></td>
                <td><code>required</code> or <code>none</code></td>
              </tr>
              <tr>
                <td><code>wheelchair_access</code></td>
                <td><code>true</code> / <code>false</code> (also <code>yes</code> / <code>no</code>)</td>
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
