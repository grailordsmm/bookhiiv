import {
  ArrowRight,
  Check,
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
    <div className="formats" aria-hidden="true">
      {[
        [staging ? "DOCX" : "DOC", "W", "#2366e6"],
        ["PDF", "PDF", "#ee344b"],
        ["IDML", "Id", "#8b0042"],
        ["EPUB", "", "#75b32e"],
      ]
        .filter((_, i) => !staging || i === 0 || i === 3)
        .map(([name, letter, color], i) => (
          <div className="formatPair" key={name}>
            {name === "EPUB" && <ArrowRight size={42} strokeWidth={1.7} />}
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
                    fill={i === 2 ? "#ff77b6" : "white"}
                    fontSize={i === 1 ? 17 : 26}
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
      className={"drop" + (active ? " dragging" : "")}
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
      <CloudUpload size={76} strokeWidth={1.4} />
      <h2>Drop your manuscript here</h2>
      <Button
        className="pick"
        disabled={!caps?.browserToken && !caps?.siteKey}
        onClick={browse}
      >
        <File />
        Select file
      </Button>
      {caps && (
        <>
          <small>
            {caps.inputs.join(", ").toUpperCase()} · Up to {caps.maxBytes / 1e6}{" "}
            MB
          </small>
          <small className="privacy">
            {caps.siteKey && "Use synthetic files only. "}
            Files are private and deleted after{" "}
            {caps.expiresIn === 3600 ? "one hour" : caps.expiresIn + " seconds"}
            .
          </small>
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
      "Upload your manuscript and review its chapters.",
    ],
    [
      Layers,
      "Professional formatting",
      "Choose a template or keep your original formatting.",
    ],
    [
      ShieldCheck,
      "Checked before download",
      "Get a validated EPUB and a separate quality report.",
    ],
  ] as const;
  return (
    <div className="features">
      {features.map(([Icon, title, description]) => (
        <article key={title}>
          <Icon size={42} strokeWidth={1.9} />
          <div>
            <h3>{title}</h3>
            <p>{description}</p>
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
        "Review any issues before repair",
        "Keep the original layout and styles",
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
      <h3>{native ? "Check and repair EPUB" : format + " to EPUB"}</h3>
      {steps.map((text) => (
        <p key={text}>
          <Check size={21} />
          {text}
        </p>
      ))}
    </aside>
  );
}
export function Details({ caps }: { caps: Caps | null }) {
  return (
    <>
      <section id="formats" className="details">
        <h2>Supported formats</h2>

        <dl>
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
              "IDML",
              "Convert structured stories with packaged images. For INDD, export IDML or EPUB from InDesign first.",
            ],
            [
              "EPUB",
              "Check your book and repair supported issues while keeping its layout and EPUB version.",
            ],
          ]
            .filter(
              ([term]) => !caps?.siteKey || term === "DOCX" || term === "EPUB",
            )
            .map(([term, desc]) => (
              <div key={term}>
                <dt>{term}</dt>
                <dd>{desc}</dd>
              </div>
            ))}
        </dl>
        <h2>How it works</h2>
        <p>
          Select your manuscript and review its structure. Choose how to format
          it, confirm the book details, then convert. Preview the checked EPUB
          and download it with its report.
        </p>
        <h2 id="faq">Frequently asked questions</h2>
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
          [
            "Privacy",
            "Your book is processed by the local service. No account is needed and no manuscript excerpts are sent to external AI services.",
          ],
          [
            "Terms",
            "Only convert files you have permission to use. Check the result before publishing. Validation does not guarantee acceptance by a retailer.",
          ],
        ].map(([q, a]) => (
          <details key={q}>
            <summary>{q}</summary>
            <p>{a}</p>
          </details>
        ))}
      </section>
      <footer>
        BookHiiv by <a href="https://grailhiiv.com">GrailHiiv</a>
      </footer>
    </>
  );
}
