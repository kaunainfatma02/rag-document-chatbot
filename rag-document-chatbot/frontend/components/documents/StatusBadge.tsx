import { CheckCircle2, CircleDashed, Loader2, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import type { DocumentStatus } from "@/types";

const config: Record<DocumentStatus, { label: string; className: string; icon: React.ReactNode }> = {
  uploaded: {
    label: "Uploaded",
    className: "bg-surface-2 text-muted",
    icon: <CircleDashed className="h-3 w-3" />,
  },
  processing: {
    label: "Processing",
    className: "bg-warning-soft text-warning",
    icon: <Loader2 className="h-3 w-3 animate-spin" />,
  },
  indexed: {
    label: "Indexed",
    className: "bg-success-soft text-success",
    icon: <CheckCircle2 className="h-3 w-3" />,
  },
  failed: {
    label: "Failed",
    className: "bg-danger-soft text-danger",
    icon: <XCircle className="h-3 w-3" />,
  },
};

export function StatusBadge({ status, className }: { status: DocumentStatus; className?: string }) {
  const c = config[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11.5px] font-medium",
        c.className,
        className,
      )}
    >
      {c.icon}
      {c.label}
    </span>
  );
}
