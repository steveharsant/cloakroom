"""Output redaction: scrub a secret, and common encodings of it, from bytes.

Redaction is a safety net, not the security boundary: the command allowlist
is what stops deliberate disguises (rev, split, xor...). This module catches
the accidental leaks — verbose logs, echoed headers, encoded tokens in URLs.
"""

from __future__ import annotations

import base64
import binascii
import json
import urllib.parse

MARK = b"***REDACTED***"
# Encoded fragments shorter than this would redact innocent output.
MIN_FRAGMENT = 6


def _b64_fragments(secret: bytes) -> set[bytes]:
    """Base64 substrings that appear whenever `secret` is base64-encoded
    inside a larger blob, at any of the three byte alignments."""
    out = set()
    n = len(secret)
    for enc in (base64.b64encode, base64.urlsafe_b64encode):
        for k in range(3):
            blob = enc(b"\0" * k + secret + b"\0\0")
            start = -(-8 * k // 6)  # ceil: first char fully inside the secret
            end = (8 * (k + n)) // 6  # floor: last char fully inside the secret
            frag = blob[start:end]
            if len(frag) >= MIN_FRAGMENT:
                out.add(frag)
    return out


def variants(secret: bytes) -> list[bytes]:
    """Every form of `secret` we redact, longest first."""
    if not secret:
        return []
    v = {secret, secret[::-1]}
    v |= _b64_fragments(secret)
    v.add(binascii.hexlify(secret))
    v.add(binascii.hexlify(secret).upper())
    try:
        text = secret.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        v.add(urllib.parse.quote(text, safe="").encode())
        v.add(urllib.parse.quote_plus(text, safe="").encode())
        v.add(json.dumps(text)[1:-1].encode())
        v.add(json.dumps(text, ensure_ascii=False)[1:-1].encode())
    v = {x for x in v if x and (x == secret or len(x) >= MIN_FRAGMENT)}
    return sorted(v, key=len, reverse=True)


class Redactor:
    def __init__(self, secrets: list[bytes]):
        pats: set[bytes] = set()
        for s in secrets:
            pats.update(variants(s))
        self.patterns = sorted(pats, key=len, reverse=True)

    def __call__(self, data: bytes) -> tuple[bytes, int]:
        count = 0
        for p in self.patterns:
            hits = data.count(p)
            if hits:
                count += hits
                data = data.replace(p, MARK)
        return data, count
