import { useEffect, useRef, useState } from "react";
import {
  artifact,
  Failure,
  fileName,
  keepsPackage,
  reading,
  request,
  stages,
  upload,
  type Analysis,
  type Caps,
  type Job,
  type Report,
  type Settings,
} from "./api";

export function useBook() {
  const [caps, setCaps] = useState<Caps | null>(null),
    [file, setFile] = useState<File | null>(null),
    [job, setJob] = useState<Job | null>(null),
    [info, setInfo] = useState<Analysis | null>(null);
  const [step, go] = useState(1),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [progress, setProgress] = useState<number | null>(null),
    [report, setReport] = useState<Report | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null),
    [cover, setCover] = useState<File | null>(null),
    [expired, setExpired] = useState(false),
    [offline, setOffline] = useState(false);
  const [language, setLanguage] = useState(""),
    [adjusting, setAdjusting] = useState(false);
  const [proof, setProof] = useState("");
  const [challenge, setChallenge] = useState(0);
  const generation = useRef(0);
  const active = job && stages[job.state];
  function receive(j: Job) {
    setJob((old) =>
      old && (old.id !== j.id || old.sequence >= j.sequence) ? old : j,
    );
  }
  function clear(timeout = false) {
    generation.current++;
    setJob(null);
    setInfo(null);
    setSettings(null);
    setReport(null);
    setCover(null);
    setFile(null);
    go(1);
    setProgress(null);
    setError("");
    setExpired(timeout);
    setOffline(false);
    setBusy(false);
    setProof("");
    setLanguage("");
    setAdjusting(false);
  }
  function adopt(a: Analysis) {
    setInfo(a);
    const metadata = {
      title: a.metadata.title || "",
      author: a.metadata.author || "",
      language: a.metadata.language || "en",
      publisher: a.metadata.publisher || "",
      isbn: a.metadata.isbn || "",
    };
    setSettings((prev) => {
      if (prev) return prev;
      // A repaired EPUB was converted without metadata, which a template needs.
      if (a.lastConfig)
        return { ...a.lastConfig, metadata: a.lastConfig.metadata || metadata };
      return {
        mode: a.recommendedMode,
        template: a.template || null,
        metadata,
        toc: a.toc,
        coverId: null,
        removeRunning: !!a.runningMatter,
        chapters: {},
      };
    });
  }
  function fail(e: unknown) {
    if (e instanceof Failure && e.status === 410) {
      clear(true);
      return;
    }
    setError(
      e instanceof Error ? e.message : "Something went wrong. Try again.",
    );
  }
  async function perform(fn: () => Promise<void>) {
    if (busy) return;
    const gen = generation.current;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      if (gen === generation.current) fail(e);
    } finally {
      if (gen === generation.current) setBusy(false);
    }
  }
  async function restore() {
    const data = await request<Caps>("capabilities");
    setCaps(data);
    if (data.currentJob) receive(data.currentJob);
    else if (!data.browserToken && !data.siteKey)
      setError("Uploads are temporarily unavailable.");
  }
  useEffect(() => {
    void perform(restore);
  }, []);
  useEffect(() => {
    if (!job) return;
    const timer = setTimeout(
      () => clear(true),
      Math.max(0, Date.parse(job.expiresAt) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [job?.expiresAt]);
  useEffect(() => {
    if (!job || !active) return;
    let closed = false,
      timer: ReturnType<typeof setTimeout>;
    const source = new EventSource("/api/jobs/" + job.id + "/events");
    async function poll() {
      try {
        const j = await request<Job>("jobs/" + job!.id);
        if (closed) return;
        receive(j);
        setOffline(false);
        if (!stages[j.state]) return;
      } catch (e) {
        if (closed) return;
        if (e instanceof Failure && [410, 404].includes(e.status)) {
          clear(true);
          return;
        }
        setOffline(true);
      }
      timer = setTimeout(poll, 1200);
    }
    source.addEventListener("job", (e) => {
      const j: Job = JSON.parse(e.data);
      if (!closed && j.sequence > job.sequence) {
        receive(j);
        if (!stages[j.state]) source.close();
      }
    });
    source.onerror = () => {
      source.close();
      if (!closed) void poll();
    };
    return () => {
      closed = true;
      source.close();
      clearTimeout(timer);
    };
  }, [job?.id, job?.revision, !!active]);
  useEffect(() => {
    if (!job) return;
    const j = job;
    let gone = false;
    async function sync() {
      if (j.state === "uploaded") {
        go(2);
        const updated = await request<Job>(
          "analyze",
          { id: j.id, revision: j.revision, language: language || null },
          "POST",
          "analyze-" + j.revision,
        );
        if (!gone) receive(updated);
      } else if (stages[j.state]) {
        go(reading.includes(j.state) ? 2 : 5);
      } else if (["cancelled", "failed"].includes(j.state)) {
        go(j.error && reading.includes(j.error.stage) ? 2 : 5);
      } else if (j.state === "awaiting_configuration" || j.state === "ready") {
        const a = await request<Analysis>("analysis/" + j.id);
        if (gone) return;
        adopt(a);
        if (j.state === "ready") {
          go(6);
          const result = await artifact(j, "report");
          const qa = JSON.parse(await result.text());
          if (!gone) setReport(qa);
        } else
          go(a.reviewItems.some((i) => i.issueId === "epub_review") ? 4 : 2);
      }
    }
    sync().catch((e) => {
      if (!gone) fail(e);
    });
    return () => {
      gone = true;
    };
  }, [job?.id, job?.sequence]);
  function select(files: FileList) {
    if (busy || !(caps?.browserToken || caps?.siteKey)) return;
    setExpired(false);
    setError("");
    const f = files[0],
      ext = f?.name.toLowerCase().split(".").pop() || "";
    if (files.length !== 1 || !f.size)
      return setError("Select one nonempty manuscript.");
    if (!caps.inputs.includes(ext))
      return setError(
        "Unsupported file. Choose a supported manuscript format.",
      );
    if (f.size > caps.maxBytes)
      return setError(
        "This file exceeds the " + caps.maxBytes / 1e6 + " MB limit.",
      );
    setFile(f);
  }
  function start() {
    if (!caps || !file) return;
    void perform(async () => {
      setProgress(0);
      try {
        const live = await request<Caps>("capabilities");
        receive(
          live.currentJob ||
            (await upload(
              file,
              {
                ...live,
                browserToken: live.siteKey ? proof : live.browserToken,
              },
              setProgress,
            )),
        );
      } finally {
        if (caps.siteKey) {
          setProof("");
          setChallenge((x) => x + 1);
        }
        setProgress(null);
      }
    });
  }
  function change(patch: Partial<Settings>) {
    setSettings((prev) => (prev ? { ...prev, ...patch } : null));
    setError("");
  }
  function convert() {
    if (!settings || !job || !info) return;
    void perform(async () => {
      let coverId = settings.coverId;
      if (cover) {
        const form = new FormData();
        form.append("file", cover);
        form.append("revision", String(job.revision));
        coverId = (await request<{ coverId: string }>("cover/" + job.id, form))
          .coverId;
        change({ coverId });
        setCover(null);
      }
      const meta = keepsPackage(info, settings) ? null : settings.metadata;
      const cfg = {
        id: job.id,
        revision: job.revision,
        mode: settings.mode,
        template: settings.mode === "apply_template" ? settings.template : null,
        metadata: meta
          ? {
              ...meta,
              publisher: meta.publisher || null,
              isbn: meta.isbn || null,
            }
          : null,
        outputs: ["epub"],
        toc: settings.toc,
        coverId,
        removeRunning:
          !!info.runningMatter &&
          settings.mode !== "preserve_layout" &&
          (settings.removeRunning ?? true),
        chapters: Object.fromEntries(
          (info.chapters?.[settings.mode] || [])
            .filter((r) => r.detected && settings.chapters?.[r.id] === false)
            .map((r) => [r.id, false]),
        ),
      };
      const bytes = await crypto.subtle.digest(
        "SHA-256",
        new TextEncoder().encode(JSON.stringify(cfg)),
      );
      const key = Array.from(new Uint8Array(bytes), (b) =>
        b.toString(16).padStart(2, "0"),
      ).join("");
      const updated = await request<Job>("convert", cfg, "POST", key);
      setReport(null);
      setAdjusting(false);
      receive(updated);
    });
  }
  function control(action: "cancel" | "retry") {
    if (
      !job ||
      (action === "cancel" &&
        !confirm(
          "Cancel the current operation? You can retry before the session expires.",
        ))
    )
      return;
    void perform(async () =>
      receive(
        await request<Job>(
          `jobs/${job.id}/${action}`,
          { revision: job.revision },
          "POST",
          action + "-" + job.revision,
        ),
      ),
    );
  }
  function adjust() {
    if (!job) return;
    void perform(async () => {
      adopt(await request<Analysis>("analysis/" + job.id));
      setAdjusting(true);
      go(3);
    });
  }
  function reset() {
    if (
      active &&
      !confirm("Stop processing and permanently delete this session?")
    )
      return;
    void perform(async () => {
      if (job) await request("session/" + job.id, undefined, "DELETE");
      clear();
    });
  }
  function download() {
    if (!job) return;
    void perform(async () => {
      const blob = await artifact(job, "epub");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      const kept = !settings || !info || keepsPackage(info, settings);
      link.download = fileName(
        (kept ? null : settings.metadata?.title) || info?.metadata.title,
      );
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 30000);
    });
  }
  return {
    caps,
    proof,
    setProof,
    language,
    setLanguage,
    adjusting,
    adjust,
    challenge,
    file,
    job,
    step,
    go,
    info,
    settings,
    report,
    busy,
    progress,
    active,
    expired,
    offline,
    error,
    setError,
    retryConnection: () => perform(restore),
    dismiss: () => {
      setError("");
      setExpired(false);
    },
    select,
    start,
    reset,
    change,
    convert,
    control,
    download,
    cover,
    setCover,
  };
}
export type Workspace = ReturnType<typeof useBook>;
