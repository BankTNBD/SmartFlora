import type { ReactNode } from "react";

/** A page section with the small green marker before its heading (docs/design/DESIGN.md §3). */
export default function Section({ id, title, children }: { id?: string; title?: string; children: ReactNode }) {
  return (
    <section id={id} className="mt-9">
      {title && (
        <h2 className="mb-3.5 flex items-center gap-2.5 text-[1.4rem] font-bold">
          <span aria-hidden="true" className="size-2.5 rounded-sm bg-primary" />
          {title}
        </h2>
      )}
      {children}
    </section>
  );
}
