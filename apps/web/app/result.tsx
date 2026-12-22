import { useEffect, useState, useRef } from "react";
import {
  Download,
  FileText,
  Layers,
  Trash2,
  RotateCw,
  CircleCheck,
  Smartphone,
  Monitor,
} from "lucide-react";
import { Button } from "../components/ui/button";
import { bytes, request, type Job } from "./api";
import type { Workspace } from "./useBook";

function Reader({ job, compare }: { job: Job; compare: boolean }) {
  const [labels, setLabels] = useState<string[]>([]),
    [index, setIndex] = useState(0),
    [narrow, width] = useState(false),
    [source, setSource] = useState<string[] | null>(null),
    [error, setError] = useState(""),
    [ready, setReady] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const path = "preview/" + job.id + "?revision=" + job.revision;
  useEffect(() => {
    if (!ready) return;
    function message(e: MessageEvent) {
      if (e.source === frame.current?.contentWindow) {
        if (e.data.labels) setLabels(e.data.labels);
        if (e.data.fallback) setError("Showing the simplified reading view.");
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
  return (
    <div className="reader">
      <div className="tools">
        <Button
          variant="outline"
          aria-pressed={narrow}
          onClick={() => width(true)}
        >
          <Smartphone />
          Narrow
        </Button>
        <Button
          variant="outline"
          aria-pressed={!narrow}
          onClick={() => width(false)}
        >
          <Monitor />
          Wide
        </Button>
        <select
          aria-label="Table of contents"
          value={index}
          onChange={(e) => {
            const i = Number(e.target.value);
            setIndex(i);
            frame.current?.contentWindow?.postMessage({ index: i }, "*");
          }}
        >
          {labels.map((label, i) => (
            <option key={i} value={i}>
              {label}
            </option>
          ))}
        </select>
      </div>
      {error && <p role="alert">{error}</p>}
      <iframe
        title="eBook preview"
        ref={frame}
        onLoad={() => setReady(true)}
        sandbox="allow-scripts"
        src="/reader.html"
        className={narrow ? "narrow" : ""}
      />
      {compare && (
        <details
          onToggle={(e) => {
            if (e.currentTarget.open && !source)
              request<{ sections: string[] }>(path + "&source=true")
                .then((r) => setSource(r.sections))
                .catch(() => setError("Source text unavailable."));
          }}
        >
          <summary>Compare extracted text</summary>
          <div className="original">
            {source?.[index] || "No extracted text for this section."}
          </div>
        </details>
      )}
    </div>
  );
}
export function Result({ w }: { w: Workspace }) {
  const { job, info, report } = w;
  if (!job || !info) return null;
  const issues = report?.checks.at(-1)?.messages || [];
  return (
    <>
      <div className="split results">
        <div>
          <h1 tabIndex={-1}>
            <CircleCheck />
            Your eBook is ready
          </h1>
          <h2>
            {w.settings?.metadata?.title || info.metadata.title || "Your book"}
          </h2>
          <p>
            {report?.epubcheck === "passed"
              ? "EPUBCheck passed"
              : "Checked EPUB"}{" "}
            ·{" "}
            {bytes(
              job.artifacts.find((a) => a.kind === "epub")?.sizeBytes || 0,
            )}
          </p>
          <p>
            {report?.sections ??
              report?.pages ??
              info.counts.sections ??
              "Unknown"}{" "}
            {report?.pages ? "pages" : "sections"} ·{" "}
            {report?.assets ?? report?.pages ?? info.counts.images ?? "Unknown"}{" "}
            images
          </p>
          {report &&
            (report.checks[0].messages.length > 0 ||
              report.repairs.length > 0 ||
              issues.length > 0) && (
              <p>
                {report.checks[0].messages.length} initial findings ·{" "}
                {report.repairs.length} repairs · {issues.length} remaining
              </p>
            )}
          {Array.from(
            new Set([
              ...issues.map((i) => i.message || i.ID),
              ...job.warnings
                .filter(
                  (v) => !["inferred_heading", "normalized"].includes(v.code),
                )
                .map((v) => v.message),
            ]),
          ).map((s, i) => (
            <p key={i} className="note">
              {s}
            </p>
          ))}
          <Button disabled={w.busy} onClick={() => w.download("epub")}>
            <Download />
            Download EPUB
          </Button>
          <Button
            disabled={w.busy}
            variant="ghost"
            onClick={() => w.download("report")}
          >
            <FileText />
            Download QA report
          </Button>
        </div>
        <Reader
          job={job}
          compare={
            !!info.modelVersion && w.settings?.mode !== "preserve_layout"
          }
        />
      </div>
      <div className="bottom">
        <Button variant="ghost" onClick={() => w.go(3)}>
          <Layers />
          Adjust formatting
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            if (confirm("Delete this book and all its files?")) w.reset();
          }}
        >
          <Trash2 />
          Delete files
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            if (confirm("Delete this session and start another book?"))
              w.reset();
          }}
        >
          <RotateCw />
          Convert another
        </Button>
      </div>
    </>
  );
}
