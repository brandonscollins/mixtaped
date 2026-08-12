# Mixtaped

A Claude skill that builds long, vibe-coherent YouTube Music playlists.

Describe a feel ("late-night rainy-window piano trio") or name a seed song, and
Claude curates 150+ real tracks that share that *feel* — matching on sound, not
on "people who liked X." The tracklist is saved as a plain-text recipe you can
edit, and a small bundled script creates the playlist in your YouTube Music
account.

**No LLM API key.** The curation is Claude thinking in your chat, on the
subscription you already have. The only dependency is
[`ytmusicapi`](https://ytmusicapi.readthedocs.io), which the script installs
itself on first run.

## Install

**As a plugin (recommended — you get updates):**

```
/plugin marketplace add brandonscollins/mixtaped
```

then `/plugin install mixtaped@mixtaped`.

**Or copy the skill by hand:**

```bash
git clone https://github.com/brandonscollins/mixtaped
cp -r mixtaped/skills/mixtaped ~/.claude/skills/
```

Either way, restart Claude Code and the `mixtaped` skill is available.

## One-time YouTube Music login

Only needed to actually *create* a playlist — `--dry-run` works without it.

```bash
mkdir -p ~/.claude/mixtaped && cd ~/.claude/mixtaped && ytmusicapi browser --file ytmusic_auth.json
```

It prompts you to paste request headers from a signed-in `music.youtube.com`
tab (DevTools → Network → any `/browse` request → Copy request headers). See the
[ytmusicapi browser setup docs](https://ytmusicapi.readthedocs.io/en/stable/setup/browser.html).
YouTube cookies expire periodically; re-run the same command when a build starts
failing on auth.

Override the location with `--auth PATH` or `$MIXTAPED_YTMUSIC_AUTH`.

## Use

Just ask:

> make me a 150-song playlist based on Nils Frahm's "Says"

> playlist: warm 70s soul, nothing sad, nothing famous

Claude asks a question or two, curates the list, writes it to
`~/.claude/mixtaped/playlists/<slug>.md`, dry-runs the builder to show what
YouTube Music could and couldn't find, then builds it and hands you the URL.

Recipes are plain markdown, so iterating is just editing a list:

> add 40 more like the last third

> make a darker sibling of the rainy-piano one

## What's in here

```
skills/mixtaped/SKILL.md            the skill — the curation rules Claude follows
skills/mixtaped/build_playlist.py   resolves the tracklist and creates the playlist
```

## Running the builder directly

```bash
python3 ~/.claude/skills/mixtaped/build_playlist.py <recipe.md> --dry-run
```

| Flag | Effect |
| --- | --- |
| `--dry-run` | Resolve and report only. Creates nothing, needs no login. |
| `--skip-owned` | Drop tracks already in your library/likes (pure discovery). |
| `--privacy` | `PRIVATE` (default), `UNLISTED`, or `PUBLIC`. |
| `--name` | Override the playlist name from the recipe. |
| `--auth PATH` | Point at a login file explicitly. |

Recipe format — everything outside `## Tracks` is for you, not the script:

```markdown
# Rainy Window Piano

## Vibe
Sparse solo piano for a grey afternoon. Felt keys, room noise, no crescendos.

## Tracks
Nils Frahm - Says
Ólafur Arnalds - Near Light
...
```

## License

MIT
