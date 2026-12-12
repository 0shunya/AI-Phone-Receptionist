import { useQuery } from "@tanstack/react-query";
import { LogIn } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, setSession } from "../lib/api";

interface GoogleId {
  initialize(options: { client_id: string; callback: (response: { credential: string }) => void }): void;
  renderButton(parent: HTMLElement, options: Record<string, unknown>): void;
}

declare global {
  interface Window {
    google?: { accounts: { id: GoogleId } };
  }
}

const GIS_SRC = "https://accounts.google.com/gsi/client";

function loadGoogleScript(): Promise<void> {
  if (window.google?.accounts) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(`script[src="${GIS_SRC}"]`);
    const script = existing ?? Object.assign(document.createElement("script"), { src: GIS_SRC, async: true });
    script.addEventListener("load", () => resolve());
    script.addEventListener("error", () => reject(new Error("Google sign-in could not load. Check your connection.")));
    if (!existing) document.head.appendChild(script);
  });
}

/** Shown when the deployment sets GOOGLE_CLIENT_ID and the browser has no valid session yet. */
export default function SignInGate({ onSignedIn }: { onSignedIn: () => void }) {
  const health = useQuery({ queryKey: ["health"], queryFn: api.health, retry: 2 });
  const button = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const clientId = health.data?.google_client_id;

  useEffect(() => {
    if (!clientId) return;
    let cancelled = false;
    loadGoogleScript()
      .then(() => {
        if (cancelled || !button.current || !window.google) return;
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: async ({ credential }) => {
            setBusy(true);
            setError(null);
            try {
              setSession(await api.signInWithGoogle(credential));
              onSignedIn();
            } catch (err) {
              setError(err instanceof ApiError ? err.message : "Sign-in failed. Try again.");
            } finally {
              setBusy(false);
            }
          },
        });
        window.google.accounts.id.renderButton(button.current, { theme: "outline", size: "large", width: 300, text: "signin_with" });
      })
      .catch((err: Error) => !cancelled && setError(err.message));
    return () => { cancelled = true; };
  }, [clientId, onSignedIn]);

  return (
    <div className="flex min-h-dvh items-center justify-center bg-canvas px-4">
      <div className="w-full max-w-sm rounded-md border border-line bg-surface p-6">
        <LogIn className="mb-3 size-5 text-accent" aria-hidden />
        <h1 className="text-lg font-semibold">Sign in to AI Phone Receptionist</h1>
        <p className="mt-1 text-ink-2">Sign in with your Google account to place test calls and manage bookings. Only your name and email are used.</p>
        <div className="mt-5 flex min-h-11 justify-center" ref={button} aria-busy={busy} />
        {health.isError && <p className="mt-2 text-[13px] text-bad">Cannot reach the server. It may be waking up; try again in a minute.</p>}
        {error && <p className="mt-2 text-[13px] text-bad" role="alert">{error}</p>}
      </div>
    </div>
  );
}
