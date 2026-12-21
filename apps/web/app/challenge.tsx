import { useEffect, useRef } from "react";

type Widget = {
  render: (node: HTMLElement, options: Record<string, unknown>) => string;
  remove: (id: string) => void;
};
declare global {
  interface Window {
    turnstile?: Widget;
  }
}

export function Challenge({
  siteKey,
  onToken,
}: {
  siteKey: string;
  onToken: (value: string) => void;
}) {
  const node = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let id: string | undefined;
    const script = document.createElement("script");
    const reset = () => onToken("");
    const render = () => {
      if (!node.current || !window.turnstile) return;
      id = window.turnstile.render(node.current, {
        sitekey: siteKey,
        action: "upload",
        size: "flexible",
        callback: onToken,
        "expired-callback": reset,
        "error-callback": reset,
      });
    };
    if (window.turnstile) render();
    else {
      script.src =
        "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
      script.onload = render;
      script.onerror = () => {
        if (node.current)
          node.current.textContent =
            "Verification unavailable. Reload to try again.";
      };
      document.head.append(script);
    }
    return () => {
      script.onload = null;
      script.remove();
      if (id) window.turnstile?.remove(id);
      reset();
    };
  }, [siteKey, onToken]);
  return <div ref={node} aria-live="polite" />;
}
