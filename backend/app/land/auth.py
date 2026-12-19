"""Standards-based authentication adapter: OpenID Connect ID/access tokens (JWT) verified against
the issuer's JSON Web Key Set. DALA never sees or stores passwords.

Configuration (all required to enable sync):
  DALA_AUTH_ISSUER     exact ``iss`` value
  DALA_AUTH_AUDIENCE   exact ``aud`` value (the API's client id)
  DALA_AUTH_JWKS_URL   https URL of the issuer's JWKS
Development and tests only:
  DALA_AUTH_TEST_JWKS  inline JWKS JSON for locally generated test identities. Refused whenever
                       DALA_ENV is "production" or unset, so simulated identities can never
                       authenticate in production.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass

import jwt

ALGORITHMS = ["RS256", "ES256"]
LEEWAY_S = 30


class AuthError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Identity:
    issuer: str
    subject: str


@dataclass
class AuthConfig:
    issuer: str
    audience: str
    jwks_url: str | None = None
    test_jwks: dict | None = None

    @staticmethod
    def from_env() -> "AuthConfig | None":
        iss, aud = os.environ.get("DALA_AUTH_ISSUER"), os.environ.get("DALA_AUTH_AUDIENCE")
        url, test = os.environ.get("DALA_AUTH_JWKS_URL"), os.environ.get("DALA_AUTH_TEST_JWKS")
        env = os.environ.get("DALA_ENV", "production")
        if not iss or not aud:
            return None
        if test:
            if env not in ("development", "test"):
                raise AuthError("test_identities_forbidden", "test identities are refused outside development and test")
            return AuthConfig(iss, aud, test_jwks=json.loads(test))
        if url:
            if not url.startswith("https://"):
                raise AuthError("insecure_jwks", "the JWKS URL must use https")
            return AuthConfig(iss, aud, jwks_url=url)
        return None


class Verifier:
    def __init__(self, cfg: AuthConfig):
        self.cfg = cfg
        self._client = jwt.PyJWKClient(cfg.jwks_url, cache_keys=True, lifespan=600) if cfg.jwks_url else None
        self._keys = {k["kid"]: jwt.PyJWK(k) for k in (cfg.test_jwks or {}).get("keys", [])} if cfg.test_jwks else {}

    def _key(self, token: str):
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as e:
            raise AuthError("invalid_token", "malformed token") from e
        if header.get("alg") not in ALGORITHMS:
            raise AuthError("invalid_token", "unsupported algorithm")
        if self._client is not None:
            try:
                return self._client.get_signing_key_from_jwt(token).key
            except jwt.PyJWTError as e:
                raise AuthError("invalid_token", "unknown signing key") from e
        k = self._keys.get(header.get("kid"))
        if k is None:
            raise AuthError("invalid_token", "unknown signing key")
        return k.key

    def verify(self, authorization: str | None) -> Identity:
        if not authorization or not authorization.startswith("Bearer "):
            raise AuthError("signed_out", "sign in to use cloud sync")
        token = authorization[7:].strip()
        try:
            claims = jwt.decode(token, self._key(token), algorithms=ALGORITHMS, audience=self.cfg.audience, issuer=self.cfg.issuer,
                                leeway=LEEWAY_S, options={"require": ["exp", "iat", "iss", "aud", "sub"]})
        except jwt.ExpiredSignatureError as e:
            raise AuthError("session_expired", "your session has expired; sign in again") from e
        except jwt.PyJWTError as e:
            raise AuthError("invalid_token", "the sign-in token was not accepted") from e
        sub = claims["sub"]
        if not isinstance(sub, str) or not 0 < len(sub) <= 255:
            raise AuthError("invalid_token", "bad subject")
        return Identity(claims["iss"], sub)
