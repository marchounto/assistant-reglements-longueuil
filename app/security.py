"""Authentification par mot de passe et limitation de débit (rate limit) par IP."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.config import Settings, get_settings


class InMemoryRateLimiter:
    """Limiteur à fenêtre glissante (60 secondes) par adresse IP client."""

    def __init__(self, window_seconds: int = 60) -> None:
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client_key: str, max_requests: int) -> None:
        now = time.monotonic()
        bucket = self._hits[client_key]
        cutoff = now - self._window
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(self._window - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Limite de {max_requests} questions par minute atteinte. "
                    f"Réessayez dans {retry_after} s."
                ),
                headers={"Retry-After": str(retry_after)},
            )
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = InMemoryRateLimiter(window_seconds=60)


def _extract_password(request: Request) -> str:
    header_pwd = request.headers.get("X-App-Password", "").strip()
    if header_pwd:
        return header_pwd
    auth = request.headers.get("Authorization", "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return ""


def verify_access(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Vérifie le mot de passe de démo et applique le rate limit par IP."""
    provided = _extract_password(request)
    expected = settings.app_password.strip()
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="APP_PASSWORD non configuré sur le serveur (.env).",
        )
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Mot de passe requis ou invalide.",
        )

    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else "unknown")
    rate_limiter.check(client_ip, max_requests=settings.rate_limit_per_minute)
