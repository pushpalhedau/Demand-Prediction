import { cn } from "@/lib/utils";

/** The small "Pro" mark: beside a module that belongs to the Pro plan, and beside the logo of a Pro account. */
export function ProBadge({ className, label = "Pro" }: { className?: string; label?: string }) {
  return (
    <span className={cn("brand-gradient inline-flex shrink-0 items-center rounded-full px-1.5 py-px text-[9px] leading-none font-bold tracking-[0.06em] text-white uppercase", className)}>
      {label}
    </span>
  );
}
