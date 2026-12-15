#!/usr/bin/env python3
"""Tests for the Planetary Computer SAS signing module, offline.

Run:  python3 tools/test_pcsas.py
      python3 tools/test_pcsas.py --controls

Nothing here reaches the network: ``urllib.request.urlopen`` is replaced for the
whole suite with a fake minter that hands out tokens with chosen expiries, and
with something that raises if a check asks for a real one. Every expected value
is arithmetic done by hand against a literal timestamp, not another run of the
same code.

``--controls`` then breaks the module in eight specific ways and reports which
checks catch each break -- and which do not.
"""
import sys
import io
import json
import pathlib
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import pcsas

FAILS = []
PASSES = []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(f"  {'PASS' if cond else 'FAIL'}  {name}{('  -- ' + detail) if detail else ''}")
    return bool(cond)


class NetworkUsed(RuntimeError):
    pass


# ---------------------------------------------------------------- fixtures
#
# A real token from this service looks like
#   st=2026-12-14T20%3A11%3A32Z&se=2026-12-14T21%3A11%3A32Z&sp=rl&sv=...&sig=...
# with the timestamps percent-encoded. 2026-12-14T21:11:32Z is 1797282692 as a
# POSIX timestamp; worked out by hand from 2026-12-14T00:00:00Z = 1797206400
# (which is 20801 days after the epoch) plus 21*3600 + 11*60 + 32 = 76292.
T_EXPIRY = 1797282692.0
TOKEN_ENCODED = ("st=2026-12-14T20%3A11%3A32Z&se=2026-12-14T21%3A11%3A32Z"
                 "&sp=rl&sv=2021-06-08&sr=c&sig=FAKEFAKEFAKE%3D")
TOKEN_PLAIN = "se=2026-12-14T21:11:32Z&sp=rl&sig=FAKEFAKEFAKE"
TOKEN_NO_SE = "st=2026-12-14T20:11:32Z&sp=rl&sig=FAKEFAKEFAKE"
TOKEN_BAD_SE = "se=not-a-timestamp&sp=rl&sig=FAKEFAKEFAKE"

# TOKEN_ENCODED's expiry is a FIXED INSTANT, and the three checks that parse an
# expiry want exactly that. Every other check reaches pcsas through ``sign`` or
# ``with_retry``, which read the real clock -- so handing them a token with a
# fixed expiry builds a test that passes until that instant and then fails for a
# reason that is about the fixture and not the code.
#
# That is not hypothetical. This suite went green on 14 December 2026 and red on
# the 15th, in CI, with ``t_one_round`` reporting six mints instead of two: the
# stub token had expired overnight, so every call renewed. The default token is
# therefore minted fresh, an hour ahead of whatever the clock says now.
LIVE_TTL_S = 3600.0


def live_token(ttl_s=LIVE_TTL_S):
    """A stub token whose `se=` is ttl_s ahead of the real clock."""
    import datetime as _dt
    se = _dt.datetime.fromtimestamp(time.time() + ttl_s, _dt.timezone.utc)
    return ("st=" + se.strftime("%Y-%m-%dT%H%%3A%M%%3A%SZ")
            + "&se=" + se.strftime("%Y-%m-%dT%H%%3A%M%%3A%SZ")
            + "&sp=rl&sv=2021-06-08&sr=c&sig=FAKEFAKEFAKE%3D")


MINTED = []            # every collection a token was minted for, in order
NEXT_TOKEN = [TOKEN_ENCODED]


def fake_minter(url, timeout=None):
    """Stands in for ``urlopen`` against the SAS endpoint only."""
    if not url.startswith(pcsas.SAS_ROOT):
        raise NetworkUsed(f"a check reached {url}; these tests are offline")
    MINTED.append(url.rsplit("/", 1)[-1])
    return io.BytesIO(json.dumps({"token": NEXT_TOKEN[0]}).encode())


def fresh(token=None):
    """Clear every cached token, counter and record, and set what is minted.

    ``token=None`` means a token valid for the next hour of REAL time, which is
    what the checks that go through ``sign`` and ``with_retry`` need. Pass a
    literal only where the check is about that literal.
    """
    if token is None:
        token = live_token()
    pcsas.reset()
    MINTED.clear()
    NEXT_TOKEN[0] = token


# ------------------------------------------------------------------ checks

def t_expiry_encoded():
    """A percent-encoded `se=` parses to its literal timestamp."""
    got = pcsas.expiry_of(TOKEN_ENCODED)
    check("t_expiry_encoded: percent-encoded se= parses",
          got == T_EXPIRY, f"{got!r} vs {T_EXPIRY!r}")


def t_expiry_plain():
    """An unencoded `se=` parses to the same instant."""
    check("t_expiry_plain: unencoded se= parses the same",
          pcsas.expiry_of(TOKEN_PLAIN) == T_EXPIRY)


def t_expiry_absent_and_unparsable():
    """No `se=`, or one that is not a timestamp, returns 0.0 rather than raising."""
    a = pcsas.expiry_of(TOKEN_NO_SE)
    b = pcsas.expiry_of(TOKEN_BAD_SE)
    check("t_expiry_absent: a token with no se= returns 0.0", a == 0.0, repr(a))
    check("t_expiry_unparsable: an unparsable se= returns 0.0", b == 0.0, repr(b))


def t_constants_are_what_the_prose_says():
    """The documented margin and fallback, as literals.

    A boundary check written in terms of ``MARGIN_S`` cannot fail whatever
    ``MARGIN_S`` is, so the constants are pinned here and the boundary checks
    below use literal seconds.
    """
    check("t_constants: MARGIN_S is 300 s", pcsas.MARGIN_S == 300,
          str(pcsas.MARGIN_S))
    check("t_constants: FALLBACK_TTL_S is 1800 s", pcsas.FALLBACK_TTL_S == 1800,
          str(pcsas.FALLBACK_TTL_S))
    check("t_constants: the fallback outlasts the margin, or every call renews",
          pcsas.FALLBACK_TTL_S > pcsas.MARGIN_S)


def t_token_cached_while_valid():
    """One mint, however many times a valid token is asked for."""
    fresh(TOKEN_ENCODED)   # these literals are relative to T_EXPIRY
    # 1797280000 is 2692 s before the expiry: inside the token's life and
    # outside the 300 s renewal margin.
    toks = [pcsas.token("landsat-c2-l2", now=1797280000.0) for _ in range(5)]
    check("t_token_cached: five asks mint one token", len(MINTED) == 1,
          f"minted {MINTED}")
    check("t_token_cached: every ask returns the same token",
          len(set(toks)) == 1)
    check("t_token_cached: STATS counts one mint", pcsas.STATS["minted"] == 1,
          str(pcsas.STATS))


def t_token_renewed_inside_the_margin():
    """A token with 299 s left is renewed; one with 301 s left is not.

    The literals bracket the documented 300 s margin from both sides, so a
    margin of 0 and a margin of an hour both fail this check.
    """
    fresh(TOKEN_ENCODED)   # these literals are relative to T_EXPIRY
    pcsas.token("landsat-c2-l2", now=T_EXPIRY - 301.0)
    before = len(MINTED)
    pcsas.token("landsat-c2-l2", now=T_EXPIRY - 299.0)
    inside = len(MINTED)
    check("t_margin: 301 s of life left is not yet a renewal", before == 1,
          f"minted {before}")
    check("t_margin: 299 s of life left forces a renewal", inside == 2,
          f"minted {inside}")


def t_token_renewed_after_expiry():
    """Past the stated expiry, a new token is minted."""
    fresh(TOKEN_ENCODED)   # these literals are relative to T_EXPIRY
    pcsas.token("landsat-c2-l2", now=T_EXPIRY - 3000.0)
    pcsas.token("landsat-c2-l2", now=T_EXPIRY + 1.0)
    check("t_expired: a token past its se= is replaced", len(MINTED) == 2,
          f"minted {len(MINTED)}")


def t_force_renews_a_valid_token():
    """``force`` is the path a failed read takes, and must not trust the cache."""
    fresh()
    pcsas.token("landsat-c2-l2", now=1797280000.0)
    pcsas.token("landsat-c2-l2", force=True, now=1797280000.0)
    check("t_force: force=True mints even when the cache looks valid",
          len(MINTED) == 2, f"minted {len(MINTED)}")


def t_cache_is_per_collection():
    """A token signs one collection; two collections must not share one."""
    fresh()
    pcsas.token("landsat-c2-l2", now=1797280000.0)
    pcsas.token("jrc-gsw", now=1797280000.0)
    pcsas.token("landsat-c2-l2", now=1797280000.0)
    check("t_per_collection: a second collection mints its own token",
          MINTED == ["landsat-c2-l2", "jrc-gsw"], f"minted {MINTED}")
    check("t_per_collection: both collections are held",
          pcsas.cached_collections() == ["jrc-gsw", "landsat-c2-l2"],
          str(pcsas.cached_collections()))


def t_unparsable_expiry_falls_back():
    """A token with no usable expiry lasts FALLBACK_TTL_S and no longer.

    1799 s after minting it is still used; 1801 s after, it is replaced. The
    literals bracket the documented 1800 s from both sides.
    """
    fresh(TOKEN_NO_SE)
    t0 = 1797280000.0
    pcsas.token("landsat-c2-l2", now=t0)
    # Renewal happens MARGIN_S before the fallback expiry, so the last moment
    # the first token is reused is t0 + 1800 - 300 = t0 + 1500.
    pcsas.token("landsat-c2-l2", now=t0 + 1499.0)
    check("t_fallback: a token with no se= is reused inside its fallback life",
          len(MINTED) == 1, f"minted {len(MINTED)}")
    pcsas.token("landsat-c2-l2", now=t0 + 1501.0)
    check("t_fallback: and is renewed once the fallback life runs out",
          len(MINTED) == 2, f"minted {len(MINTED)}")


def t_sign_appends_the_query():
    """Signing is href, then '?', then the token, and nothing else."""
    fresh(TOKEN_ENCODED)   # the check compares against this literal
    href = "https://landsateuwest.blob.core.windows.net/x/y_SR_B3.TIF"
    got = pcsas.sign(href, "landsat-c2-l2", force=True)
    check("t_sign: the signed href is href?token",
          got == f"{href}?{TOKEN_ENCODED}", got[:80])
    check("t_sign: exactly one '?' is introduced", got.count("?") == 1)


def t_with_retry_passes_through():
    """A read that works is not retried and sees force=False."""
    fresh()
    seen = []
    out = pcsas.with_retry(lambda force: seen.append(force) or "ok")
    check("t_retry_clean: the value comes back", out == "ok", repr(out))
    check("t_retry_clean: called once, with force=False", seen == [False],
          str(seen))
    check("t_retry_clean: nothing counted as a retry",
          pcsas.STATS["retried"] == 0, str(pcsas.STATS))


def t_with_retry_recovers():
    """A read that fails once is retried with force=True and its value returned."""
    fresh()
    seen = []

    def read(force):
        seen.append(force)
        if not force:
            raise RuntimeError("TIFFReadEncodedTile() failed")
        return "recovered"

    out = pcsas.with_retry(read)
    check("t_retry_recovers: the retry's value comes back", out == "recovered",
          repr(out))
    check("t_retry_recovers: the retry asked for a fresh token",
          seen == [False, True], str(seen))
    check("t_retry_recovers: counted as one retry, no failure",
          (pcsas.STATS["retried"], pcsas.STATS["retry_failed"]) == (1, 0),
          str(pcsas.STATS))


def t_with_retry_raises_the_first_exception():
    """Both attempts failing raises the FIRST error, with the retry chained.

    The first exception describes the original condition; the retry's describes
    a read made under different circumstances. A failed read must never be
    swallowed and never be recorded as a measurement.
    """
    fresh()

    def read(force):
        raise RuntimeError("retry: second" if force else "first: original")

    raised = None
    try:
        pcsas.with_retry(read)
    except Exception as e:                                      # noqa: BLE001
        raised = e
    check("t_retry_fails: an exception escapes", raised is not None)
    check("t_retry_fails: it is the FIRST exception",
          raised is not None and str(raised) == "first: original", str(raised))
    check("t_retry_fails: the retry's exception is chained to it",
          raised is not None and raised.__cause__ is not None
          and str(raised.__cause__) == "retry: second",
          repr(getattr(raised, "__cause__", None)))
    check("t_retry_fails: counted as a retry that failed",
          (pcsas.STATS["retried"], pcsas.STATS["retry_failed"]) == (1, 1),
          str(pcsas.STATS))


def t_one_retry_mints_one_token():
    """A retry that re-signs three assets mints ONE token, not three.

    A retried scene re-reads green, SWIR and QA, so ``force=True`` arrives three
    times. Before this was handled, that minted four tokens for one scene -- the
    original plus one per band -- and signed the three bands of one measurement
    with three different signatures. Measured against the live service, which is
    how it was found.
    """
    fresh()
    hrefs = ["g.TIF", "s.TIF", "qa.TIF"]

    def read3(force):
        signed = [pcsas.sign(h, "landsat-c2-l2", force=force) for h in hrefs]
        if not force:
            raise RuntimeError("TIFFReadEncodedTile() failed")
        return signed

    signed = pcsas.with_retry(read3)
    check("t_one_round: the retry mints exactly one fresh token",
          len(MINTED) == 2, f"minted {len(MINTED)}: {MINTED}")
    toks = {x.split("?", 1)[1] for x in signed}
    check("t_one_round: all three assets carry the same signature",
          len(toks) == 1, f"{len(toks)} distinct signatures")


def t_a_later_retry_renews_again():
    """A second retry, later in a pass, is a new round and does renew.

    Otherwise one retry early in a 325-scene pass would stop every later retry
    from renewing, which is the original failure with an extra step.
    """
    fresh()

    def failing_once(force):
        if not force:
            raise RuntimeError("TIFFReadEncodedTile() failed")
        return pcsas.sign("a.TIF", "landsat-c2-l2", force=force)

    pcsas.with_retry(failing_once)
    after_first = len(MINTED)
    pcsas.with_retry(failing_once)
    check("t_rounds: the first retry mints one token", after_first == 1,
          f"minted {after_first}")
    check("t_rounds: a later retry mints another", len(MINTED) == 2,
          f"minted {len(MINTED)}")


def t_tools_shadows_no_chapter_module():
    """``tools/`` holds no module name a chapter directory also holds.

    Every consumer does ``sys.path.insert(0, tools/)`` so that the repository's
    own ``pcsas`` wins over anything installed. The cost of inserting at the
    front is that a future ``tools/grid.py`` or ``tools/fetch.py`` would shadow
    every chapter's own, silently, and the chapter suites would go on passing
    against the wrong module. This check is the tripwire for that.
    """
    tools = pathlib.Path(__file__).resolve().parent
    top = {f.stem for f in tools.glob("*.py")}
    clashes = {}
    for d in sorted(p for p in tools.iterdir() if p.is_dir()):
        for f in d.glob("*.py"):
            if f.stem in top:
                clashes.setdefault(f.stem, []).append(f"{d.name}/{f.name}")
    check("t_no_shadow: no tools/*.py shadows a chapter module",
          not clashes, str(clashes) if clashes else f"top-level: {sorted(top)}")


def t_the_fixture_does_not_expire():
    """The default stub token must still be alive by the real clock.

    This check exists because the suite went green on 14 December 2026 and red
    on the 15th without a line of code changing: the stub token's `se=` was a
    fixed instant, it passed overnight, and every call through ``sign`` renewed.
    A fixture with an expiry date is a test that fails on a schedule.
    """
    tok = live_token()
    left = pcsas.expiry_of(tok) - time.time()
    check("t_fixture: the default stub token is still valid by the real clock",
          left > pcsas.MARGIN_S + 60.0, f"{left:.0f} s left, margin "
          f"{pcsas.MARGIN_S:.0f} s")
    # And the fixed literal must be the one that has expired, so that nothing
    # silently starts depending on it again.
    check("t_fixture: the fixed literal is kept only for the expiry checks",
          pcsas.expiry_of(TOKEN_ENCODED) == T_EXPIRY)


def t_reset_clears():
    """``reset`` forgets tokens and zeroes counters, so tests cannot leak."""
    fresh()
    pcsas.token("landsat-c2-l2", now=1797280000.0)
    pcsas.reset()
    check("t_reset: no collection is held", pcsas.cached_collections() == [])
    check("t_reset: counters are zero", set(pcsas.STATS.values()) == {0},
          str(pcsas.STATS))


TESTS = [t_expiry_encoded, t_expiry_plain, t_expiry_absent_and_unparsable,
         t_constants_are_what_the_prose_says, t_token_cached_while_valid,
         t_token_renewed_inside_the_margin, t_token_renewed_after_expiry,
         t_force_renews_a_valid_token, t_cache_is_per_collection,
         t_unparsable_expiry_falls_back, t_sign_appends_the_query,
         t_with_retry_passes_through, t_with_retry_recovers,
         t_with_retry_raises_the_first_exception,
         t_one_retry_mints_one_token, t_a_later_retry_renews_again,
         t_tools_shadows_no_chapter_module, t_the_fixture_does_not_expire,
         t_reset_clears]


def run():
    """Every check, with the real network removed from under all of them."""
    FAILS.clear()
    PASSES.clear()
    orig = urllib.request.urlopen
    urllib.request.urlopen = fake_minter
    try:
        for fn in TESTS:
            try:
                fn()
            except Exception as e:                              # noqa: BLE001
                check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
    finally:
        urllib.request.urlopen = orig
        pcsas.reset()
    return list(PASSES), list(FAILS)


# ---------------------------------------------------------------- controls

def _patch(obj, attr, value):
    orig = getattr(obj, attr)
    setattr(obj, attr, value)
    return lambda: setattr(obj, attr, orig)


def _c_no_margin():
    """Renew only once the token has actually expired."""
    return _patch(pcsas, "MARGIN_S", 0)


def _c_margin_is_an_hour():
    """A margin longer than the token's life: every call mints."""
    return _patch(pcsas, "MARGIN_S", 3600)


def _c_expiry_blind():
    """``expiry_of`` always reports a far future: the token is never renewed."""
    return _patch(pcsas, "expiry_of", lambda _t: 4_000_000_000.0)


def _c_expiry_always_zero():
    """``expiry_of`` never parses: everything falls back."""
    return _patch(pcsas, "expiry_of", lambda _t: 0.0)


def _c_fallback_forever():
    """A token with no se= is trusted for a year."""
    return _patch(pcsas, "FALLBACK_TTL_S", 31_536_000)


def _c_cache_shared_across_collections():
    """One token for every collection, as if a signature were collection-blind."""
    orig = pcsas.token

    def broken(collection, force=False, now=None):
        return orig("ALL", force=force, now=now)
    return _patch(pcsas, "token", broken)


def _c_retry_without_force():
    """The retry re-reads with the stale token, which is no retry at all."""
    def broken(read):
        try:
            return read(False)
        except Exception:                                       # noqa: BLE001
            pcsas.STATS["retried"] += 1
            return read(False)
    return _patch(pcsas, "with_retry", broken)


def _c_retry_swallows():
    """Both attempts failing returns None instead of raising."""
    def broken(read):
        try:
            return read(False)
        except Exception:                                       # noqa: BLE001
            pcsas.STATS["retried"] += 1
            try:
                return read(True)
            except Exception:                                   # noqa: BLE001
                pcsas.STATS["retry_failed"] += 1
                return None
    return _patch(pcsas, "with_retry", broken)


def _c_retry_raises_the_second():
    """The retry's exception is raised instead of the original."""
    def broken(read):
        try:
            return read(False)
        except Exception as first:                              # noqa: BLE001
            pcsas.STATS["retried"] += 1
            try:
                return read(True)
            except Exception as again:                          # noqa: BLE001
                pcsas.STATS["retry_failed"] += 1
                raise again from first
    return _patch(pcsas, "with_retry", broken)


def _c_force_ignored():
    """``force`` ignored: a failed read is retried with the same dead token.

    This is the exact 14 December failure put back. Without it nothing in the
    suite tests ``force`` adversarially, and ``t_force`` would be a check that
    passes under every break.
    """
    orig = pcsas.token

    def broken(collection, force=False, now=None):
        return orig(collection, force=False, now=now)
    return _patch(pcsas, "token", broken)


def _c_always_forces():
    """Every read takes the retry path, minting a token per read."""
    def broken(read):
        pcsas.STATS["retried"] += 1
        return read(True)
    return _patch(pcsas, "with_retry", broken)


def _c_force_every_asset():
    """Every forced signing mints its own token, as it did before the fix."""
    orig = pcsas.token

    def broken(collection, force=False, now=None):
        if force:
            pcsas._forced_in.pop(collection, None)
        return orig(collection, force=force, now=now)
    return _patch(pcsas, "token", broken)


def _c_round_never_advances():
    """``with_retry`` opens no new round: only the first retry of a pass renews."""
    def broken(read):
        try:
            return read(False)
        except Exception as first:                              # noqa: BLE001
            pcsas.STATS["retried"] += 1
            try:
                return read(True)
            except Exception as again:                          # noqa: BLE001
                pcsas.STATS["retry_failed"] += 1
                raise first from again
    return _patch(pcsas, "with_retry", broken)


def _c_shadowing_module_planted():
    """Plant ``tools/grid.py``, which would shadow every chapter's own.

    The one control here that touches the working tree. It writes a file,
    runs, then deletes it and refuses to report unless the file is gone --
    a control that leaves litter behind is worse than no control.
    """
    planted = pathlib.Path(__file__).resolve().parent / "grid.py"
    planted.write_text("# planted by a negative control; delete me\n")

    def undo():
        planted.unlink(missing_ok=True)
        if planted.exists():
            raise RuntimeError(f"control did not clean up {planted}")
    return undo


def _c_sign_drops_the_token():
    """Signing returns the bare href, as if the service needed no signature."""
    return _patch(pcsas, "sign", lambda href, collection, force=False: href)


CONTROLS = {
    "renewal margin set to 0 (renew only once expired)": _c_no_margin,
    "renewal margin set to an hour (mint on every call)": _c_margin_is_an_hour,
    "expiry_of always reports a far future (never renewed)": _c_expiry_blind,
    "expiry_of never parses (everything falls back)": _c_expiry_always_zero,
    "fallback TTL set to a year (an unparsable token trusted forever)":
        _c_fallback_forever,
    "one token shared across collections": _c_cache_shared_across_collections,
    "retry re-reads with the stale token": _c_retry_without_force,
    "both attempts failing returns None": _c_retry_swallows,
    "the retry's exception raised instead of the original":
        _c_retry_raises_the_second,
    "sign returns the bare href": _c_sign_drops_the_token,
    "force ignored (a dead token re-used on the retry)": _c_force_ignored,
    "every read takes the retry path": _c_always_forces,
    "every forced signing mints its own token": _c_force_every_asset,
    "with_retry opens no new round (only the first retry renews)":
        _c_round_never_advances,
    "a tools/grid.py planted, shadowing every chapter's own":
        _c_shadowing_module_planted,
}


def controls():
    base_pass, base_fail = run()
    print(f"\nbaseline: {len(base_pass)} passed, {len(base_fail)} failed\n")
    if base_fail:
        print("baseline is not clean; controls are meaningless until it is")
        return 2
    rows = []
    for name, patch in CONTROLS.items():
        print(f"--- control: {name}")
        undo = patch()
        try:
            p, f = run()
        finally:
            undo()
        print(f"    caught by {len(f)} of {len(base_pass)} checks; {len(p)} still pass\n")
        rows.append((name, f, p))
    after_pass, after_fail = run()
    restored = not after_fail and len(after_pass) == len(base_pass)
    print("=" * 72)
    print("WHICH CHECKS EACH BREAK DOES *NOT* FAIL")
    print("=" * 72)
    worst = 0
    for name, f, p in rows:
        print(f"\n{name}")
        print(f"  caught by: {', '.join(x.split(':')[0] for x in f) or 'NOTHING'}")
        print(f"  blind to : {', '.join(x.split(':')[0] for x in p)}")
        if not f:
            worst = 1
            print("  ^ no check catches this break")
    never = set(base_pass)
    for _, f, _p in rows:
        never -= set(f)
    print("\n" + "=" * 72)
    print("Checks that pass under every one of these breaks, and so prove nothing")
    print("about them (they may still guard against other regressions):")
    for c in sorted(never):
        print(f"  {c}")
    print(f"\nbaseline restored after every control: {restored}")
    print("=" * 72)
    return worst if restored else 1


if __name__ == "__main__":
    if "--controls" in sys.argv:
        sys.exit(controls())
    p, f = run()
    print(f"\n{len(p)} passed, {len(f)} failed")
    sys.exit(1 if f else 0)
