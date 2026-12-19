/**
 * Phase 5 (development flag): browser sign-in with OpenID Connect, authorization code + PKCE
 * (RFC 7636, S256). DALA never handles passwords; the identity provider does.
 *
 * Configured only by NEXT_PUBLIC_OIDC_ISSUER and NEXT_PUBLIC_OIDC_CLIENT_ID. Without both, sign-in
 * is unavailable and cloud sync stays off. Tokens live in sessionStorage of this tab only (gone
 * when the tab closes) and are removed by "Sign out", which never touches fields on this device.
 *
 * Not yet exercised against a real identity provider (see docs/KNOWN_ISSUES.md P5-02).
 */

export interface OidcConfig { issuer: string; clientId: string; redirectUri: string; scope?: string }
export interface Session { accessToken: string; expiresAt: number; subject?: string }

const KEY = "dala.sync.session";
const PENDING = "dala.sync.pending";

export function oidcConfigFromEnv(origin: string): OidcConfig | null {
  const issuer = process.env.NEXT_PUBLIC_OIDC_ISSUER;
  const clientId = process.env.NEXT_PUBLIC_OIDC_CLIENT_ID;
  if (process.env.NEXT_PUBLIC_LAND_SYNC !== "1" || !issuer || !clientId) return null;
  if (!issuer.startsWith("https://")) return null;
  return { issuer: issuer.replace(/\/$/, ""), clientId, redirectUri: `${origin}/my-land`, scope: "openid" };
}

function b64url(bytes: Uint8Array): string {
  let s = "";
  for (const b of bytes) s += String.fromCharCode(b);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function randomVerifier(bytes = 32): string {
  return b64url(crypto.getRandomValues(new Uint8Array(bytes)));
}

export async function s256(verifier: string): Promise<string> {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
  return b64url(new Uint8Array(d));
}

async function discover(issuer: string, f: typeof fetch) {
  const r = await f(`${issuer}/.well-known/openid-configuration`, { cache: "no-store", credentials: "omit" });
  if (!r.ok) throw new Error("The sign-in provider could not be reached.");
  const d = await r.json();
  if (d.issuer?.replace(/\/$/, "") !== issuer) throw new Error("The sign-in provider answered for a different issuer.");
  return d as { authorization_endpoint: string; token_endpoint: string; end_session_endpoint?: string };
}

/** Step 1: build the authorization URL and remember state + verifier for this tab. */
export async function beginSignIn(cfg: OidcConfig, storage: Storage, f: typeof fetch = fetch): Promise<string> {
  const d = await discover(cfg.issuer, f);
  const verifier = randomVerifier();
  const state = randomVerifier(16);
  storage.setItem(PENDING, JSON.stringify({ state, verifier, at: Date.now() }));
  const u = new URL(d.authorization_endpoint);
  u.search = new URLSearchParams({
    response_type: "code", client_id: cfg.clientId, redirect_uri: cfg.redirectUri, scope: cfg.scope ?? "openid",
    state, code_challenge: await s256(verifier), code_challenge_method: "S256",
  }).toString();
  return u.toString();
}

/** Step 2: on return, check state, exchange the code. Returns null when the URL is not a sign-in return. */
export async function completeSignIn(cfg: OidcConfig, url: string, storage: Storage, f: typeof fetch = fetch, now = Date.now): Promise<Session | null> {
  const q = new URL(url).searchParams;
  if (!q.has("code") && !q.has("error")) return null;
  const pending = storage.getItem(PENDING);
  storage.removeItem(PENDING);
  if (q.has("error")) throw new Error("Sign-in was cancelled or refused.");
  if (!pending) throw new Error("No sign-in was started in this tab.");
  const p = JSON.parse(pending) as { state: string; verifier: string; at: number };
  if (q.get("state") !== p.state) throw new Error("Sign-in response did not match this tab (state mismatch).");
  if (now() - p.at > 10 * 60_000) throw new Error("Sign-in took too long; try again.");
  const d = await discover(cfg.issuer, f);
  const r = await f(d.token_endpoint, {
    method: "POST", cache: "no-store", credentials: "omit",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ grant_type: "authorization_code", code: q.get("code")!, redirect_uri: cfg.redirectUri, client_id: cfg.clientId, code_verifier: p.verifier }),
  });
  if (!r.ok) throw new Error("The sign-in provider refused the code.");
  const t = await r.json();
  const token = t.access_token ?? t.id_token;
  if (typeof token !== "string") throw new Error("The sign-in provider returned no token.");
  const s: Session = { accessToken: token, expiresAt: now() + 1000 * Math.min(Number(t.expires_in) || 3600, 12 * 3600) };
  storage.setItem(KEY, JSON.stringify(s));
  return s;
}

/** Current token, or null when signed out or expired (an expired session is removed). */
export function currentToken(storage: Storage, now = Date.now): string | null {
  const raw = storage.getItem(KEY);
  if (!raw) return null;
  try {
    const s = JSON.parse(raw) as Session;
    if (typeof s.accessToken === "string" && s.expiresAt - 30_000 > now()) return s.accessToken;
  } catch {
    /* corrupted: treat as signed out */
  }
  storage.removeItem(KEY);
  return null;
}

/** Forget the session in this tab. Fields on this device are not touched. */
export function signOut(storage: Storage): void {
  storage.removeItem(KEY);
  storage.removeItem(PENDING);
}
