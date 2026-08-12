#!/usr/bin/env python
"""Build a YouTube Music playlist from a text recipe.

Claude curates the tracklist in chat (no API key), writes it into a recipe file,
then this script resolves each "Artist - Title" to a YouTube Music track and
creates the playlist in your account via ytmusicapi.

Self-bootstrapping: installs `ytmusicapi` on first run if it's missing.

Usage
-----
    # Safe first pass: resolve + report only, touches nothing, no auth needed.
    python build_playlist.py <recipe.md> --dry-run

    # For real: create the playlist in YouTube Music.
    python build_playlist.py <recipe.md>

Login file
----------
Resolved in this order:
  1. --auth PATH
  2. $MIXTAPED_YTMUSIC_AUTH
  3. ~/.claude/mixtaped/ytmusic_auth.json
  4. ./secrets/ytmusic_auth.json

Create it once with:  ytmusicapi browser --file ~/.claude/mixtaped/ytmusic_auth.json

Recipe format (Markdown, human-editable)
-----------------------------------------
    # Playlist Name

    ## Vibe
    A sentence or two describing the feel. (used as the playlist description)

    ## Tracks
    Artist - Title
    Artist - Title
    ...

Anything else (## Preferences, notes) is ignored -- it is for you and Claude.
Track lines split on the first " - ", " -- ", or " -- " (hyphen / en / em dash).
"""
from __future__ import annotations

import argparse
import difflib
import os
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field


# --- dependency bootstrap --------------------------------------------------


def _ensure_ytmusicapi():
    try:
        import ytmusicapi  # noqa: F401
        return
    except ImportError:
        pass
    print("Installing ytmusicapi (first run on this machine)...", file=sys.stderr)
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install", "--quiet", "ytmusicapi"]
        )
        return
    except subprocess.CalledProcessError:
        pass
    # Homebrew/Debian Pythons refuse to install into themselves (PEP 668), so
    # keep our own venv and hand the run over to it.
    venv = os.path.expanduser("~/.claude/mixtaped/venv")
    py = os.path.join(venv, "Scripts" if os.name == "nt" else "bin",
                      "python.exe" if os.name == "nt" else "python")
    if not os.path.exists(py):
        print(f"  this Python is externally managed; using a venv at {venv}", file=sys.stderr)
        subprocess.check_call([sys.executable, "-m", "venv", venv])
    subprocess.check_call([py, "-m", "pip", "install", "--quiet", "ytmusicapi"])
    os.execv(py, [py, os.path.abspath(__file__)] + sys.argv[1:])


# --- login file resolution -------------------------------------------------


def _auth_candidates() -> list[str]:
    home = os.path.expanduser("~")
    out: list[str] = []
    env = os.environ.get("MIXTAPED_YTMUSIC_AUTH")
    if env:
        out.append(env)
    out.append(os.path.join(home, ".claude", "mixtaped", "ytmusic_auth.json"))
    out.append(os.path.join("secrets", "ytmusic_auth.json"))
    return out


def resolve_auth(explicit: str | None) -> str | None:
    if explicit:
        return explicit
    for path in _auth_candidates():
        if path and os.path.exists(path):
            return path
    return None


# --- recipe parsing --------------------------------------------------------

_SEPARATORS = (" — ", " – ", " - ")  # em dash, en dash, hyphen


@dataclass
class Recipe:
    name: str
    description: str
    tracks: list[tuple[str, str]] = field(default_factory=list)  # (artist, title)


def parse_recipe(path: str) -> Recipe:
    with open(path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    name = os.path.splitext(os.path.basename(path))[0]
    name_set = False
    section = None
    vibe_lines: list[str] = []
    tracks: list[tuple[str, str]] = []

    for raw in lines:
        line = raw.strip()
        if line.startswith("# ") and not line.startswith("## ") and not name_set:
            name = line[2:].strip()
            name_set = True
            continue
        if line.startswith("## "):
            section = line[3:].strip().lower()
            continue
        if not line or line.startswith("#"):
            continue

        if section == "vibe":
            vibe_lines.append(line)
        elif section and section.startswith("track"):
            parsed = _split_track(line)
            if parsed:
                tracks.append(parsed)
            else:
                print(f"  (skipped unparseable track line: {line!r})", file=sys.stderr)

    description = " ".join(vibe_lines).strip() or name
    return Recipe(name=name, description=description, tracks=_dedupe(tracks))


def _split_track(line: str) -> tuple[str, str] | None:
    line = re.sub(r"^\s*(?:[-*]\s+|\d+[.)]\s+)", "", line)  # strip bullet/number
    for sep in _SEPARATORS:
        if sep in line:
            artist, title = line.split(sep, 1)
            artist, title = artist.strip(), title.strip()
            if artist and title:
                return artist, title
    return None


def _dedupe(tracks: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[str] = set()
    out: list[tuple[str, str]] = []
    for artist, title in tracks:
        key = f"{artist.lower()} - {title.lower()}"
        if key not in seen:
            seen.add(key)
            out.append((artist, title))
    return out


# --- track resolution ------------------------------------------------------

# Markers that usually signal a version that wrecks the vibe. Word-bounded so
# "live" does not fire on "Alive"; checked on the album too, because a live
# recording is often titled plainly and only the album says "Live at ...".
_BAD_MARKERS = (
    "live",
    "remix",
    "sped up",
    "slowed",
    "karaoke",
    "instrumental",
    "cover",
    "unplugged",
    "session",
    "sessions",
    "acoustic",
    "piano",
)
_BAD_RE = re.compile(r"\b(" + "|".join(_BAD_MARKERS) + r")\b")
_GOOD_RE = re.compile(r"\b(studio|radio)\b")


def _norm(artist: str, title: str) -> str:
    return f"{artist.strip().lower()} - {title.strip().lower()}"


def _is_bad_version(result: dict, wanted_title: str) -> bool:
    wanted = wanted_title.lower()
    album = (result.get("album") or {}).get("name") or ""
    # An explicit studio/radio cut is not live, whatever the album is called --
    # worship labels put studio versions on albums titled "... (Live)".
    if _GOOD_RE.search(result.get("title", "").lower()):
        return False
    for field in (result.get("title", ""), album):
        text = field.lower()
        # Drop the wanted title first, so "Live Like That" is not self-flagged.
        extra = text.replace(wanted, "") if wanted in text else text
        if _BAD_RE.search(extra):
            return True
    return False


def _artist_matches(want: str, got: str) -> bool:
    want, got = want.lower(), got.lower()
    if not got:
        return False
    wt = {w for w in re.split(r"[^a-z0-9]+", want) if len(w) > 2}
    gt = {w for w in re.split(r"[^a-z0-9]+", got) if len(w) > 2}
    if not wt:  # name is all short tokens ("U2"): require a listed-artist match
        return want.strip() in [a.strip() for a in re.split(r",|&|feat\.", got)]
    # Every name token must appear, as a whole token. Half-overlap matched "Pat
    # Metheny" to "Mike Metheny"; raw substrings matched "Passion" to
    # "Passionalisa Collective".
    return wt <= gt


def _fold(s: str) -> str:
    """Strip accents so "Palhaço" == "Palhaco" and "Café" == "Cafe"."""
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def _clean_title(t: str) -> str:
    """Normalize a title for comparison: drop bracketed extras, feat. tails,
    accents, and punctuation, so "Urban Driftwood (feat. X)" == "Urban Driftwood"."""
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", _fold(t).lower())
    t = re.sub(r"\b(feat|ft)\b.*", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _title_matches(want: str, got: str) -> bool:
    w, g = _clean_title(want), _clean_title(got)
    if not w:
        return False
    # ponytail: word-boundary containment accepts "Closer" -> "Closer to
    # Madness" (same artist, close enough for a vibe list). Tighten to
    # ratio-only if a wrong track slips through.
    if f" {w} " in f" {g} ":
        return True
    return difflib.SequenceMatcher(None, w, g).ratio() >= 0.85


def _pick(results: list[dict], artist: str, title: str) -> dict | None:
    """Pick the best song, REQUIRING the right artist and the right title so we
    never grab a same-titled track by someone else, nor a different song by the
    right artist. Returns None if nothing matches, so the miss surfaces instead
    of polluting the playlist."""
    songs = [r for r in results if r.get("videoId")]
    if not songs:
        return None
    by_artist = [r for r in songs if _artist_matches(artist, _result_artists(r))]
    if not by_artist:
        return None
    # Prefer a clean version; fall back to a flagged one rather than losing the
    # track, since album-name checks false-positive ("LONG LIVE LOVE").
    good = [r for r in by_artist if not _is_bad_version(r, title)]
    for pool in (good, by_artist):
        for r in pool:
            if _title_matches(title, r.get("title", "")):
                return r
    return None


def _result_artists(result: dict) -> str:
    arts = result.get("artists") or []
    return ", ".join(a.get("name", "") for a in arts) if arts else ""


# --- main ------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build a YT Music playlist from a recipe.")
    ap.add_argument("recipe", help="Path to a recipe .md file")
    ap.add_argument("--auth", default=None, help="ytmusicapi login file (auto-found if omitted)")
    ap.add_argument("--dry-run", action="store_true", help="Resolve + report only; create nothing. No login needed.")
    ap.add_argument("--skip-owned", action="store_true", help="Drop tracks already in your library/likes.")
    ap.add_argument("--privacy", choices=["PRIVATE", "PUBLIC", "UNLISTED"], default="PRIVATE")
    ap.add_argument("--name", default=None, help="Override the playlist name")
    ap.add_argument("--search-limit", type=int, default=3, help="Search results to weigh per track")
    args = ap.parse_args(argv)

    if not os.path.exists(args.recipe):
        print(f"Recipe not found: {args.recipe}", file=sys.stderr)
        return 2

    recipe = parse_recipe(args.recipe)
    name = args.name or recipe.name
    if not recipe.tracks:
        print("No tracks found in recipe (need an '## Tracks' section).", file=sys.stderr)
        return 2

    print(f"Recipe: {name}")
    print(f"  {len(recipe.tracks)} tracks in list\n")

    _ensure_ytmusicapi()
    from ytmusicapi import YTMusic

    if args.dry_run:
        yt = YTMusic()  # search works unauthenticated
    else:
        auth = resolve_auth(args.auth)
        if not auth:
            print(
                "No YouTube Music login file found. Looked in:\n  "
                + "\n  ".join(_auth_candidates())
                + "\n\nCreate one (once):\n"
                "  ytmusicapi browser --file ~/.claude/mixtaped/ytmusic_auth.json\n"
                "Docs: https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html",
                file=sys.stderr,
            )
            return 2
        print(f"  using login: {auth}\n")
        yt = YTMusic(auth)

    owned: set[str] = set()
    if args.skip_owned and not args.dry_run:
        owned = _fetch_owned(yt)
        print(f"  {len(owned)} owned tracks loaded (will be excluded)\n")

    resolved: list[tuple[str, str, str]] = []
    unresolved: list[str] = []
    substituted: list[str] = []
    skipped_owned = 0

    for artist, title in recipe.tracks:
        if owned and _norm(artist, title) in owned:
            skipped_owned += 1
            continue
        try:
            results = yt.search(f"{artist} {title}", filter="songs", limit=args.search_limit)
        except Exception as e:
            unresolved.append(f"{artist} - {title}  (search error: {e})")
            continue
        best = _pick(results, artist, title)
        if not best:
            unresolved.append(f"{artist} - {title}")
            continue
        got_title = best.get("title", title)
        if _clean_title(title) != _clean_title(got_title):
            # Not the song that was asked for, just a near-enough one by the same
            # artist. Surface it -- a different song can be a different vibe.
            substituted.append(f"{artist} - {title}   ->   {got_title}")
        resolved.append((best["videoId"], _result_artists(best) or artist, got_title))

    # Dedupe on videoId.
    seen_ids: set[str] = set()
    final: list[tuple[str, str, str]] = []
    for vid, a, t in resolved:
        if vid not in seen_ids:
            seen_ids.add(vid)
            final.append((vid, a, t))

    print(f"Resolved {len(final)} / {len(recipe.tracks)} tracks", end="")
    if skipped_owned:
        print(f"  ({skipped_owned} skipped as already owned)", end="")
    print()
    if unresolved:
        print(f"Could not find {len(unresolved)}:")
        for u in unresolved:
            print(f"  - {u}")
    if substituted:
        print(f"\nGot a DIFFERENT song than asked for, {len(substituted)} "
              f"(check these actually fit the vibe):")
        for s in substituted:
            print(f"  ~ {s}")
    print()

    if args.dry_run:
        for i, (_, a, t) in enumerate(final, 1):
            print(f"{i:3}. {a} - {t}")
        print("\n(dry run - no playlist created)")
        return 0

    if not final:
        print("Nothing resolved; not creating an empty playlist.", file=sys.stderr)
        return 1

    video_ids = [vid for vid, _, _ in final]
    first, rest = video_ids[:100], video_ids[100:]
    playlist_id = yt.create_playlist(name, recipe.description, privacy_status=args.privacy, video_ids=first)
    if isinstance(playlist_id, dict):
        print(f"create_playlist returned: {playlist_id}", file=sys.stderr)
        return 1
    for i in range(0, len(rest), 100):
        yt.add_playlist_items(playlist_id, rest[i : i + 100], duplicates=False)

    url = f"https://music.youtube.com/playlist?list={playlist_id}"
    print(f"Created playlist with {len(video_ids)} tracks:")
    print(f"  {url}")
    print(f"PLAYLIST_URL={url}")  # machine-readable for the caller
    return 0


def _fetch_owned(yt) -> set[str]:
    keys: set[str] = set()
    try:
        liked = yt.get_liked_songs(limit=5000).get("tracks", [])
        for t in liked:
            keys.add(_norm(_result_artists(t), t.get("title", "")))
    except Exception:
        pass
    try:
        for t in yt.get_library_songs(limit=5000):
            keys.add(_norm(_result_artists(t), t.get("title", "")))
    except Exception:
        pass
    return keys


if __name__ == "__main__":
    raise SystemExit(main())
