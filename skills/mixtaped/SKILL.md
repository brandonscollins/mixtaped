---
name: mixtaped
description: >-
  Build long, vibe-coherent YouTube Music playlists. Use when the user wants a
  playlist "based on a vibe" or "based on [a song]", wants a big playlist that
  lasts hours without repeats, or says "make me a mixtape / playlist". Claude
  curates the tracklist right in the chat (no API key), saves it as an editable
  text recipe, and a bundled script builds it in YouTube Music.
---

# Mixtaped

Turn a vibe — in words or seeded from a song — into a long, feel-matched
YouTube Music playlist. **You (Claude) do the curation in this chat**; a small
bundled script does the YouTube Music part. No LLM API is used anywhere: the
curation is your own thinking, on the user's existing subscription.

**The point:** match on *feel*, not popularity (the Pandora feeling, not the
"people who liked X" feeling). The user pays for YouTube Music and wants
Pandora-quality, long-lasting playlists in it.

## The flow

### 1. Get the brief
Ask for (or infer from what the user said):
- the **vibe** — a sentence or two, or a **seed song/artist** to draw from;
- any **steering** — energy, mood (bright ↔ bleak), acoustic ↔ electronic, era,
  artists to lean toward, things to avoid;
- **length** — default **150**, so a playlist lasts hours without repeats.

Don't over-interrogate — one or two questions, then propose and go. If a seed
song is given, briefly draft the vibe from it and let the user tweak.

### 2. Curate the tracklist — this is the real work
Generate real songs that share the *feel*:
- **Over-generate ~20%** beyond target (e.g. ~180 for a 150 playlist); the
  builder drops anything YouTube Music can't find, so a buffer holds the count.
- **Real songs only.** Don't invent titles. If unsure a track exists, leave it
  out.
- **Vouch for the sound, not just the title.** Only include a song whose *feel*
  you can actually vouch for. When a title turns out not to exist, drop it or
  swap in one you know — never backfill from whatever the search happens to
  return. "Real studio track by an artist in the right lane" is not the same as
  "it fits," and that gap is how a piano ballad lands in an upbeat playlist.
  Backfilling from a seed artist's own catalog is safe; reaching into a
  stranger's back catalog for a title you've never heard is not.
- **The vibe outranks everything, including variety.** Never widen the net to
  hit an artist count or to look interesting. If ten songs by one artist nail
  the feel, use ten songs by that artist. Forced diversity is a failure mode,
  not a feature: hitting the target vibe is always the most important thing.
- **Variety only inside the lane.** Prefer new artists over repeats *when they
  fit just as well*; break ties with deep cuts over obvious hits. The moment
  variety starts pulling toward "adjacent but different," stop and repeat an
  artist instead.
- **Read the brief as a boundary, not a starting point.** "Jazz piano, chill"
  means piano trio for 150 tracks, not a tour of jazz. Reaching for
  neighboring instrumentation (horn leads, big band, organ, guitar/vibes
  leads) or neighboring energy (soul-jazz shouters, hard bop, percussion
  features) is the most common way a playlist fails, and it reads as "too wild
  and diverse" even when every individual track is good. Nail down
  instrumentation and energy in the questions, then hold the line.
- **Coherence.** Think in sub-moods and let it flow; keep it all inside the
  vibe. Respect the "avoid" list hard.
- **Feel over fame.**

### 3. Write the recipe (editable text, reusable)
Save to `~/.claude/mixtaped/playlists/<slug>.md` (slug = kebab-case of the
name; create the folder if missing). Format — the `## Tracks` section is what
the builder reads (one `Artist - Title` per line); everything else is for the
user:

```markdown
# Playlist Name

## Vibe
One or two sentences describing the feel. (becomes the playlist description)

## Preferences
- energy: ...
- valence: ...
- acousticness: ...
- era lean: ...
- avoid: ...

## Tracks
Artist - Title
Artist - Title
...
```

### 4. Dry-run first (safe; touches nothing; no login needed)
`build_playlist.py` sits next to this SKILL.md. Use its absolute path — if you
don't have it, find it with `find ~/.claude -name build_playlist.py`.

- **macOS/Linux:** `python3 <SCRIPT> "<RECIPE>" --dry-run`
- **Windows:** `py "<SCRIPT>" "<RECIPE>" --dry-run`

Report how many of N resolved and which couldn't be found. Lots of misses →
they're obscure or misspelled; fix them in the recipe and dry-run again.

### 5. Build it for real (creates the playlist in the account)
Same command without `--dry-run`. The script finds the login file and prints
the playlist URL (and a `PLAYLIST_URL=` line). Append a `## Built` note to the
recipe with the date and URL.

### 6. Iterate on request
"Add 40 more," "drop the mopey ones," "make a darker sibling" → edit the recipe
(or copy it to a new one) and re-run. Recipes are plain text, so evolving a
playlist is just editing the list and rebuilding.

## First run on a machine (self-bootstrap)
The script installs `ytmusicapi` itself on first use, falling back to a private
venv at `~/.claude/mixtaped/venv` if the system Python refuses (PEP 668). If
pip isn't available, check Python is installed (`py --version` /
`python3 --version`) and report if it's missing.

## Login (one-time, user does this)
Only the real build needs auth; `--dry-run` never does. The login file is
expected at `~/.claude/mixtaped/ytmusic_auth.json` (override with `--auth PATH`
or `$MIXTAPED_YTMUSIC_AUTH`).

It's an account login, so **the user creates it, not you**. Tell them to run:

```bash
mkdir -p ~/.claude/mixtaped && cd ~/.claude/mixtaped && ytmusicapi browser --file ytmusic_auth.json
```

That prompts for request headers copied from a signed-in `music.youtube.com`
tab (DevTools → Network → any `/browse` request → Copy request headers). Full
instructions: https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html

YouTube cookies lapse periodically; when a build starts failing on auth, the
user re-runs that same command.

## Flags
- `--dry-run` — resolve + report, create nothing, no login needed.
- `--skip-owned` — drop songs already in the library/likes (pure discovery).
  Off by default; owned songs are fine in a long everyday playlist.
- `--privacy PUBLIC|UNLISTED|PRIVATE` — default PRIVATE.
- `--name "..."` — override the playlist name.
- `--search-limit N` — search results weighed per track (default 3).
