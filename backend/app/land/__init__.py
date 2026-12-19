"""Phase 5: optional accounts and server storage for My Land (development flag, off by default).

Local-only use stays the default. Nothing here runs unless the server sets DALA_LAND_SYNC=1, a
database URL and an OpenID Connect issuer; otherwise every /land route answers 503
``sync_unavailable`` (fail closed).
"""
