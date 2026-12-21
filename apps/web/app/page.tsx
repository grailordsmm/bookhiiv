"use client";
import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FileText,
  X,
  CloudUpload,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Details, Drop, Supported, Features, Formats } from "./landing";
import { bytes, labels, type Meta } from "./api";
import { useBook, type Workspace } from "./useBook";
import { Challenge } from "./challenge";
import { Result } from "./result";
const steps = [
  "Upload",
  "Analyze",
  "Format",
  "Configure",
  "Convert",
  "Download",
];
const descriptions: Record<string, string> = {
  apply_template:
    "Restyle the book with a reflowable design that adapts to the reader’s screen.",
  preserve_formatting:
    "Retain supported styles and emphasis. Line and page breaks may change.",
  preserve_layout:
    "Keep the page layout. Fixed PDF pages become images without searchable text.",
};
function Next({ w, to }: { w: Workspace; to: number }) {
  return (
    <div className="actions">
      {to > 3 && (
        <Button variant="ghost" onClick={() => w.go(to - 2)}>
          <ArrowLeft />
          Back
        </Button>
      )}
      <Button onClick={() => w.go(to)}>
        Continue
        <ArrowRight />
      </Button>
    </div>
  );
}
function AnalysisStep({ w }: { w: Workspace }) {
  const a = w.info!;
  const counts = a.counts;
  return (
    <>
      <h1 tabIndex={-1}>Your manuscript at a glance</h1>
      <div className="split facts">
        <dl>
          {Object.entries({
            Source: a.format.toUpperCase(),
            Words: counts.words,
            "Chapters or sections": counts.sections,
            Images: counts.images,
            Contents:
              a.toc === "preserve"
                ? "Existing"
                : counts.toc != null
                  ? counts.toc + " entries"
                  : "Automatic",
            Formatting: a.styling || "Unknown",
            Layout: a.modes.includes("preserve_layout")
              ? a.modes.length > 1
                ? "Fixed or reflowable"
                : "Fixed"
              : "Reflowable",
            ...(a.format === "pdf"
              ? { Pages: counts.pages, "OCR pages": a.ocrPages?.length }
              : {}),
          }).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v ?? "Unknown"}</dd>
            </div>
          ))}
        </dl>
        <aside>
          <h3>Recommended</h3>
          <h2>{labels[a.recommendedMode]}</h2>
          <p>{a.reason}</p>
          {a.warnings.length > 0 && (
            <details open>
              <summary>{a.warnings.length} items to review</summary>
              {a.warnings.map((warn, i) => (
                <p key={i}>
                  {warn.sourceRef} {warn.message}
                </p>
              ))}
            </details>
          )}
        </aside>
      </div>
      <Next w={w} to={3} />
    </>
  );
}
function Format({ w }: { w: Workspace }) {
  const a = w.info!,
    s = w.settings!;
  return (
    <>
      <h1 tabIndex={-1}>How would you like your eBook formatted?</h1>
      <div className="choices">
        {Object.entries(labels).map(([id, label]) => {
          const disabled = !a.modes.includes(id);
          return (
            <label key={id} className="choice">
              <input
                type="radio"
                name="mode"
                value={id}
                checked={s.mode === id}
                disabled={disabled}
                onChange={() =>
                  w.change({
                    mode: id,
                    template: s.template || a.template || "classic",
                  })
                }
              />
              <strong>{label}</strong>
              {id === a.recommendedMode && <b>Recommended</b>}
              <p>
                {disabled
                  ? a.format === "epub"
                    ? "Native repair keeps the original layout."
                    : id === "preserve_layout"
                      ? "Available for fixed-layout PDFs."
                      : "No reflowable text is available."
                  : a.format === "epub"
                    ? "Keep the existing package, layout and styles."
                    : descriptions[id]}
              </p>
            </label>
          );
        })}
      </div>
      {s.mode === "apply_template" && (
        <fieldset>
          <legend>Choose a template</legend>
          <div className="choices">
            {a.templates.map((t) => (
              <label className="choice sample" key={t}>
                <input
                  name="template"
                  type="radio"
                  value={t}
                  checked={s.template === t}
                  onChange={() => w.change({ template: t })}
                />
                <strong>{t}</strong>
                <img alt={t + " page sample"} src={"/" + t + ".png"} />
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <div className="actions">
        <Button
          variant="ghost"
          onClick={() => w.go(w.job?.state === "ready" ? 6 : 2)}
        >
          <ArrowLeft />
          Back
        </Button>
        <Button onClick={() => w.go(4)}>
          Continue
          <ArrowRight />
        </Button>
      </div>
    </>
  );
}
function Configure({ w }: { w: Workspace }) {
  const a = w.info!,
    s = w.settings!;
  const [image, setImage] = useState("");
  useEffect(() => {
    if (!w.cover) {
      setImage("");
      return;
    }
    const url = URL.createObjectURL(w.cover);
    setImage(url);
    return () => URL.revokeObjectURL(url);
  }, [w.cover]);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        w.setError("");
        w.go(5);
      }}
    >
      <h1 tabIndex={-1}>Configure your eBook</h1>
      <div className="split config">
        <div>
          <h3>Book details</h3>
          {!s.metadata && <p>Existing EPUB metadata is preserved.</p>}
          {(
            [
              "title",
              "author",
              "language",
              "publisher",
              "isbn",
            ] as (keyof Meta)[]
          ).map((key) => (
            <label key={key}>
              {key === "isbn" ? "ISBN" : key[0].toUpperCase() + key.slice(1)}
              {["isbn", "publisher"].includes(key) && " (optional)"}
              <input
                type="text"
                name={key}
                value={(s.metadata || a.metadata)[key] || ""}
                readOnly={!s.metadata}
                maxLength={key === "language" ? 50 : 300}
                required={!!s.metadata && !["publisher", "isbn"].includes(key)}
                pattern={
                  key === "language"
                    ? "[a-zA-Z]{2,3}(-[a-zA-Z0-9]{1,8})*"
                    : ".*\\S.*"
                }
                placeholder={key === "language" ? "en or en-US" : ""}
                onChange={(e) =>
                  w.change({
                    metadata: { ...s.metadata!, [key]: e.target.value },
                  })
                }
              />
            </label>
          ))}
        </div>
        <div>
          <h3>Output settings</h3>
          <p>
            EPUB ·{" "}
            {a.toc === "auto"
              ? "Automatic table of contents"
              : "Preserve table of contents"}
          </p>
          <label>
            <input
              type="checkbox"
              checked={s.autoRepair}
              onChange={(e) => w.change({ autoRepair: e.target.checked })}
            />{" "}
            Automatically repair safe issues
          </label>
          {a.cover && (
            <>
              <label>
                Cover image (optional)
                <input
                  type="file"
                  accept="image/png,image/jpeg"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f && f.size > 10000000) {
                      w.setError("Choose a cover under 10 MB.");
                      e.target.value = "";
                      return;
                    }
                    w.setCover(f || null);
                    w.setError("");
                  }}
                />
              </label>
              {image && <img className="cover" alt="New cover" src={image} />}
              {(w.cover || s.coverId) && (
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => {
                    w.setCover(null);
                    w.change({ coverId: null });
                    const f = document.querySelector<HTMLInputElement>(
                      ".config input[type=file]",
                    );
                    if (f) f.value = "";
                  }}
                >
                  Remove replacement
                </Button>
              )}
            </>
          )}
          {a.reviewItems.length > 0 && (
            <>
              <h3>Review before converting</h3>
              {a.warnings.map((v, i) => (
                <p key={i} className="note">
                  {v.sourceRef} {v.message}
                </p>
              ))}
            </>
          )}
          {a.reviewItems.map((i) => (
            <label key={i.issueId}>
              <input
                type="checkbox"
                required
                checked={s.decisions.some((d) => d.issueId === i.issueId)}
                onChange={(e) =>
                  w.change({
                    decisions: e.target.checked
                      ? [
                          ...s.decisions,
                          { issueId: i.issueId, optionId: i.options[0] },
                        ]
                      : s.decisions.filter((d) => d.issueId !== i.issueId),
                  })
                }
              />{" "}
              {i.message}
            </label>
          ))}
        </div>
      </div>
      <div className="actions">
        <Button type="button" variant="ghost" onClick={() => w.go(3)}>
          <ArrowLeft />
          Back
        </Button>
        <Button>
          Continue
          <ArrowRight />
        </Button>
      </div>
    </form>
  );
}
function WorkspaceBody({ w }: { w: Workspace }) {
  const { job, step, info, settings: s, active } = w;
  if (!job)
    return (
      <>
        <div className="split upload">
          <div className="chosen">
            <CloudUpload size={70} strokeWidth={1.5} />
            <h1 tabIndex={-1}>Upload your manuscript</h1>
            <p>
              <FileText />
              {w.file?.name}
            </p>
            <small>{bytes(w.file!.size)}</small>
            {w.progress !== null ? (
              <>
                <progress
                  aria-label="Upload progress"
                  max="100"
                  value={w.progress}
                />
                {w.progress}%
              </>
            ) : (
              <Button variant="ghost" onClick={w.reset}>
                <X />
                Remove file
              </Button>
            )}
          </div>
          <Supported file={w.file!} />
        </div>
        <div className="actions">
          {w.caps?.siteKey && (
            <Challenge
              key={w.challenge}
              siteKey={w.caps.siteKey}
              onToken={w.setProof}
            />
          )}
          <Button
            disabled={w.busy || (!!w.caps?.siteKey && !w.proof)}
            onClick={w.start}
          >
            {w.busy ? "Uploading�" : w.error ? "Retry upload" : "Continue"}
            <ArrowRight />
          </Button>
        </div>
      </>
    );
  if (active || job.state === "uploaded")
    return (
      <div className="center">
        <h1 tabIndex={-1}>
          {step === 2 ? "Analyzing your manuscript" : "Converting your eBook"}
        </h1>
        <progress aria-label="Processing" />
        <p role="status">{active || "Starting analysis"}</p>
        {w.offline && <p>Reconnecting to your job…</p>}
        {active && (
          <Button
            disabled={w.busy}
            variant="outline"
            onClick={() => w.control("cancel")}
          >
            Cancel
          </Button>
        )}
      </div>
    );
  if (job.state === "failed" || job.state === "cancelled")
    return (
      <div className="center">
        <h1 tabIndex={-1}>
          {job.error ? "Processing stopped" : "Operation cancelled"}
        </h1>
        <p>
          {job.error
            ? job.error.stage.replaceAll("_", " ") + " · " + job.error.message
            : "Your file is available until the session expires."}
        </p>
        {job.error && !job.error.retryable && (
          <p>
            Use an intact, unlocked file. Complex layouts may need an exported
            EPUB.
          </p>
        )}
        {(job.error?.retryable || job.state === "cancelled") && (
          <Button disabled={w.busy} onClick={() => w.control("retry")}>
            Retry
          </Button>
        )}
      </div>
    );
  if (!info || !s) return <p role="status">Opening session…</p>;
  if (step === 2) return <AnalysisStep w={w} />;
  if (step === 3) return <Format w={w} />;
  if (step === 4) return <Configure w={w} />;
  if (step === 5)
    return (
      <div className="center">
        <h1 tabIndex={-1}>Ready to convert?</h1>
        <h2>{s.metadata?.title || info.metadata.title || "Your manuscript"}</h2>
        <p>
          {s.metadata?.author || info.metadata.author} ·{" "}
          {s.metadata?.language || info.metadata.language}
        </p>
        <p>
          {info.format.toUpperCase()} → EPUB · {labels[s.mode]}{" "}
          {s.mode === "apply_template" && "(" + s.template + ")"}
        </p>
        <p>
          Safe repair {s.autoRepair ? "on" : "off"} ·{" "}
          {info.toc === "auto"
            ? "Automatic contents"
            : "Keep existing contents"}
        </p>
        {job.state === "ready" && (
          <p>The new revision replaces the current download.</p>
        )}
        <div className="actions">
          <Button disabled={w.busy} variant="ghost" onClick={() => w.go(4)}>
            <ArrowLeft />
            Back
          </Button>
          <Button disabled={w.busy} onClick={w.convert}>
            {w.busy ? "Submitting…" : "Convert to EPUB"}
            <ArrowRight />
          </Button>
        </div>
      </div>
    );
  return <Result w={w} />;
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
      <main ref={main}>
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
          <section className="hero">
            <h1 tabIndex={-1}>Convert to eBook</h1>
            <p className="lead">
              Create an EPUB or check and repair an existing one.
            </p>
            {(w.expired || w.error) && (
              <div role="alert" className="error">
                {w.error ||
                  "Your session expired. Select your file to start again."}
                {available ? (
                  <Button
                    variant="ghost"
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
          <section className="panel">
            <div className="mobile-step" aria-hidden="true">
              {steps[w.step - 1]}
              <span>{w.step} of 6</span>
            </div>
            <ol className="steps" aria-label="Conversion steps">
              {steps.map((label, i) => (
                <li
                  key={label}
                  className={i < w.step ? "done" : ""}
                  aria-current={i === w.step - 1 ? "step" : undefined}
                >
                  <span>
                    {i < w.step - 1 ? <Check aria-label="Completed" /> : i + 1}
                  </span>
                  <span className="step-label">{label}</span>
                </li>
              ))}
            </ol>
            <div className="body">
              <div className="sr" aria-live="polite">
                Step {w.step} of 6. {steps[w.step - 1]}
              </div>
              <WorkspaceBody w={w} />
              {w.job && (
                <div className="session">
                  <span>
                    Files expire{" "}
                    {new Date(w.job.expiresAt).toLocaleTimeString([], {
                      hour: "numeric",
                      minute: "2-digit",
                    })}
                  </span>
                  {w.step !== 6 && (
                    <Button variant="ghost" disabled={w.busy} onClick={w.reset}>
                      Start over
                    </Button>
                  )}
                </div>
              )}
            </div>
          </section>
        )}
        {started && w.error && (
          <div role="alert" className="error">
            {w.error}{" "}
            {(!w.caps || w.job) && (
              <Button variant="ghost" onClick={() => location.reload()}>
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
