import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import { beginSignIn, completeSignIn, currentToken, s256, signOut } from "../oidc";

function store(): Storage {
  const m = new Map<string, string>();
  return { getItem: (k) => m.get(k) ?? null, setItem: (k, v) => void m.set(k, v), removeItem: (k) => void m.delete(k), clear: () => m.clear(), key: () => null, get length() { return m.size; } } as Storage;
}
const cfg = { issuer: "https://idp.invalid", clientId: "dala-web", redirectUri: "https://app.invalid/my-land" };
const discovery = { issuer: "https://idp.invalid", authorization_endpoint: "https://idp.invalid/auth", token_endpoint: "https://idp.invalid/token" };

function fakeIdp(log: { url: string; body?: string }[]) {
  return (async (url: string, init?: RequestInit) => {
    log.push({ url, body: init?.body ? String(init.body) : undefined });
    if (url.endsWith("/.well-known/openid-configuration")) return new Response(JSON.stringify(discovery));
    if (url === discovery.token_endpoint) return new Response(JSON.stringify({ access_token: "tok", expires_in: 300 }));
    throw new Error(url);
  }) as unknown as typeof fetch;
}

describe("OIDC PKCE", () => {
  it("S256 matches an independent SHA-256 base64url", async () => {
    const v = "dBjftJeZ4CVP-mJ92K9qkpPDKWlU0IXKxH6y9FMm4dS";
    const expected = createHash("sha256").update(v).digest("base64url");
    expect(await s256(v)).toBe(expected);
  });
  it("full round trip sends the verifier and stores a session", async () => {
    const s = store();
    const log: { url: string; body?: string }[] = [];
    const url = new URL(await beginSignIn(cfg, s, fakeIdp(log)));
    expect(url.searchParams.get("code_challenge_method")).toBe("S256");
    const state = url.searchParams.get("state")!;
    const session = await completeSignIn(cfg, `https://app.invalid/my-land?code=abc&state=${state}`, s, fakeIdp(log));
    expect(session?.accessToken).toBe("tok");
    const tokenCall = log.find((x) => x.url === discovery.token_endpoint)!;
    const verifier = new URLSearchParams(tokenCall.body).get("code_verifier")!;
    expect(await s256(verifier)).toBe(url.searchParams.get("code_challenge"));
    expect(currentToken(s)).toBe("tok");
    signOut(s);
    expect(currentToken(s)).toBeNull();
  });
  it("rejects a state mismatch, a return without a started sign-in and an issuer mix-up", async () => {
    const s = store();
    await beginSignIn(cfg, s, fakeIdp([]));
    await expect(completeSignIn(cfg, "https://app.invalid/my-land?code=abc&state=forged", s, fakeIdp([]))).rejects.toThrow(/state mismatch/);
    await expect(completeSignIn(cfg, "https://app.invalid/my-land?code=abc&state=x", store(), fakeIdp([]))).rejects.toThrow(/No sign-in/);
    const evil = (async () => new Response(JSON.stringify({ ...discovery, issuer: "https://evil.invalid" }))) as unknown as typeof fetch;
    await expect(beginSignIn(cfg, s, evil)).rejects.toThrow(/different issuer/);
    expect(await completeSignIn(cfg, "https://app.invalid/my-land", s, fakeIdp([]))).toBeNull();
  });
  it("expired or corrupted sessions read as signed out", () => {
    const s = store();
    s.setItem("dala.sync.session", JSON.stringify({ accessToken: "t", expiresAt: 1000 }));
    expect(currentToken(s, () => 10_000)).toBeNull();
    expect(s.getItem("dala.sync.session")).toBeNull();
    s.setItem("dala.sync.session", "{oops");
    expect(currentToken(s)).toBeNull();
  });
});
