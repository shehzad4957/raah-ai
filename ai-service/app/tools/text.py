"""Deterministic text and URL normalization shared by discovery, extraction and verification."""

import hashlib
import re
import unicodedata
from urllib.parse import urlsplit, urlunsplit

_WHITESPACE = re.compile(r"\s+")
_REPEATED_SLASHES = re.compile(r"/{2,}")


def normalize_text(text: str) -> str:
    """NFKC (turns non-breaking spaces and compatibility characters into plain forms) and collapse whitespace."""
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFKC", text)).strip()


def canonical_url(url: str) -> str:
    """Stable form for duplicate detection: lower-case scheme/host, no fragment, no default port, no trailing slash (except root)."""
    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    port = parts.port
    netloc = host if port in (None, 80 if scheme == "http" else 443) else f"{host}:{port}"
    path = _REPEATED_SLASHES.sub("/", parts.path or "/")  # HEC writes links as https://www.hec.gov.pk//english/...
    if len(path) > 1:
        path = path.rstrip("/")
    return urlunsplit((scheme, netloc, path, parts.query, ""))


def sha256_hex(data: bytes | str) -> str:
    return hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()


def url_hash(url: str) -> str:
    return sha256_hex(canonical_url(url))
