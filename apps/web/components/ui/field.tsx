import type { ComponentProps, ReactNode } from "react";
import { ChevronDown } from "lucide-react";

const control =
  "block min-h-12 w-full rounded-lg border border-field bg-white px-3.5 py-2.5 font-normal text-ink disabled:border-line disabled:bg-wash disabled:opacity-100";

export function Field({
  label,
  optional = false,
  className = "",
  children,
}: {
  label: string;
  optional?: boolean;
  className?: string;
  children: ReactNode;
}) {
  return (
    <label className={"block text-[15px] font-medium " + className}>
      <span className="mb-1.5 block">
        {label}
        {optional && <span className="font-normal text-soft"> (optional)</span>}
      </span>
      {children}
    </label>
  );
}
export function Input(props: ComponentProps<"input">) {
  return (
    <input
      type="text"
      className={control + " read-only:border-line read-only:bg-wash"}
      {...props}
    />
  );
}
export function Select({ children, ...props }: ComponentProps<"select">) {
  return (
    <span className="relative block">
      <select
        className={control + " appearance-none truncate pr-11"}
        {...props}
      >
        {children}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-3.5 size-5 -translate-y-1/2 text-soft"
      />
    </span>
  );
}
