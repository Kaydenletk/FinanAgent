import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";

export function Section({
  icon: Icon,
  title,
  count,
  children,
}: {
  icon: LucideIcon;
  title: string;
  count?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="fa-section">
      <div className="fa-section-head">
        <Icon size={14} className="text-muted" aria-hidden="true" />
        <span className="title">{title}</span>
        {count !== undefined && <span className="count">{count}</span>}
      </div>
      <div className="fa-section-body">{children}</div>
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="fa-empty">{children}</div>;
}
