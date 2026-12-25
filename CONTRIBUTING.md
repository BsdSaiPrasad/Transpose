# For developers

## Run it

```
uv run transpose
uv run pytest
```

Tests use a pretend YouTube account and need no login.

## How it works

1. **Read:** the CSV files from Exportify, in playlist order.
2. **Search:** YouTube Music, by title and artist, album, recording ID (ISRC) and language.
3. **Score:** title, artist, album, length, version and language. Any doubt sends the song to a person.
4. **Create:** songs are added in batches, one after another, so the order holds. Progress is saved after every batch.
5. **Check:** the playlist is read back and compared.

| File | What it does |
|---|---|
| `library.py` | Reads the exported files |
| `match.py` | Searches, scores, and decides when to ask |
| `youtube.py` | Login and playlists |
| `judge.py` | Optional AI suggestions |
| `app.py`, `server.py`, `page.html` | The local page |

Raise `RULES` in `match.py` when you change the matching, so saved results are searched again.

## Login and privacy

- YouTube Music has no official API for this, and the quota of the YouTube Data API is too small. Transpose uses [ytmusicapi](https://github.com/sigma67/ytmusicapi) with the session of a signed-in browser.
- The session and any AI key stay in memory. Do not write, log or show them, also not in error messages. Tests check this.
- The page listens on `127.0.0.1` only and needs a random token. Requests with another host or origin are refused.
- `~/.transpose/data.json` holds matches, choices and progress. It holds no login.
- There is no code that removes songs or playlists. Please keep it that way.

## AI suggestions

They work with Groq, Google Gemini, OpenRouter, OpenAI and Anthropic. The service gets the names, artists, albums and lengths of the unsure songs. Set `TRANSPOSE_MODEL` to use another model.

## The 96%

It comes from the author's 1,650 songs, mostly Telugu, Tamil, Hindi and English: 1,586 were matched with confidence and 64 were left for review. The rules were tuned on those songs, and not every confident match was checked by ear, so expect other numbers for other libraries.
