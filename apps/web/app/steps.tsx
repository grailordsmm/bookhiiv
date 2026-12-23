import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FileText,
  ImagePlus,
  Info,
  X,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Field, Input, Select } from "../components/ui/field";
import { Supported } from "./landing";
import {
  bytes,
  keepsPackage,
  labels,
  languageName,
  languages,
  notices,
  reading,
  type Meta,
} from "./api";
import type { Workspace } from "./useBook";
import { Challenge } from "./challenge";
import { Result } from "./result";
const descriptions: Record<string, string> = {
  apply_template:
    "Restyle the book with a reflowable design that adapts to the reader’s screen.",
  preserve_formatting:
    "Keep your headings, spacing and emphasis. Page breaks may shift on different screens.",
  preserve_layout:
    "Keep the page layout. Fixed PDF pages become images without searchable text.",
};
function Languages({ value }: { value: string }) {
  return (
    <>
      {!languages.some(([code]) => code === value) && value && (
        <option value={value}>{value}</option>
      )}
      {languages.map(([code, name]) => (
        <option key={code} value={code}>
          {name}
        </option>
      ))}
    </>
  );
}
export function Heading({
  children,
  lead,
}: {
  children: ReactNode;
  lead?: ReactNode;
}) {
  return (
    <div className="mb-6">
      <h1 tabIndex={-1} className="text-2xl sm:text-[28px]">
        {children}
      </h1>
      {lead && <p className="mt-2 max-w-[65ch] text-soft">{lead}</p>}
    </div>
  );
}
/* The same bar ends every step: Back on the left, the next action on the right. */
function Actions({
  back,
  disabled,
  children,
}: {
  back?: () => void;
  disabled?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
      {back && (
        <Button
          type="button"
          variant="ghost"
          className="-ml-3 sm:-ml-5"
          disabled={disabled}
          onClick={back}
        >
          <ArrowLeft />
          Back
        </Button>
      )}
      <div className="ml-auto flex flex-wrap items-center justify-end gap-3">
        {children}
      </div>
    </div>
  );
}
function Next({ onClick }: { onClick?: () => void }) {
  return (
    <Button onClick={onClick}>
      Continue
      <ArrowRight />
    </Button>
  );
}
function Facts({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="divide-y divide-line">
      {rows.map(([name, value]) => (
        <div key={name} className="grid grid-cols-[7rem_1fr] gap-4 py-3">
          <dt className="text-soft">{name}</dt>
          <dd className="min-w-0 font-medium wrap-anywhere">{value}</dd>
        </div>
      ))}
    </dl>
  );
}
function UploadStep({ w }: { w: Workspace }) {
  const file = w.file!;
  return (
    <>
      <Heading>Upload your manuscript</Heading>
      <div className="grid gap-8 md:grid-cols-[3fr_2fr] md:gap-12">
        <div>
          <div className="flex items-center gap-4 rounded-xl border border-line p-4">
            <span className="grid size-12 shrink-0 place-items-center rounded-lg bg-tint text-accent">
              <FileText aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="font-medium wrap-anywhere">{file.name}</p>
              <p className="text-sm text-soft">{bytes(file.size)}</p>
            </div>
            {w.progress === null && (
              <Button
                variant="ghost"
                size="icon"
                aria-label="Remove file"
                title="Remove file"
                onClick={w.reset}
              >
                <X />
              </Button>
            )}
          </div>
          {w.progress !== null && (
            <div className="mt-4 flex items-center gap-3 text-sm text-soft">
              <progress
                className="flex-1"
                aria-label="Upload progress"
                max="100"
                value={w.progress}
              />
              {w.progress}%
            </div>
          )}
          {/\.pdf$/i.test(file.name) && (
            <div className="mt-6">
              <Field label="Language of the text">
                <Select
                  value={w.language}
                  disabled={w.busy}
                  onChange={(e) => w.setLanguage(e.target.value)}
                >
                  <option value="">Use the PDF’s setting, or English</option>
                  <Languages value={w.language} />
                </Select>
              </Field>
              <p className="mt-2 text-sm text-soft">
                We use it to read scanned pages and rejoin split words.
              </p>
            </div>
          )}
        </div>
        <Supported file={file} />
      </div>
      <Actions>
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
          {w.busy ? "Uploading…" : w.error ? "Retry upload" : "Continue"}
          <ArrowRight />
        </Button>
      </Actions>
    </>
  );
}
function AnalysisStep({ w }: { w: Workspace }) {
  const a = w.info!;
  const { counts, runningMatter: headers } = a;
  const warned = (code: string) => a.warnings.some((i) => i.code === code);
  const notes = notices(a.warnings, [
    "print_margins",
    "saved_toc",
    "running_matter",
  ]);
  const rows: [string, ReactNode][] = [["File", a.format.toUpperCase()]];
  if (counts.words != null)
    rows.push(["Words", counts.words.toLocaleString("en-US")]);
  if (counts.chapters) rows.push(["Chapters", counts.chapters]);
  if (counts.pages) rows.push(["Pages", counts.pages]);
  if (counts.images) rows.push(["Images", counts.images]);
  return (
    <>
      <Heading>Your manuscript at a glance</Heading>
      <div className="facts grid items-start gap-6 md:grid-cols-2 md:gap-12">
        <Facts rows={rows} />
        <aside className="rounded-xl bg-wash p-5 sm:p-6">
          <p className="text-sm font-medium text-accent-dark">Recommended</p>
          <h2 className="mt-1 text-xl">{labels[a.recommendedMode]}</h2>
          <div className="mt-2 space-y-3 text-soft">
            <p>{a.reason}</p>
            {a.format === "doc" && (
              <p>
                We converted your Word file to DOCX automatically. Your original
                file is unchanged.
              </p>
            )}
            {warned("print_margins") && (
              <p>Printed headers and footers won’t appear in the eBook.</p>
            )}
            {warned("saved_toc") && (
              <p>Printed page numbers may change on different screens.</p>
            )}
            {headers && (
              <p>
                We found page headers or page numbers on {headers.pages} pages
                {headers.example ? `, such as “${headers.example}”` : ""}. We’ll
                leave them out of the eBook. You can change this under
                Configure.
              </p>
            )}
          </div>
        </aside>
      </div>
      {notes.length > 0 && (
        <section className="mt-8">
          <h2 className="flex items-center gap-2 text-lg">
            <Info aria-hidden="true" className="size-5 text-soft" />
            Worth checking
          </h2>
          <ul className="mt-3 list-disc space-y-2 pl-5 text-soft">
            {notes.map((note) => (
              <li key={note}>{note}</li>
            ))}
          </ul>
        </section>
      )}
      <Actions>
        <Next onClick={() => w.go(3)} />
      </Actions>
    </>
  );
}
const card =
  "relative block rounded-xl border border-line p-4 transition-colors has-checked:border-accent has-checked:ring-1 has-checked:ring-accent has-disabled:bg-wash not-has-disabled:not-has-checked:hover:border-field has-focus-visible:outline-3 has-focus-visible:outline-offset-3 has-focus-visible:outline-accent-dark";
const radio = "size-[18px] shrink-0 focus-visible:outline-none";
function FormatStep({ w }: { w: Workspace }) {
  const a = w.info!,
    s = w.settings!;
  function describe(id: string) {
    const epub = a.format === "epub";
    if (a.modes.includes(id))
      return epub && id !== "apply_template"
        ? "Check and repair the file. Its layout and styles stay as they are."
        : descriptions[id];
    if (!epub)
      return id === "preserve_layout"
        ? "Available for fixed-layout PDFs."
        : "No reflowable text is available.";
    if (id === "apply_template")
      return "This EPUB has content a template can’t carry over.";
    return id === "preserve_layout"
      ? "Available for fixed-layout EPUBs."
      : "This EPUB has a fixed layout.";
  }
  return (
    <>
      <Heading>How would you like your eBook formatted?</Heading>
      <div className="grid gap-3 md:grid-cols-3 md:gap-4">
        {Object.entries(labels).map(([id, label]) => (
          <label key={id} className={card}>
            <span className="flex items-center gap-2.5 font-semibold">
              <input
                type="radio"
                name="mode"
                className={radio}
                value={id}
                checked={s.mode === id}
                disabled={!a.modes.includes(id)}
                onChange={() =>
                  w.change({
                    mode: id,
                    template: s.template || a.template || "classic",
                  })
                }
              />
              {label}
            </span>
            <span className="mt-2 block text-[15px] text-soft">
              {describe(id)}
            </span>
            {id === a.recommendedMode && (
              <span className="mt-3 inline-block rounded-md bg-tint px-2 py-0.5 text-sm font-medium text-accent-dark">
                Recommended
              </span>
            )}
          </label>
        ))}
      </div>
      {s.mode === "apply_template" && (
        <fieldset className="mt-8">
          <legend className="mb-3 text-lg font-semibold">
            Choose a template
          </legend>
          <div className="grid gap-3 sm:grid-cols-3 sm:gap-4">
            {a.templates.map((t) => (
              <label className={card} key={t}>
                <span className="flex items-center gap-2.5 font-semibold capitalize">
                  <input
                    name="template"
                    type="radio"
                    className={radio}
                    value={t}
                    checked={s.template === t}
                    onChange={() => w.change({ template: t })}
                  />
                  {t}
                </span>
                <img
                  alt={t + " page sample"}
                  src={"/" + t + ".png"}
                  className="mt-3 h-56 w-full rounded-md border border-line bg-white object-cover object-top md:h-72"
                />
              </label>
            ))}
          </div>
        </fieldset>
      )}
      <Actions back={() => w.go(w.job?.state === "ready" ? 6 : 2)}>
        <Next onClick={() => w.go(4)} />
      </Actions>
    </>
  );
}
function Chapters({ w }: { w: Workspace }) {
  const s = w.settings!;
  const rows = w.info!.chapters?.[s.mode] || [];
  if (!rows.length) return null;
  const found = rows.filter((r) => r.detected);
  const kept = found.filter((r) => s.chapters?.[r.id] ?? true).length;
  return (
    <fieldset className="chapters mt-10 min-w-0">
      <legend className="text-lg font-semibold">Chapters</legend>
      {found.length > 0 ? (
        <>
          <p className="mt-1 text-soft">
            Each ticked line starts a new chapter and appears in the table of
            contents. {kept} of {found.length} ticked.
          </p>
          <ul className="mt-4 max-h-80 divide-y divide-line overflow-auto rounded-lg border border-line">
            {found.map((r) => (
              <li key={r.id}>
                <label className="flex min-h-11 items-center gap-3 px-4 py-2.5 hover:bg-wash">
                  <input
                    type="checkbox"
                    className="size-[18px] shrink-0"
                    checked={s.chapters?.[r.id] ?? true}
                    onChange={(e) =>
                      w.change({
                        chapters: { ...s.chapters, [r.id]: e.target.checked },
                      })
                    }
                  />
                  <span className="min-w-0 wrap-anywhere">{r.label}</span>
                </label>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="mt-1 text-soft">We didn’t find any chapter headings.</p>
      )}
    </fieldset>
  );
}
function Cover({ w }: { w: Workspace }) {
  const picker = useRef<HTMLInputElement>(null);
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
  const added = !!w.cover || !!w.settings!.coverId;
  return (
    <div>
      <h2 className="text-lg">
        Cover <span className="font-normal text-soft">(optional)</span>
      </h2>
      <label className="mt-4 flex aspect-[2/3] w-44 flex-col items-center justify-center gap-2 overflow-hidden rounded-lg border-2 border-dashed border-field bg-wash text-center text-sm text-soft transition-colors hover:border-accent has-focus-visible:outline-3 has-focus-visible:outline-offset-3 has-focus-visible:outline-accent-dark">
        <input
          ref={picker}
          type="file"
          className="sr-only"
          aria-label="Cover image"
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
        {image ? (
          <img
            className="size-full object-contain"
            alt="New cover"
            src={image}
          />
        ) : (
          <>
            {added ? (
              <Check aria-hidden="true" className="size-7 text-good" />
            ) : (
              <ImagePlus aria-hidden="true" className="size-7" />
            )}
            <span className="font-medium text-ink">
              {added ? "Cover added" : "Choose a cover"}
            </span>
            <span className="px-4">JPG or PNG, up to 10 MB</span>
          </>
        )}
      </label>
      {added && (
        <Button
          type="button"
          variant="ghost"
          size="small"
          className="mt-2 w-44"
          onClick={() => {
            w.setCover(null);
            w.change({ coverId: null });
            if (picker.current) picker.current.value = "";
          }}
        >
          <X />
          Remove cover
        </Button>
      )}
    </div>
  );
}
function ConfigureStep({ w }: { w: Workspace }) {
  const a = w.info!,
    s = w.settings!;
  const kept = keepsPackage(a, s);
  const meta = kept ? a.metadata : s.metadata || a.metadata;
  const text = (key: keyof Meta, label: string, optional = false) => (
    <Field
      label={label}
      optional={optional}
      className={optional ? "" : "sm:col-span-2"}
    >
      <Input
        name={key}
        value={meta[key] || ""}
        readOnly={kept}
        maxLength={300}
        required={!kept && !optional}
        pattern={".*\\S.*"}
        onChange={(e) =>
          w.change({ metadata: { ...s.metadata!, [key]: e.target.value } })
        }
      />
    </Field>
  );
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        w.setError("");
        w.go(5);
      }}
    >
      <Heading
        lead={
          kept &&
          "Existing EPUB metadata is preserved. Apply a template if you want to edit it."
        }
      >
        Configure your eBook
      </Heading>
      <div
        className={
          a.cover ? "grid gap-10 md:grid-cols-[1fr_auto] md:gap-14" : ""
        }
      >
        <div>
          <h2 className="text-lg">Book details</h2>
          <div className="mt-4 grid gap-5 sm:grid-cols-2">
            {text("title", "Title")}
            {text("author", "Author")}
            {text("publisher", "Publisher", true)}
            {text("isbn", "ISBN", true)}
            <Field label="Language" className="sm:col-span-2">
              <Select
                name="language"
                disabled={kept}
                value={meta.language || ""}
                onChange={(e) =>
                  w.change({
                    metadata: { ...s.metadata!, language: e.target.value },
                  })
                }
              >
                <Languages value={meta.language || ""} />
              </Select>
            </Field>
          </div>
          {a.runningMatter && s.mode !== "preserve_layout" && (
            <label className="mt-5 flex min-h-11 items-center gap-3">
              <input
                type="checkbox"
                className="size-[18px] shrink-0"
                name="removeRunning"
                checked={s.removeRunning ?? true}
                onChange={(e) => w.change({ removeRunning: e.target.checked })}
              />
              Leave out page headers and page numbers
            </label>
          )}
        </div>
        {a.cover && <Cover w={w} />}
      </div>
      <Chapters w={w} />
      <Actions back={() => w.go(3)}>
        <Next />
      </Actions>
    </form>
  );
}
function ConvertStep({ w }: { w: Workspace }) {
  const info = w.info!,
    s = w.settings!;
  const kept = keepsPackage(info, s);
  const meta = (kept ? null : s.metadata) || info.metadata;
  const found = (info.chapters?.[s.mode] || []).filter((r) => r.detected);
  const rows: [string, ReactNode][] = [
    ["Title", meta.title || "Your manuscript"],
    ["Author", meta.author || "Not set"],
    ["Language", languageName(meta.language || "") || "Not set"],
    [
      "Format",
      <>
        {labels[s.mode]}
        {s.mode === "apply_template" && (
          <span className="capitalize"> ({s.template})</span>
        )}
      </>,
    ],
  ];
  if (found.length)
    rows.push([
      "Chapters",
      found.filter((r) => s.chapters?.[r.id] ?? true).length,
    ]);
  return (
    <>
      <Heading
        lead={
          w.job!.state === "ready"
            ? "The new version replaces the current download."
            : "Check the details, then start. You can still change the design afterwards."
        }
      >
        Ready to convert?
      </Heading>
      <div className="max-w-2xl">
        <Facts rows={rows} />
      </div>
      <Actions disabled={w.busy} back={() => w.go(4)}>
        <Button disabled={w.busy} onClick={w.convert}>
          {w.busy ? "Submitting…" : "Convert to EPUB"}
          <ArrowRight />
        </Button>
      </Actions>
    </>
  );
}
function Message({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-lg py-10 text-center text-soft sm:py-16">
      <h1 tabIndex={-1} className="text-2xl text-ink sm:text-[28px]">
        {title}
      </h1>
      {children}
    </div>
  );
}
export function Steps({ w }: { w: Workspace }) {
  const { job, step, info, settings, active } = w;
  if (!job) return <UploadStep w={w} />;
  if (active || job.state === "uploaded")
    return (
      <Message
        title={
          step === 2 ? "Analyzing your manuscript" : "Converting your eBook"
        }
      >
        <progress className="mt-6 w-full max-w-sm" aria-label="Processing" />
        <p role="status" className="mt-3">
          {active || "Starting analysis"}
        </p>
        {w.offline && <p className="mt-2">Reconnecting to your job…</p>}
        {active && (
          <Button
            className="mt-6"
            disabled={w.busy}
            variant="outline"
            onClick={() => w.control("cancel")}
          >
            Cancel
          </Button>
        )}
      </Message>
    );
  if ((job.state === "failed" || job.state === "cancelled") && !w.adjusting)
    return (
      <Message
        title={
          !job.error
            ? "Conversion cancelled"
            : reading.includes(job.error.stage)
              ? "We couldn’t read this file"
              : "We couldn’t finish your eBook"
        }
      >
        <p className="mt-3">
          {job.error
            ? job.error.message
            : "Your file is available until the session expires."}
        </p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          {job.adjustable && (
            <Button disabled={w.busy} onClick={w.adjust}>
              Change settings
            </Button>
          )}
          {(job.error?.retryable || job.state === "cancelled") && (
            <Button disabled={w.busy} onClick={() => w.control("retry")}>
              Retry
            </Button>
          )}
          {job.error && !job.error.retryable && !job.adjustable && (
            <Button disabled={w.busy} onClick={w.reset}>
              Choose another file
            </Button>
          )}
        </div>
      </Message>
    );
  if (!info || !settings)
    return (
      <p role="status" className="py-16 text-center text-soft">
        Opening session…
      </p>
    );
  if (step === 2) return <AnalysisStep w={w} />;
  if (step === 3) return <FormatStep w={w} />;
  if (step === 4) return <ConfigureStep w={w} />;
  if (step === 5) return <ConvertStep w={w} />;
  return <Result w={w} />;
}
