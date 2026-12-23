import {
  ArrowRight,
  Check,
  ChevronDown,
  CloudUpload,
  File,
  Zap,
  Layers,
  ShieldCheck,
} from "lucide-react";
import { Button } from "../components/ui/button";
import type { Caps } from "./api";
import { useState } from "react";
export function Formats({ staging = false }: { staging?: boolean }) {
  return (
    <div
      className="formats my-7 flex items-center justify-center gap-6 sm:my-9 sm:gap-9"
      aria-hidden="true"
    >
      {[
        [staging ? "DOCX" : "DOC", "W", "#2366e6"],
        ["PDF", "PDF", "#ee344b"],
        ["EPUB", "", "#75b32e"],
      ]
        .filter(([name]) => !staging || name !== "PDF")
        .map(([name, letter, color]) => (
          <div className="flex items-center gap-6 sm:gap-9" key={name}>
            {name === "EPUB" && (
              <ArrowRight size={36} strokeWidth={1.7} className="text-soft" />
            )}
            <div>
              <svg
                width="54"
                height="58"
                viewBox="0 0 54 58"
                aria-hidden="true"
              >
                <path
                  fill={color}
                  d="M8 1H36L52 17V50Q52 57 45 57H8Q2 57 2 50V8Q2 1 8 1"
                />
                <path fill="#fff" opacity=".5" d="M36 1V14Q36 17 39 17H52Z" />
                {letter ? (
                  <text
                    x="27"
                    y="41"
                    fill="white"
                    fontSize={name === "PDF" ? 17 : 26}
                    fontWeight="800"
                    textAnchor="middle"
                  >
                    {letter}
                  </text>
                ) : (
                  <path
                    d="M39 30L27 42 14 29 27 16 34 23 27 30"
                    fill="none"
                    stroke="white"
                    strokeWidth="5"
                  />
                )}
              </svg>
            </div>
          </div>
        ))}
    </div>
  );
}
export function Drop({
  caps,
  select,
}: {
  caps: Caps | null;
  select: (files: FileList) => void;
}) {
  const browse = () => document.getElementById("browse")?.click();
  const [active, drag] = useState(false);
  return (
    <div
      className={
        "drop flex flex-col items-center rounded-xl border-2 border-dashed px-5 py-9 transition-colors sm:py-12 " +
        (active ? "border-accent-dark bg-tint" : "border-accent bg-white")
      }
      onDragOver={(e) => {
        e.preventDefault();
        drag(true);
      }}
      onDragLeave={() => drag(false)}
      onDrop={(e) => {
        e.preventDefault();
        drag(false);
        select(e.dataTransfer.files);
      }}
    >
      <CloudUpload
        aria-hidden="true"
        className="size-14 text-accent sm:size-16"
        strokeWidth={1.4}
      />
      <h2 className="mt-3 text-xl sm:text-2xl">Drop your manuscript here</h2>
      <Button
        size="large"
        className="pick mt-5 max-w-72 sm:min-h-16 sm:text-xl"
        disabled={!caps?.browserToken && !caps?.siteKey}
        onClick={browse}
      >
        <File />
        Select file
      </Button>
      {caps && (
        <>
          <p className="mt-5 text-soft">
            {caps.inputs.join(", ").toUpperCase()} · Up to {caps.maxBytes / 1e6}{" "}
            MB
          </p>
          <p className="mt-1 text-sm text-soft">
            {caps.siteKey && "Use synthetic files only. "}
            Files are private and deleted after{" "}
            {caps.expiresIn === 3600 ? "one hour" : caps.expiresIn + " seconds"}
            .
          </p>
        </>
      )}
    </div>
  );
}
export function Features() {
  const features = [
    [
      Zap,
      "No account needed",
      "Upload your manuscript for an automatic check.",
    ],
    [
      Layers,
      "Professional formatting",
      "Choose a template or keep your original formatting.",
    ],
    [
      ShieldCheck,
      "Checked before download",
      "Every EPUB passes an industry-standard check first.",
    ],
  ] as const;
  return (
    <div className="features mt-10 grid gap-6 md:mt-12 md:grid-cols-3 md:gap-10">
      {features.map(([Icon, title, description]) => (
        <article key={title} className="flex gap-4">
          <Icon
            aria-hidden="true"
            className="size-8 shrink-0 text-accent"
            strokeWidth={1.8}
          />
          <div>
            <h3 className="text-lg">{title}</h3>
            <p className="mt-1 text-soft">{description}</p>
          </div>
        </article>
      ))}
    </div>
  );
}
export function Supported({ file }: { file: File }) {
  const format = file.name.split(".").pop()?.toUpperCase();
  const native = format === "EPUB";
  const steps = native
    ? [
        "Check the existing EPUB",
        "We fix safe issues automatically",
        "Keep the original styles or choose a template",
      ]
    : [
        "Review the detected chapters",
        format === "PDF"
          ? "Choose an available layout"
          : "Choose a template or keep your formatting",
        "Preview and download the checked EPUB",
      ];
  return (
    <aside className="supported">
      <h2 className="text-lg">
        {native ? "Repair or restyle your EPUB" : format + " to EPUB"}
      </h2>
      <ul className="mt-3 space-y-3">
        {steps.map((text) => (
          <li key={text} className="flex gap-3">
            <Check
              aria-hidden="true"
              className="mt-0.5 size-5 shrink-0 text-accent"
              strokeWidth={2.5}
            />
            {text}
          </li>
        ))}
      </ul>
    </aside>
  );
}
const title = "text-2xl sm:text-[28px]";
export function Details({ caps }: { caps: Caps | null }) {
  return (
    <>
      <section id="formats" className="mt-16 sm:mt-24">
        <h2 className={title}>Supported formats</h2>
        <dl className="mt-4 divide-y divide-line border-y border-line">
          {[
            [
              caps?.siteKey ? "DOCX" : "DOC & DOCX",
              "Convert Word manuscripts to reflowable EPUB. Add a cover and choose your book’s style.",
            ],
            [
              "PDF",
              "Reflow text or preserve pages as images. Review reading order and any text recognized from scans.",
            ],
            [
              "EPUB",
              "Check your book and repair supported issues while keeping its layout, or give it a new look with a template.",
            ],
          ]
            .filter(
              ([term]) => !caps?.siteKey || term === "DOCX" || term === "EPUB",
            )
            .map(([term, desc]) => (
              <div
                key={term}
                className="grid gap-1 py-4 sm:grid-cols-[12rem_1fr] sm:gap-4"
              >
                <dt className="font-semibold">{term}</dt>
                <dd className="max-w-[70ch] text-soft">{desc}</dd>
              </div>
            ))}
        </dl>
      </section>
      <section className="mt-14 sm:mt-20">
        <h2 className={title}>How it works</h2>
        <ol className="mt-5 grid gap-6 md:grid-cols-3 md:gap-10">
          {[
            ["Add your file", "We check it and suggest the best format."],
            [
              "Choose the look",
              "Pick a template or keep your own, then confirm the book details.",
            ],
            [
              "Preview and download",
              "Read the finished EPUB before you save it.",
            ],
          ].map(([name, text], i) => (
            <li key={name} className="flex gap-4">
              <span
                aria-hidden="true"
                className="grid size-8 shrink-0 place-items-center rounded-full bg-tint font-semibold text-accent-dark"
              >
                {i + 1}
              </span>
              <div>
                <h3 className="pt-1 text-lg">{name}</h3>
                <p className="mt-1 text-soft">{text}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
      <section id="faq" className="mt-14 sm:mt-20">
        <h2 className={title + " mb-4"}>Frequently asked questions</h2>
        {[
          [
            "How long do you keep my files?",
            `Your private session lasts ${caps && caps.expiresIn !== 3600 ? caps.expiresIn + " seconds" : "one hour"} from upload. Adjusting your book does not extend it. Delete files at any time to end access immediately.`,
          ],
          [
            "Will my pages look the same?",
            "Reflowable text adapts to the screen. Fixed PDF pages preserve appearance as images but lose searchable text. The preview can differ from your reading device.",
          ],
          [
            "Can I use a locked file?",
            "Use an unlocked file you are authorized to convert. Password-protected and encrypted manuscripts cannot be processed.",
          ],
          [
            "Can I change the design after conversion?",
            "Choose Adjust formatting before your session expires. Download any version you want to keep before starting the next conversion.",
          ],
        ].map(([q, a]) => (
          <details
            key={q}
            className="group border-b border-line first-of-type:border-t"
          >
            <summary className="flex list-none items-center justify-between gap-4 py-4 font-semibold hover:text-accent-dark [&::-webkit-details-marker]:hidden">
              {q}
              <ChevronDown
                aria-hidden="true"
                className="size-5 shrink-0 text-soft transition-transform group-open:rotate-180 motion-reduce:transition-none"
              />
            </summary>
            <p className="max-w-[70ch] pb-5 text-soft">{a}</p>
          </details>
        ))}
      </section>
      <footer className="mt-14 text-center text-soft">
        BookHiiv by{" "}
        <a
          href="https://grailhiiv.com"
          className="font-semibold text-accent hover:text-accent-dark"
        >
          GrailHiiv
        </a>
      </footer>
    </>
  );
}
