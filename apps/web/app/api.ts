export type Job = {
  id: string;
  revision: number;
  sequence: number;
  state: string;
  expiresAt: string;
  artifacts: { kind: string; sizeBytes: number }[];
  warnings: WarningItem[];
  error?: { message: string; stage: string; retryable: boolean };
};
type WarningItem = { code: string; message: string; sourceRef?: string };
export type Caps = {
  inputs: string[];
  maxBytes: number;
  expiresIn: number;
  csrfToken: string;
  browserToken?: string | null;
  siteKey?: string | null;
  currentJob: Job | null;
};
export type Meta = {
  title: string;
  author: string;
  language: string;
  publisher: string;
  isbn: string;
};
export type Settings = {
  mode: string;
  template: string | null;
  metadata: Meta | null;
  toc: string;
  autoRepair: boolean;
  coverId: string | null;
  decisions: { issueId: string; optionId: string }[];
};
export type Analysis = {
  format: string;
  counts: Record<string, number>;
  styling?: string;
  toc: string;
  ocrPages?: number[];
  modelVersion?: number;
  cover: boolean;
  metadata: Partial<Meta>;
  modes: string[];
  recommendedMode: string;
  reason: string;
  templates: string[];
  template?: string;
  reviewItems: { issueId: string; options: string[]; message: string }[];
  warnings: WarningItem[];
  lastConfig: Settings | null;
};
export type Report = {
  epubcheck: string;
  checks: { messages: { severity: string; message?: string; ID?: string }[] }[];
  repairs: string[];
  sections?: number;
  assets?: number;
  pages?: number;
};
export class Failure extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}
let csrf = "";
export async function request<T>(
  path: string,
  body?: unknown,
  method = body ? "POST" : "GET",
  idempotency?: string,
): Promise<T> {
  const headers: Record<string, string> = { "X-CSRF-Token": csrf };
  if (idempotency) headers["Idempotency-Key"] = idempotency;
  if (body && !(body instanceof FormData))
    headers["Content-Type"] = "application/json";
  const unavailable = () =>
    new Failure(503, "Couldn’t connect to BookHiiv. Try again.");
  const r = await fetch("/api/" + path, {
    method,
    headers,
    body: body instanceof FormData ? body : JSON.stringify(body),
    cache: "no-store",
  }).catch(() => {
    throw unavailable();
  });
  if (r.status === 204) return undefined as T;
  const result = await r.json().catch(() => {
    throw unavailable();
  });
  if (!r.ok)
    throw new Failure(r.status, result.error?.message || "Please try again.");
  if (path === "capabilities") csrf = result.csrfToken;
  return result;
}
export function upload(file: File, caps: Caps, progress: (n: number) => void) {
  const form = new FormData();
  form.append("file", file);
  form.append("turnstileToken", caps.browserToken || "");
  form.append("allowExternalAi", "false");
  return new Promise<Job>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/upload");
    xhr.responseType = "json";
    xhr.setRequestHeader("X-CSRF-Token", csrf);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) progress(Math.round((100 * e.loaded) / e.total));
    };
    xhr.onload = () =>
      xhr.status === 201
        ? resolve(xhr.response)
        : reject(
            new Failure(
              xhr.status,
              xhr.response?.error?.message || "Upload failed. Try again.",
            ),
          );
    xhr.onerror = () =>
      reject(new Error("Upload interrupted. Check your connection and retry."));
    xhr.send(form);
  });
}
export async function artifact(job: Job, kind: string) {
  const { token } = await request<{ token: string }>(`jobs/${job.id}/ticket`, {
    kind,
    revision: job.revision,
  });
  const r = await fetch(`/api/download/${job.id}?kind=${kind}`, {
    headers: { Authorization: "Bearer " + token },
  });
  if (!r.ok)
    throw new Failure(
      r.status,
      "This download is unavailable. Refresh the session.",
    );
  return r.blob();
}
export function bytes(n: number) {
  return n >= 1000000
    ? (n / 1000000).toFixed(2) + " MB"
    : Math.max(1, Math.ceil(n / 1000)) + " KB";
}
export const labels: Record<string, string> = {
  apply_template: "Apply a template",
  preserve_formatting: "Preserve formatting",
  preserve_layout: "Preserve layout",
};
export const stages: Record<string, string> = {
  validating: "Checking the file",
  extracting: "Reading the manuscript",
  analyzing: "Analyzing the structure",
  formatting: "Applying your settings",
  generating: "Building the EPUB",
  validating_epub: "Running EPUBCheck",
  repairing: "Repairing the EPUB",
  quality_checking: "Checking the finished book",
};
