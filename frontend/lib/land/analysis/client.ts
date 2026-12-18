/**
 * HTTP client for the field-analysis API. Every call is a POST to the same-origin /api/v1 rewrite
 * with an AbortSignal and a timeout; responses are never cached by the browser (no-store).
 */
import type { Section } from "./types";

export const ANALYSIS_BASE = (process.env.NEXT_PUBLIC_API_URL ?? "").replace(/\/$/, "") + "/api/v1/fields/analysis";

export class AnalysisError extends Error {
  constructor(public code: string, message: string) {
    super(message);
  }
}

export type Fetcher = typeof fetch;

export async function postJson<T>(path: string, body: unknown, opts: { signal?: AbortSignal; timeoutMs?: number; fetcher?: Fetcher } = {}): Promise<T> {
  const ctrl = new AbortController();
  const timeout = setTimeout(() => ctrl.abort(new DOMException("timeout", "TimeoutError")), opts.timeoutMs ?? 60_000);
  const onAbort = () => ctrl.abort(opts.signal?.reason);
  opts.signal?.addEventListener("abort", onAbort);
  try {
    const r = await (opts.fetcher ?? fetch)(ANALYSIS_BASE + path, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      credentials: "omit",
      signal: ctrl.signal,
    });
    if (!r.ok) {
      let code = `http_${r.status}`;
      let msg = r.statusText || "Request failed";
      try {
        const j = await r.json();
        const d = j?.detail;
        if (d && typeof d === "object" && !Array.isArray(d)) {
          code = d.code ?? code;
          msg = d.message ?? msg;
        } else if (Array.isArray(d)) {
          code = "invalid_request";
          msg = "The request was not accepted.";
        }
      } catch {
        /* non-JSON error body */
      }
      throw new AnalysisError(code, msg);
    }
    return (await r.json()) as T;
  } catch (e) {
    if (e instanceof AnalysisError) throw e;
    if (ctrl.signal.aborted && !opts.signal?.aborted) throw new AnalysisError("timeout", "The service took too long to answer.");
    if (opts.signal?.aborted) throw new AnalysisError("aborted", "Cancelled.");
    throw new AnalysisError("network", "The analysis service could not be reached.");
  } finally {
    clearTimeout(timeout);
    opts.signal?.removeEventListener("abort", onAbort);
  }
}

/** Run one section; failures become an explicit error section instead of breaking the others. */
export async function section<T>(run: () => Promise<T>): Promise<Section<T>> {
  try {
    return { status: "ok", data: await run() };
  } catch (e) {
    const err = e instanceof AnalysisError ? e : new AnalysisError("unknown", "Unexpected error.");
    return { status: "error", code: err.code, message: err.message };
  }
}

/**
 * Guards against late responses: each run gets a token; switching or deleting the field, or
 * starting a new run, invalidates older tokens and aborts their requests.
 */
export class AnalysisSession {
  private seq = 0;
  private current: { token: number; fieldId: string; ctrl: AbortController } | null = null;

  begin(fieldId: string): { token: number; signal: AbortSignal } {
    this.cancel();
    const ctrl = new AbortController();
    this.current = { token: ++this.seq, fieldId, ctrl };
    return { token: this.current.token, signal: ctrl.signal };
  }

  /** True only if this token is still the latest run for this field. */
  isCurrent(token: number, fieldId: string): boolean {
    return !!this.current && this.current.token === token && this.current.fieldId === fieldId && !this.current.ctrl.signal.aborted;
  }

  cancel(): void {
    this.current?.ctrl.abort(new DOMException("superseded", "AbortError"));
    this.current = null;
  }

  /** Call when a field is deleted or its boundary changes. */
  invalidate(fieldId: string): void {
    if (this.current?.fieldId === fieldId) this.cancel();
  }
}
