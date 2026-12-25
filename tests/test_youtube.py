import json

import pytest

from transpose_playlists import youtube
from transpose_playlists.youtube import LoginError, connect, read_login, sync

AUTH = "SAPISIDHASH 1_ab_u SAPISID1PHASH 1_cd_u"
COOKIE = "SID=a!b; __Secure-3PAPISID=fake/x; SAPISID=fake"
URL = "https://music.youtube.com/youtubei/v1/browse?prettyPrint=false"
BASH = f"""curl '{URL}' \\
  -H 'accept: */*' \\
  -H 'authorization: {AUTH}' \\
  -b $'SID=a\\u0021b; __Secure-3PAPISID=fake/x; SAPISID=fake' \\
  -H 'x-goog-authuser: 2' \\
  -H 'user-agent: secret-agent' \\
  --data-raw $'{{"a":"it\\'s -H"}}'"""
WINDOWS = (f'curl ^"{URL}^" ^\r\n  -H ^"accept: */*^" ^\r\n  -H ^"authorization: {AUTH}^" ^\r\n'
           f'  -b ^"{COOKIE}^" ^\r\n  -H ^"x-goog-authuser: 2^" ^\r\n  --data-raw ^"^{{^\\^"a^\\^":1^}}^"')
FIREFOX = f"curl '{URL}' -X POST -H 'Authorization: {AUTH}' -H 'Cookie: {COOKIE}' -H 'X-Goog-AuthUser: 2'"
HEADERS = f"POST /youtubei/v1/browse HTTP/2\nHost: music.youtube.com\nAuthorization: {AUTH}\nCookie: {COOKIE}\nX-Goog-AuthUser: 2"


@pytest.mark.parametrize("text", [BASH, BASH.replace("curl '", "curl --url '"), WINDOWS, FIREFOX, HEADERS,
                                  "curl 'https://www.google.com/x' -H 'a: b' ;\n" + BASH])
def test_reads_every_copy_format(text):
    login = read_login(text)
    assert login["authorization"] == AUTH and login["cookie"] == COOKIE and login["x-goog-authuser"] == "2"
    assert "user-agent" not in login


@pytest.mark.parametrize("text", ["", "hello", f"curl '{URL}' -H 'accept: */*'",
                                  BASH.replace("music.youtube.com", "evil.example"),
                                  BASH.replace("https://music.youtube.com/", "https://music.youtube.com.evil.example/")])
def test_refuses_anything_else(text):
    with pytest.raises(LoginError):
        read_login(text)


def test_refused_login_does_not_leak(monkeypatch):
    class Client:
        def __init__(self, login):
            raise RuntimeError(json.dumps(login))
    monkeypatch.setattr(youtube, "YTMusic", Client)
    with pytest.raises(LoginError) as error:
        connect(BASH)
    assert "fake" not in str(error.value) and error.value.__suppress_context__


class Fake:
    """A YouTube account. on_top: whether songs added through the API follow the add-to-top setting."""

    def __init__(self, on_top=True, refuse=(), crash_after=None):
        self.lists, self.top, self.n = {}, {}, 0
        self.on_top, self.refuse, self.crash_after, self.blocked = on_top, set(refuse), crash_after, False

    def get_library_playlists(self, limit):
        return [{"playlistId": p} for p in self.lists]

    def create_playlist(self, title, description, privacy_status):
        assert privacy_status == "UNLISTED" and "<" not in title
        if self.blocked:
            return {"responseContext": {"text": "hidden"}, "actions": [{"toast": {"runs": [{"text": "Try later"}]}}]}
        self.n += 1
        self.lists[f"PL{self.n}"] = []
        return f"PL{self.n}"

    def add_playlist_items(self, playlist, videos, duplicates):
        assert duplicates and len(videos) <= 50
        for v in videos:
            if v in self.refuse:
                continue
            self.n += 1
            item = {"videoId": v, "setVideoId": f"s{self.n}"}
            if self.top.get(playlist) and self.on_top:
                self.lists[playlist].insert(0, item)
            else:
                self.lists[playlist].append(item)
        if self.crash_after is not None and len(self.lists[playlist]) >= self.crash_after:
            self.crash_after = None
            raise ConnectionError("lost")  # it arrived, but we never heard back
        return {"status": "STATUS_SUCCEEDED"}

    def edit_playlist(self, playlist, addToTop=None, moveItem=None):
        if addToTop is not None:
            self.top[playlist] = addToTop
        if moveItem:
            items = self.lists[playlist]
            item = next(i for i in items if i["setVideoId"] == moveItem[0])
            items.remove(item)
            items.insert(next(n for n, i in enumerate(items) if i["setVideoId"] == moveItem[1]), item)

    def get_playlist(self, playlist, limit):
        return {"tracks": [dict(i) for i in self.lists[playlist]]}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(youtube.time, "sleep", lambda s: None)


def plan(*names):
    return [(f"k{n}", f"v{n}", f"Song {n}") for n in names]


def run(client, plan, entry=None):
    saved = dict(entry or {})
    report = sync(client, "My <list>", plan, entry, lambda e: saved.update(json.loads(json.dumps(e))))
    return report, saved


def videos(client, entry):
    return [i["videoId"] for i in client.lists[entry["id"]]]


def test_first_run_keeps_order_and_repeats():
    client, songs = Fake(), plan(*range(120))
    songs.insert(5, ("k3#2", "v3", "Song 3"))
    report, entry = run(client, songs)
    assert videos(client, entry) == [v for _, v, _ in songs]
    assert report["in_order"] and report["new"] and not report["missing"] and client.top[entry["id"]]


@pytest.mark.parametrize("on_top", [True, False])
def test_second_run_adds_only_new_songs_on_top_and_keeps_yours(on_top):
    client = Fake(on_top)
    _, entry = run(client, plan(1, 2, 3))
    client.lists[entry["id"]].insert(0, {"videoId": "mine", "setVideoId": "m1"})
    client.lists[entry["id"]] = [i for i in client.lists[entry["id"]] if i["videoId"] != "v2"]  # removed by the person
    report, entry = run(client, plan(8, 9, 1, 2, 3), entry)
    assert videos(client, entry) == ["v8", "v9", "mine", "v1", "v3"]
    assert report["added"] == 2 and report["in_order"] and not report["new"]
    report, entry = run(client, plan(8, 9, 1, 2, 3), entry)
    assert report["added"] == 0 and len(client.lists) == 1 and len(videos(client, entry)) == 5


def test_stopped_run_continues_without_doubles():
    client, saved = Fake(crash_after=100), {}
    with pytest.raises(ConnectionError):
        sync(client, "L", plan(*range(130)), None, lambda e: saved.update(json.loads(json.dumps(e))))
    assert len(saved["done"]) == 50
    report, entry = run(client, plan(*range(130)), saved)
    assert videos(client, entry) == [f"v{n}" for n in range(130)] and report["in_order"]


def test_reports_what_youtube_skipped_and_tries_again():
    client = Fake(refuse=["v2"])
    report, entry = run(client, plan(1, 2, 3))
    assert report["missing"] == ["Song 2"] and report["in_order"] and "k2" not in entry["done"]
    client.refuse = set()
    report, entry = run(client, plan(1, 2, 3), entry)
    assert report["added"] == 1 and sorted(videos(client, entry)) == ["v1", "v2", "v3"]


def test_playlist_deleted_on_youtube_is_made_again():
    client = Fake()
    _, entry = run(client, plan(1))
    client.lists.clear()
    report, again = run(client, plan(1), entry)
    assert report["new"] and again["id"] != entry["id"]


def test_there_is_no_way_to_remove_songs():
    source = open(youtube.__file__, encoding="utf-8").read()
    assert "remove_playlist_items" not in source and "delete_playlist" not in source


def test_account_without_a_channel_is_explained(monkeypatch):
    class Client:
        def __init__(self, login):
            pass

        def get_account_info(self):
            return {"accountName": "New", "channelHandle": None}
    monkeypatch.setattr(youtube, "YTMusic", Client)
    with pytest.raises(LoginError, match="channel"):
        connect(BASH)
