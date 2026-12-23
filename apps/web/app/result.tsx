import { useEffect, useState, useRef } from "react";
import {
  Download,
  Layers,
  Trash2,
  RotateCw,
  CircleCheck,
  ChevronLeft,
  ChevronRight,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { Select } from "../components/ui/field";
import { bytes, keepsPackage, notices, type Job } from "./api";
import type { Workspace } from "./useBook";

function Reader({ job, fixed }: { job: Job; fixed: boolean }) {
  const [labels, setLabels] = useState<string[]>([]),
    [index, setIndex] = useState(0),
    [place, setPlace] = useState({ page: 0, pages: 0 }),
    [error, setError] = useState(""),
    [ready, setReady] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const path = "preview/" + job.id + "?revision=" + job.revision;
  useEffect(() => {
    if (!ready) return;
    function message(e: MessageEvent) {
      if (e.source === frame.current?.contentWindow) {
        if (e.data.labels) setLabels(e.data.labels);
        if (e.data.pages) {
          setIndex(e.data.index);
          setPlace({ page: e.data.page, pages: e.data.pages });
        }
        if (e.data.failed)
          setError("Preview unavailable. Your EPUB is ready to download.");
      }
    }
    window.addEventListener("message", message);
    const abort = new AbortController();
    fetch("/api/" + path, { signal: abort.signal })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.text();
      })
      .then((html) => frame.current?.contentWindow?.postMessage({ html }, "*"))
      .catch(() => {
        if (!abort.signal.aborted)
          setError("Preview unavailable. Refresh the session.");
      });
    return () => {
      abort.abort();
      window.removeEventListener("message", message);
    };
  }, [ready, path]);
  const send = (message: object) =>
    frame.current?.contentWindow?.postMessage(message, "*");
  const last = index === labels.length - 1 && place.page === place.pages - 1;
  return (
    <div className="reader min-w-0">
      <Select
        aria-label="Table of contents"
        value={index}
        onChange={(e) => {
          const i = Number(e.target.value);
          setIndex(i);
          send({ index: i });
        }}
      >
        {labels.map((label, i) => (
          <option key={i} value={i}>
            {label}
          </option>
        ))}
      </Select>
      {error && (
        <p
          role="alert"
          className="mt-3 rounded-lg bg-tint p-3 text-accent-dark"
        >
          {error}
        </p>
      )}
      <iframe
        title="eBook preview"
        ref={frame}
        onLoad={() => setReady(true)}
        sandbox="allow-scripts"
        src="/reader.html"
        className="mt-3 block aspect-3/4 max-h-[75dvh] min-h-[340px] w-full rounded-lg border border-line bg-white"
      />
      <div className="pager mt-3 flex items-center justify-between text-[15px] text-soft">
        <Button
          variant="outline"
          size="icon"
          aria-label="Previous page"
          disabled={!place.pages || (!index && !place.page)}
          onClick={() => send({ turn: -1 })}
        >
          <ChevronLeft />
        </Button>
        <span role="status">
          {place.pages > 0 &&
            (fixed
              ? `Page ${index + 1} of ${labels.length}`
              : `Page ${place.page + 1} of ${place.pages} in this section`)}
        </span>
        <Button
          variant="outline"
          size="icon"
          aria-label="Next page"
          disabled={!place.pages || last}
          onClick={() => send({ turn: 1 })}
        >
          <ChevronRight />
        </Button>
      </div>
    </div>
  );
}
export function Result({ w }: { w: Workspace }) {
  const { job, info, report } = w;
  if (!job || !info) return null;
  const kept = !w.settings || keepsPackage(info, w.settings);
  const title =
    (kept ? null : w.settings?.metadata?.title) || info.metadata.title;
  const issues = report?.checks.at(-1)?.messages || [];
  const size = job.artifacts.find((a) => a.kind === "epub")?.sizeBytes || 0;
  const parts =
    report?.sections ?? report?.pages ?? info.counts.sections ?? "Unknown";
  const images =
    report?.assets ?? report?.pages ?? info.counts.images ?? "Unknown";
  const first = report?.checks[0].messages.length || 0;
  const repairs = report?.repairs.length || 0;
  const notes = Array.from(
    new Set([
      ...issues.map((i) => i.message || i.ID),
      ...notices(job.warnings),
    ]),
  );
  return (
    <div className="grid gap-10 md:grid-cols-[2fr_3fr] md:gap-12">
      <div className="min-w-0">
        <h1
          tabIndex={-1}
          className="flex items-center gap-2.5 text-2xl sm:text-[28px]"
        >
          <CircleCheck
            aria-hidden="true"
            className="size-8 shrink-0 text-good"
          />
          Your eBook is ready
        </h1>
        <h2 className="mt-4 text-lg wrap-anywhere">{title || "Your book"}</h2>
        <div className="mt-1 space-y-1 text-soft">
          <p>
            {report?.epubcheck === "passed"
              ? "EPUBCheck passed"
              : "Checked EPUB"}{" "}
            · {bytes(size)}
          </p>
          <p>
            {parts} {report?.pages ? "pages" : "sections"} · {images} images
          </p>
          {first + repairs + issues.length > 0 && (
            <p>
              {first} initial findings · {repairs} repairs · {issues.length}{" "}
              remaining
            </p>
          )}
        </div>
        <Button
          size="large"
          className="mt-6"
          disabled={w.busy}
          onClick={() => w.download()}
        >
          <Download />
          Download EPUB
        </Button>
        <Button
          variant="outline"
          className="mt-3 w-full"
          onClick={() => w.go(3)}
        >
          <Layers />
          Adjust formatting
        </Button>
        <div className="mt-3 flex flex-wrap justify-between gap-1">
          <Button
            variant="ghost"
            size="small"
            onClick={() => {
              if (confirm("Delete this session and start another book?"))
                w.reset();
            }}
          >
            <RotateCw />
            Convert another
          </Button>
          <Button
            variant="ghost"
            size="small"
            onClick={() => {
              if (confirm("Delete this book and all its files?")) w.reset();
            }}
          >
            <Trash2 />
            Delete files
          </Button>
        </div>
        {notes.length > 0 && (
          <section className="mt-6 border-t border-line pt-5">
            <h2 className="text-base">Worth checking</h2>
            <ul className="mt-2 list-disc space-y-2 pl-5 text-[15px] text-soft">
              {notes.map((note) => (
                <li key={note}>{note}</li>
              ))}
            </ul>
          </section>
        )}
      </div>
      <Reader job={job} fixed={w.settings?.mode === "preserve_layout"} />
    </div>
  );
}
