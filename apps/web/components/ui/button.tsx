import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
const buttonVariants = cva(
  "inline-flex items-center justify-center rounded-lg border text-center font-semibold transition-colors disabled:opacity-50 [&_svg]:size-[1.2em] [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-accent text-white not-disabled:hover:bg-accent-dark not-disabled:active:bg-accent-dark",
        outline:
          "border-line bg-white not-disabled:hover:border-field not-disabled:hover:bg-wash",
        ghost:
          "border-transparent text-soft not-disabled:hover:bg-wash not-disabled:hover:text-ink",
      },
      size: {
        default: "min-h-12 gap-2.5 px-5 py-2.5",
        small: "min-h-11 gap-2 px-3 py-2 text-sm",
        icon: "size-11",
        large: "min-h-14 w-full gap-3 px-6 py-3 text-lg",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);
export function Button({
  asChild = false,
  variant,
  size,
  className,
  ...props
}: ComponentProps<"button"> &
  VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot : "button";
  return (
    <Comp
      data-slot="button"
      className={buttonVariants({ variant, size, className })}
      {...props}
    />
  );
}
