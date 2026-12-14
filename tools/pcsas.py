"""Signing Planetary Computer asset hrefs with a token that does not outlive a run.

Microsoft's Planetary Computer serves Landsat, Sentinel and JRC assets from
Azure blob storage, and an asset href is only readable once a **shared access
signature** has been appended to it. The signature is handed out, without a key,
by ``/api/sas/v1/token/{collection}``.

It is short-lived. On 14 December 2026 the chapter-nine pipeline fetched one
token at the start of a pass over 325 scenes, cached it for the life of the
process, and **died at scene 141** -- every read from that point on failing with
``TIFFReadEncodedTile() failed``, which reads as a corrupt asset and is not one.
Nothing in the error names authentication, so the diagnosis cost more than the
fix. This module exists so that no pipeline here has to make that diagnosis
twice.

Three things it does, which a plain ``json.load(urlopen(SAS))["token"]`` does not:

1. **Parses the token's own stated expiry** (its ``se=`` field) and renews
   ``MARGIN_S`` seconds ahead of it, rather than trusting a guess about how long
   a token lasts. A token with no parsable ``se=`` is treated as lasting
   ``FALLBACK_TTL_S``, which is deliberately shorter than any observed lifetime.
2. **Retries a failed read once with a freshly minted token**, because an expired
   signature is indistinguishable from a corrupt asset until you try again with
   a good one. If the retry fails too, the *original* exception is raised, with
   the retry's chained to it -- a failed read is never recorded as a
   measurement, and never silently swallowed.
3. **Counts what it did.** ``STATS`` carries the number of tokens minted, reads
   retried, and retries that still failed, so a pipeline can report "14 of 325
   reads needed a fresh token" instead of leaving it invisible.

Caching is per collection, because a token signs one collection's assets only.

Usage, from a pipeline in ``tools/<chapter>/``::

    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
    from pcsas import sign, with_retry

    def band(name, force=False):
        with rasterio.open(sign(a[name]["href"], COLLECTION, force=force)) as ds:
            ...

    green, swir, qa = with_retry(lambda force: (band("green", force),
                                                band("swir16", force),
                                                band("qa_pixel", force)))

``with_retry`` takes a callable of one argument, ``force``, and must be given
*every* read whose failure a fresh token could fix -- a partial group of bands
re-read with a new token and the rest kept from the old one would leave part of
one measurement signed by a token already known to be dead.

Because the retry re-reads every asset, ``force=True`` arrives once per asset.
It mints **one** token per retry all the same, not one per asset: see ``_round``.
"""
import datetime as dt
import json
import time
import urllib.parse
import urllib.request

SAS_ROOT = "https://planetarycomputer.microsoft.com/api/sas/v1/token"

#: Renew this many seconds before the token's stated expiry. Five minutes is
#: longer than any single windowed scene read measured here (about 5.5 s for
#: three bands over a 5.3 Mpx window), so a token that passes this test will
#: outlive the read it is about to sign.
MARGIN_S = 300

#: How long a token with no parsable ``se=`` is assumed to last. Shorter than
#: any lifetime observed from this service, so an unparsable token costs extra
#: round trips rather than a dead pass.
FALLBACK_TTL_S = 1800

#: Seconds allowed for the token request itself.
TIMEOUT_S = 60

STATS = {"minted": 0, "retried": 0, "retry_failed": 0}

# collection -> (token, expiry as a POSIX timestamp)
_cache = {}

# A retry re-reads *every* asset of one measurement, so ``force=True`` arrives
# once per asset -- three times for a green/SWIR/QA scene. Taken literally that
# mints three tokens and signs the three bands of one scene with three different
# signatures, which is three round trips for no gain and contradicts what this
# module promises. So a retry opens a *round*, and the first forced renewal in a
# round is the only one: the rest of that round's assets are signed by the token
# it minted. Measured before the fix: one retried scene minted four tokens.
_round = 0
_forced_in = {}         # collection -> the round its token was last forced in


def expiry_of(token):
    """The ``se=`` expiry in a SAS token, as a POSIX timestamp, or 0.0.

    Returns 0.0 rather than raising when the field is absent or unparsable, so
    that a change in the service's token format degrades to "renew often"
    instead of to a crash.
    """
    for part in str(token).split("&"):
        if part.startswith("se="):
            raw = urllib.parse.unquote(part[3:])
            try:
                return dt.datetime.fromisoformat(
                    raw.replace("Z", "+00:00")).timestamp()
            except ValueError:
                return 0.0
    return 0.0


def _fetch(collection):
    url = f"{SAS_ROOT}/{collection}"
    tok = json.load(urllib.request.urlopen(url, timeout=TIMEOUT_S))["token"]
    STATS["minted"] += 1
    return tok


def token(collection, force=False, now=None):
    """A valid SAS token for ``collection``, minting a new one when needed.

    ``force`` discards the cached token even if it still looks valid; that is
    the path a failed read takes. ``now`` is injectable so that the expiry
    arithmetic can be tested without waiting.
    """
    t = time.time() if now is None else now
    cached = _cache.get(collection)
    if force and _forced_in.get(collection) == _round:
        # Already renewed for this retry; the fresh token stands.
        force = False
    if force or cached is None or t > cached[1] - MARGIN_S:
        tok = _fetch(collection)
        exp = expiry_of(tok) or (t + FALLBACK_TTL_S)
        _cache[collection] = (tok, exp)
        if force:
            _forced_in[collection] = _round
    return _cache[collection][0]


def sign(href, collection, force=False):
    """``href`` with a valid signature for ``collection`` appended."""
    return f"{href}?{token(collection, force=force)}"


def with_retry(read):
    """``read(force=False)``, retried once with ``force=True`` if it raises.

    The first exception is the one re-raised if the retry fails too, because it
    is the one that describes the original condition; the retry's is chained to
    it. A read that succeeds only on the retry is counted in ``STATS``.
    """
    global _round
    try:
        return read(False)
    except Exception as first:                                  # noqa: BLE001
        STATS["retried"] += 1
        _round += 1
        try:
            return read(True)
        except Exception as again:                              # noqa: BLE001
            STATS["retry_failed"] += 1
            raise first from again


def reset():
    """Forget every cached token and zero the counters. For tests."""
    global _round
    _cache.clear()
    _forced_in.clear()
    _round = 0
    for k in STATS:
        STATS[k] = 0


def cached_collections():
    """The collections currently holding a token. For tests and reporting."""
    return sorted(_cache)
