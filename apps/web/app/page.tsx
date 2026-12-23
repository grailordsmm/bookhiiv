"use client";
import { useEffect, useRef } from "react";
import { Check, X } from "lucide-react";
import { Button } from "../components/ui/button";
import { Details, Drop, Features, Formats } from "./landing";
import { Steps } from "./steps";
import { useBook } from "./useBook";
const steps = [
  "Upload",
  "Analyze",
  "Format",
  "Configure",
  "Convert",
  "Download",
];
// Stays in view, because the control that caused it may be far down the page.
const alert =
  "mx-auto mt-4 flex w-fit max-w-full flex-wrap items-center justify-center gap-2 rounded-lg border border-accent/30 bg-tint px-4 py-2 text-accent-dark";
function Stepper({ step }: { step: number }) {
  return (
    <div className="border-b border-line px-5 py-4 sm:px-6 sm:py-5">
      <div className="mobile-step sm:hidden" aria-hidden="true">
        <div className="flex justify-between font-semibold">
          {steps[step - 1]}
          <span className="font-normal text-soft">{step} of 6</span>
        </div>
        <div className="mt-3 flex gap-1.5">
          {steps.map((label, i) => (
            <span
              key={label}
              className={
                "h-1.5 flex-1 rounded-full " +
                (i < step ? "bg-accent" : "bg-line")
              }
            />
          ))}
        </div>
      </div>
      <ol className="flex max-sm:sr-only" aria-label="Conversion steps">
        {steps.map((label, i) => {
          const current = i === step - 1;
          const done = i < step - 1;
          return (
            <li
              key={label}
              aria-current={current ? "step" : undefined}
              className={
                "relative flex-1 text-center text-[15px] " +
                (current ? "font-semibold" : "text-soft")
              }
            >
              {i > 0 && (
                <span
                  aria-hidden="true"
                  className={
                    "absolute top-[17px] right-[calc(50%+26px)] left-[calc(-50%+26px)] h-0.5 rounded-full " +
                    (i < step ? "bg-accent" : "bg-line")
                  }
                />
              )}
              <span
                className={
                  "mx-auto mb-1.5 grid size-9 place-items-center rounded-full font-semibold " +
                  (current
                    ? "bg-accent text-white"
                    : done
                      ? "bg-tint text-accent-dark"
                      : "bg-wash text-soft")
                }
              >
                {done ? (
                  <Check
                    className="size-5"
                    strokeWidth={2.5}
                    aria-label="Completed"
                  />
                ) : (
                  i + 1
                )}
              </span>
              {label}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
export default function Home() {
  const w = useBook();
  const main = useRef<HTMLElement>(null);
  const started = !!w.file || !!w.job;
  const available = !!(w.caps?.siteKey || w.caps?.browserToken);
  useEffect(() => {
    if (started || w.expired) {
      main.current?.querySelector("h1")?.focus({ preventScroll: true });
      window.scrollTo(0, 0);
    } else if (available) {
      main.current
        ?.querySelector<HTMLButtonElement>(".pick")
        ?.focus({ preventScroll: true });
    }
  }, [
    w.step,
    started,
    w.expired,
    w.info,
    w.job?.state === "cancelled",
    w.job?.state === "failed",
  ]);
  return (
    <div id="top">
      <main
        ref={main}
        className="mx-auto w-full max-w-[1080px] px-4 pb-12 sm:px-6"
      >
        <input
          type="file"
          hidden
          id="browse"
          accept={w.caps?.inputs.map((f) => "." + f).join(",")}
          onChange={(e) => {
            if (e.target.files?.length) w.select(e.target.files);
            e.target.value = "";
          }}
        />
        {!started ? (
          <section className="hero pt-10 text-center sm:pt-16">
            <h1
              tabIndex={-1}
              className="text-3xl sm:text-[42px] sm:leading-[1.2]"
            >
              Convert to eBook
            </h1>
            <p className="mt-2 text-lg text-soft sm:text-xl">
              Turn a manuscript into an EPUB, or repair and restyle one you
              have.
            </p>
            {(w.expired || w.error) && (
              <div role="alert" className={alert}>
                {w.error ||
                  "Your session expired. Select your file to start again."}
                {available ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Dismiss"
                    onClick={() => {
                      w.dismiss();
                      main.current
                        ?.querySelector<HTMLButtonElement>(".pick")
                        ?.focus();
                    }}
                  >
                    <X />
                  </Button>
                ) : (
                  <Button
                    variant="ghost"
                    size="small"
                    disabled={w.busy}
                    onClick={w.retryConnection}
                  >
                    Try again
                  </Button>
                )}
              </div>
            )}
            {w.caps && <Formats staging={!!w.caps.siteKey} />}
            <Drop caps={w.caps} select={w.select} />
          </section>
        ) : (
          <div className="pt-4 sm:pt-12">
            <section className="overflow-hidden rounded-xl border border-line bg-white shadow-panel">
              <Stepper step={w.step} />
              <div className="p-5 sm:p-8 lg:px-12 lg:py-10">
                <div className="sr-only" aria-live="polite">
                  Step {w.step} of 6. {steps[w.step - 1]}
                </div>
                <Steps w={w} />
              </div>
            </section>
            {w.job && (
              <div className="mt-3 flex min-h-11 items-center justify-between px-1 text-sm text-soft">
                <span>
                  Files expire{" "}
                  {new Date(w.job.expiresAt).toLocaleTimeString([], {
                    hour: "numeric",
                    minute: "2-digit",
                  })}
                </span>
                {w.step !== 6 && (
                  <Button
                    variant="ghost"
                    size="small"
                    disabled={w.busy}
                    onClick={w.reset}
                  >
                    Start over
                  </Button>
                )}
              </div>
            )}
          </div>
        )}
        {started && w.error && (
          <div role="alert" className={alert + " sticky bottom-4 shadow-panel"}>
            {w.error}{" "}
            {(!w.caps || w.job) && (
              <Button
                variant="ghost"
                size="small"
                onClick={() => location.reload()}
              >
                Reconnect
              </Button>
            )}
          </div>
        )}
        {!started && w.caps && (
          <>
            <Features />
            <Details caps={w.caps} />
          </>
        )}
      </main>
    </div>
  );
}
