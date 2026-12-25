"""Read playlists exported by Exportify."""
import csv
import io
import re
import zipfile


class ExportError(ValueError):
    """The file is not a playlist export."""


def _first(row, *names):
    return next((row[n].strip() for n in names if row.get(n)), "")


def playlist_name(filename):
    """'Liked_Songs (1).csv' and 'Liked_Songs.csv' are the same playlist, exported twice."""
    stem = re.sub(r"\.csv$", "", filename, flags=re.IGNORECASE)
    return re.sub(r"\s*\(\d+\)$", "", stem).replace("_", " ").strip() or "Playlist"


def read_file(filename, data):
    """Return [(name, tracks)] from one CSV, or from a ZIP of them ('Export All' in Exportify)."""
    if not filename.lower().endswith(".zip"):
        return [read_playlist(filename, data.decode("utf-8", errors="replace"))]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = [e for e in archive.infolist() if e.filename.lower().endswith(".csv") and "__MACOSX" not in e.filename]
            if len(entries) > 1000 or sum(e.file_size for e in entries) > 100 * 1024 * 1024:
                raise ExportError(f"{filename} is too big.")
            texts = [(re.split(r"[\\/]", e.filename)[-1], archive.read(e).decode("utf-8", errors="replace")) for e in entries]
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as error:
        raise ExportError(f"{filename} could not be opened. Unzip it and add the CSV files instead.") from error
    playlists = []
    for name, text in texts:
        try:
            playlists.append(read_playlist(name, text))
        except ExportError:
            continue  # an empty playlist in a big export is no reason to stop
    if not playlists:
        raise ExportError(f"{filename} has no playlists in it. Use the ZIP or CSV files from Exportify.")
    return playlists


def read_playlist(filename, text):
    """Return (name, tracks), with tracks in playlist order."""
    tracks, seen = [], {}
    try:
        rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    except csv.Error as error:
        raise ExportError(f"{filename} could not be read as a CSV file.") from error
    for row in rows:
        row = {(k or "").strip().lower(): v for k, v in row.items() if isinstance(v, str)}
        title = _first(row, "track name", "title", "name")
        if not title:
            continue
        artist = _first(row, "artist name(s)", "artist name", "artist", "artists")
        artist = ", ".join(a.strip() for a in re.split(r"[;,]", artist) if a.strip())
        album = _first(row, "album name", "album")
        ms = _first(row, "duration (ms)", "track duration (ms)", "duration_ms")
        song = _first(row, "track uri", "spotify uri", "uri") or "|".join((title, artist, album))
        seen[song] = seen.get(song, 0) + 1
        tracks.append({
            "song": song,
            # The same song can be in a playlist twice, so each place gets its own key.
            "key": song if seen[song] == 1 else f"{song}#{seen[song]}",
            "title": title, "artist": artist, "album": album,
            "seconds": round(float(ms) / 1000) if re.fullmatch(r"\d+(\.\d+)?", ms) else 0,
            "isrc": _first(row, "isrc"),
        })
    if not tracks:
        raise ExportError(f"{filename} has no songs in it. Use a CSV file from Exportify.")
    return playlist_name(filename), tracks
