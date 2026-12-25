"""Find each song on YouTube Music, and say when a match is not certain."""
import re
import time
import unicodedata
from difflib import SequenceMatcher

RULES = 3  # raise this when the rules change, so saved results are searched again
CLOSE = 3  # seconds two copies of one recording usually differ by, at most
LANGUAGES = {"telugu", "tamil", "hindi", "malayalam", "kannada", "bengali", "marathi", "punjabi"}
VARIANTS = {"karaoke", "cover", "remix", "lofi", "slowed", "reverb", "instrumental", "live", "8d", "ringtone",
            "reprise", "acoustic", "sped", "nightcore", "mashup", "ultra", "super", "mega", "jhankar", "demo"}
# Words in brackets that do not make it another recording.
HARMLESS = LANGUAGES | set(
    "the a an of in on by and with from feat ft featuring version ver single original motion picture soundtrack "
    "ost music song audio video official lyric lyrics full hd remaster remastered master deluxe edition mix mono stereo "
    "explicit clean bonus track long short extended".split())  # length is compared anyway
ALIASES = {"dsp": "devi sri prasad", "arr": "a r rahman"}


def clean(text):
    text = unicodedata.normalize("NFKC", text or "").lower()
    # Keep combining marks: Telugu, Tamil and Hindi vowels are marks, not letters.
    return " ".join("".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text).split())


def core(title):
    """Title without '(From "Movie")', '- Remastered' and similar."""
    short = re.sub(r"[\(\[].*?[\)\]]", " ", title)
    return clean(re.split(r"\s[-|]\s", short)[0]) or clean(title)


def title_match(ours, theirs):
    """How well the titles fit. Videos put the song between other words: 'Song Lyrical | Movie | Actor'."""
    ours, best = core(ours), similar(core(ours), core(theirs))
    parts = re.split(r"\||:|\s[-–]\s", re.sub(r"[\(\[].*?[\)\]]", " ", theirs))
    if len(parts) > 1 or best < 0.8:
        for part in parts:
            part = " ".join(w for w in clean(part).split() if w not in LANGUAGES | {"lyrical", "lyrics", "lyric", "full", "video", "audio", "song"})
            best = max(best, similar(ours, part))
    return best


def words(*texts):
    return set(clean(" ".join(t or "" for t in texts)).split())


def similar(a, b):
    return SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def same_artist(a, b):
    """1.0 for the same person, also when one side is shortened: 'Ranjith' and 'Ranjith Govind'."""
    a, b = ALIASES.get(a, a), ALIASES.get(b, b)
    if a.replace(" ", "") == b.replace(" ", ""):
        return 1.0
    short, long = sorted((set(a.split()), set(b.split())), key=len)
    if short <= long and any(len(w) >= 4 for w in short):
        return 0.95
    return similar(a, b)


def _names(artist):
    return [clean(n) for n in re.split(r",|&|\|", artist or "") if clean(n)]


def _qualifiers(title):
    """Words that mark a special version: 'Guitar' in 'Song - Guitar Version'."""
    title = re.sub(r"[\(\[]\s*(feat|ft|from|with)\b.*?[\)\]]", " ", title, flags=re.IGNORECASE)
    marked = re.findall(r"[\(\[](.*?)[\)\]]", title)
    if "|" not in title:  # video titles list the movie and actors instead
        marked += re.split(r"\s-\s", title)[1:]
    return {w for w in words(*marked) if w not in HARMLESS and not re.fullmatch(r"(19|20)\d\d", w)}


def judge(track, found):
    """Return (score, reasons). No reasons means it is safe to use without asking."""
    title = title_match(track["title"], found["title"])
    artist = max((same_artist(a, b) for a in _names(track["artist"]) for b in _names(found["artist"])), default=0.0)
    album = similar(core(track["album"]), core(found["album"]))
    # A single's album is just its title, so only a real album name is extra proof.
    same_album = album >= 0.9 and core(track["album"]) != core(track["title"])
    total, reasons = 0.50 * title + 0.25 * artist + 0.10 * album, []

    gap = abs(track["seconds"] - found["seconds"])
    known = bool(track["seconds"] and found["seconds"])
    if title < 0.8:
        reasons.append("different title")
    if artist < 0.75 and not (same_album and title >= 0.9 and known and gap <= 2):
        total -= 0.15  # a cover often has the same title and length
        reasons.append("different artist")
    if not known:
        reasons.append("length unknown")
    elif gap <= CLOSE or (gap <= 5 and same_album and title >= 0.95 and artist >= 0.9):
        total += 0.15
    else:
        total -= min(0.2, gap / 100)
        reasons.append(f"length differs by {gap}s")

    ours, theirs = (words(x["title"], x["album"], x["artist"]) for x in (track, found))
    special = VARIANTS
    if artist >= 0.95:  # an artist's own cover is still their recording, whether or not the title says so
        special = VARIANTS - {"cover"}
        ours = ours | {"cover"}
    if (words(track["title"]) & special != words(found["title"]) & special
            or {"karaoke", "tribute"} & (theirs - ours)
            or _qualifiers(track["title"]) - theirs or _qualifiers(found["title"]) - ours):
        total -= 0.25
        reasons.append("different version")

    want = words(track["title"], track["album"]) & LANGUAGES
    have = words(found["title"], found["album"]) & LANGUAGES
    if want and have and not want & have:
        total -= 0.35
        reasons.append("different language")
    elif bool(want) != bool(have):
        total -= 0.10
        reasons.append("language not certain")
    return round(max(0.0, total), 3), reasons


def best_guess(track, options):
    """The option worth suggesting to a person, or None when it would be a coin toss."""
    def close(option):
        return bool(track["seconds"] and option["seconds"]) and abs(track["seconds"] - option["seconds"]) <= CLOSE

    if not options:
        return None
    top, title = options[0], core(options[0]["title"])
    if {"different title", "different language", "different version"} & set(top["why"]):
        return None
    if track["seconds"] and top["seconds"] and abs(track["seconds"] - top["seconds"]) > 15:
        return None
    if "different artist" in top["why"]:
        # Fine when it is the same album, or an upload that names the artist in its title.
        named = any(words(name) <= words(top["title"]) for name in _names(track["artist"]))
        if not close(top) or not (named or similar(core(track["album"]), core(top["album"])) >= 0.9):
            return None
    twins = [o for o in options[1:] if similar(core(o["title"]), title) >= 0.8 and "language not certain" in o["why"]]
    if "language not certain" in top["why"] and twins:
        return None  # the same tune in several languages
    return top["id"]


def _search(yt, query, kind):
    for attempt in range(4):
        try:
            results = yt.search(query, filter=kind, limit=10)
            break
        except Exception:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)
    return [{"id": r["videoId"], "title": r["title"], "album": (r.get("album") or {}).get("name") or "",
             "artist": ", ".join(a["name"] for a in r.get("artists") or [] if a.get("name")),
             "seconds": r.get("duration_seconds") or 0}
            for r in results if r.get("videoId") and r.get("title")]


def match(yt, track, others=()):
    """Return {"sure": bool, "options": up to 4 results, best first}.

    others are more YouTube Music clients. Searching a recording's ID works for some connections
    and not for others, so a miss is asked again through those.
    """
    names = [a.strip() for a in track["artist"].split(",") if a.strip()]
    short = re.sub(r"[\(\[].*?[\)\]]", " ", track["title"]).strip() or track["title"]
    languages = words(track["title"], track["album"]) & LANGUAGES
    movie = " ".join(w for w in core(track["album"]).split() if w not in LANGUAGES)
    queries = [(yt, f"{track['title']} {' '.join(names[:1])}", "songs"),
               (yt, f"{short} {track['album']}", "songs"),
               (yt, f"{short} {' '.join(names[:3])}", "songs"),
               *[(client, track["isrc"], "songs") for client in (yt, *others)],
               # The song list often leaves the language out, but video titles name it.
               *[(yt, f"{short} {movie} {language}", "videos") for language in sorted(languages)],
               (yt, f"{track['title']} {' '.join(names[:1])}", "videos")]
    seen = {}
    for client, query, kind in queries:
        if not query.strip():
            continue
        for found in _search(client, query, kind):
            score, why = judge(track, found)
            # Searching the recording's own ID and getting this title back settles the language.
            if query == track["isrc"] and why == ["language not certain"]:
                score, why = score + 0.1, []
            if found["id"] not in seen or score > seen[found["id"]]["score"]:
                seen[found["id"]] = {**found, "score": score, "why": why}
        if any(not option["why"] for option in seen.values()):
            break
    options = sorted(seen.values(), key=lambda o: (bool(o["why"]), -o["score"]))[:4]
    return {"sure": bool(options) and not options[0]["why"], "options": options}
