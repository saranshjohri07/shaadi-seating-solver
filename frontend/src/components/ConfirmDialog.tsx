import { AlertTriangle, Loader2 } from "lucide-react";
import { Button } from "./Button";
import { Modal } from "./Modal";

export interface ConfirmDialogProps {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  isLoading?: boolean;
  errorMessage?: string | null;
  errorHint?: string | null;
  tone?: "danger" | "primary";
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  isLoading = false,
  errorMessage,
  errorHint,
  tone = "danger",
}: ConfirmDialogProps) {
  return (
    <Modal
      open={open}
      onClose={onClose}
      title={title}
      size="sm"
      dismissible={!isLoading}
      footer={
        <>
          <Button variant="secondary" onClick={onClose} disabled={isLoading}>
            {cancelLabel}
          </Button>
          <Button variant={tone} onClick={onConfirm} disabled={isLoading}>
            {isLoading ? <Loader2 size={15} className="icon-spin" aria-hidden="true" /> : null}
            <span>{isLoading ? "Processing…" : confirmLabel}</span>
          </Button>
        </>
      }
    >
      <div className="confirm-body">
        <p className="confirm-message">{message}</p>
        {errorMessage ? (
          <div className="inline-alert inline-alert--danger" role="alert">
            <AlertTriangle size={16} aria-hidden="true" className="inline-alert__icon" />
            <div>
              <strong>{errorMessage}</strong>
              {errorHint ? <p className="inline-alert__hint">{errorHint}</p> : null}
            </div>
          </div>
        ) : null}
      </div>
    </Modal>
  );
}
