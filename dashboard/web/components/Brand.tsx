import { Sprout } from "lucide-react";
import { cn } from "@/lib/utils";

/** The SmartFlora name with its sprout icon. */
export default function Brand({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-xl font-bold text-primary", className)}>
      <Sprout aria-hidden="true" className="size-6" />
      SmartFlora
    </span>
  );
}
