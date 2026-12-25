"""Sign in to YouTube Music with a copied request, and write playlists.

The login lives in memory only. Nothing in this file writes it to disk, prints it,
or sends it anywhere except to YouTube, through ytmusicapi.
"""
import re
import time

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicGatedError

BATCH = 50
ORIGIN = "https://music.youtube.com"
KEEP = ("authorization", "cookie", "x-goog-authuser", "x-goog-pageid")


class LoginError(ValueError):
    """The login is missing, incomplete or refused. The message is safe to show."""


# ---------- signing in ----------

def _headers(command):
    """Headers of one copied request: cURL for bash or Windows, or plain 'name: value' lines."""
    if not re.match(r"\s*curl\b", command, re.IGNORECASE):
        lines = (line.partition(":") for line in command.splitlines())
        return {name.strip().lower(): value.strip() for name, colon, value in lines if colon}
    if '^"' in command:  # Windows cmd puts ^ before special characters
        command = re.sub(r"\^(.)", r"\1", command, flags=re.DOTALL)
    headers = {}
    pattern = r"""(?:^|\s)(-H|--header|-b|--cookie)\s+(?:(\$?)'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")"""
    for flag, ansi, single, double in re.findall(pattern, command, re.DOTALL):
        value = single or re.sub(r'\\(["\\])', r"\1", double)
        if ansi:
            value = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), value)
            value = re.sub(r"\\(['\\])", r"\1", value)
        name, _, rest = ("cookie", "", value) if flag in ("-b", "--cookie") else value.partition(":")
        headers[name.strip().lower()] = rest.strip()
    return headers


def read_login(text):
    """Pick the login out of a request copied from the browser's Network tab."""
    commands = [c for c in re.split(r"(?=(?:^|[\s;&])curl\s)", text) if c.strip()]
    curls = [c for c in commands if re.match(r"\s*[;&]?\s*curl\s", c)]
    if curls:
        address = r"""\s*[;&]?\s*curl\s+(?:--url\s+)?\^?['"]https://music\.youtube\.com/"""
        commands = [re.sub(r"^\s*[;&]?\s*", "", c) for c in curls if re.match(address, c)]
        if not commands:
            raise LoginError("That request is not from music.youtube.com. Copy a “browse” request from YouTube Music.")
    for command in commands:
        found = _headers(command)
        if "SAPISID" in found.get("cookie", "") and "SAPISIDHASH" in found.get("authorization", ""):
            login = {name: found[name] for name in KEEP if found.get(name)}
            login.setdefault("x-goog-authuser", "0")
            return login | {"accept": "*/*", "content-type": "application/json", "origin": ORIGIN, "x-origin": ORIGIN}
    raise LoginError("There is no login in that text. Sign in to YouTube Music, then right-click a “browse” request "
                     "and choose Copy → Copy as cURL.")


def connect(text):
    """Return (client, account name, account id)."""
    login = read_login(text)
    try:
        client = YTMusic(login)
        account = client.get_account_info()
    except Exception:
        # The original error is dropped on purpose: it could quote parts of the request.
        raise LoginError("YouTube did not accept this login. Reload YouTube Music, copy a new “browse” request "
                         "and try again. A new account may first need a channel.") from None
    if not account.get("channelHandle"):
        raise LoginError(f"{account['accountName']} has no YouTube channel yet, and YouTube needs one to save playlists. "
                         "Open youtube.com with that account, choose “Create a channel” in the profile menu, then copy a "
                         "new request here.")
    return client, account["accountName"], account["channelHandle"]


# ---------- writing playlists ----------

def _tracks(client, playlist):
    return client.get_playlist(playlist, limit=None)["tracks"]


def _add(client, playlist, videos):
    reply = client.add_playlist_items(playlist, videos, duplicates=True)
    if "SUCCEEDED" not in str(reply.get("status") if isinstance(reply, dict) else reply):
        raise RuntimeError("YouTube refused to add songs. Wait a while, then try again.")


def _reason(reply):
    """The sentence YouTube would have shown on its own page, if there is one."""
    found = []

    def look(part):
        if isinstance(part, dict):
            for key, value in part.items():
                if key in ("text", "simpleText") and isinstance(value, str):
                    found.append(value)
                elif key != "responseContext":
                    look(value)
        elif isinstance(part, list):
            for value in part:
                look(value)
    look(reply)
    return " ".join(found).strip()[:200]


def _create(client, name):
    title = re.sub(r"[<>]", "", name).strip()[:150] or "Playlist"
    for wait in (3, 10, 0):
        try:
            made = client.create_playlist(title, "Moved from Spotify with Transpose", privacy_status="UNLISTED")
        except YTMusicGatedError:
            made = {}
        if isinstance(made, str):
            break
        time.sleep(wait)
    else:
        reason = _reason(made)
        raise RuntimeError(f"YouTube did not create “{title}”. " + (f"It said: “{reason}” " if reason else "") +
                           "This usually means the account made many playlists today, or is new. Open YouTube Music and try "
                           "to make a playlist by hand. If that fails too, wait a day or use another account. Your matches are saved.")
    return {"id": made, "url": f"https://www.youtube.com/playlist?list={made}", "done": [], "complete": False}


def _put_on_top(client, playlist, videos):
    """Make the playlist start with these videos, which were just added to it."""
    tracks = _tracks(client, playlist)
    if [t["videoId"] for t in tracks[:len(videos)]] == videos:
        return
    places = {}
    for track in reversed(tracks):  # the copies just added are at the end, so prefer those
        places.setdefault(track["videoId"], []).append(track["setVideoId"])
    first = tracks[0]["setVideoId"]
    for video in reversed(videos):
        place = places[video].pop(0) if places.get(video) else None
        if place and place != first:
            client.edit_playlist(playlist, moveItem=(place, first))
            first = place


def sync(client, name, plan, entry, save, progress=lambda added: None):
    """Create the playlist, or add only what is new since last time. Never removes a song.

    plan is [(key, video, title)] in playlist order. entry is what an earlier run saved, or None.
    save(entry) is called after every step, so a stopped run continues where it left off.
    """
    if entry and entry["id"] not in {p["playlistId"] for p in client.get_library_playlists(limit=None)}:
        entry = None  # deleted on YouTube since last time
    if not entry:
        entry = _create(client, name)
        save(entry)
        time.sleep(1)

    videos = [video for _, video, _ in plan]
    first_run, added = not entry["complete"], 0
    if first_run:
        if entry["done"]:  # a batch can arrive just before the connection drops
            there = [t["videoId"] for t in _tracks(client, entry["id"])]
            if len(there) > len(entry["done"]) and there == videos[:len(there)]:
                entry["done"] = [key for key, _, _ in plan[:len(there)]]
        done = set(entry["done"])
        rest = [p for p in plan if p[0] not in done]
        for i in range(0, len(rest), BATCH):  # one batch after another, so the order holds
            batch = rest[i:i + BATCH]
            _add(client, entry["id"], [video for _, video, _ in batch])
            entry["done"] += [key for key, _, _ in batch]
            added += len(batch)
            save(entry)
            progress(added)
            time.sleep(0.5)
        client.edit_playlist(entry["id"], addToTop=True)  # songs added later show up first
        entry["complete"] = True
        save(entry)
    else:
        done = set(entry["done"])
        rest = [p for p in plan if p[0] not in done]
        for key, video, _ in reversed(rest):  # last first, so the first one ends up on top
            _add(client, entry["id"], [video])
            entry["done"].append(key)
            added += 1
            save(entry)
            progress(added)
        if rest:
            time.sleep(2)
            _put_on_top(client, entry["id"], [video for _, video, _ in rest])

    if added:
        time.sleep(2)
    there = [t["videoId"] for t in _tracks(client, entry["id"])]
    expected = plan if first_run else rest
    left, missing = list(there), []
    for key, video, title in expected:
        if video in left:
            left.remove(video)
        else:
            missing.append((key, title))
    if missing:  # YouTube skips a video now and then; forget it, so the next run tries again
        gone = {key for key, _ in missing}
        entry["done"] = [key for key in entry["done"] if key not in gone]
        save(entry)
    lost = {key for key, _ in missing}
    wanted = [video for key, video, _ in expected if key not in lost]
    in_order = there == wanted if first_run else there[:len(wanted)] == wanted
    return {"name": name, "url": entry["url"], "songs": len(there), "added": added - len(missing),
            "missing": [title for _, title in missing], "in_order": in_order, "new": first_run}
