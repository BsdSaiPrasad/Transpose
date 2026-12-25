import base64
import http.client
import io
import json
import os
import threading
import time
import zipfile
from importlib import import_module
from types import SimpleNamespace

import pytest

from transpose_playlists import app as app_module
from transpose_playlists import youtube
from transpose_playlists.app import App, Store
from transpose_playlists.server import Server
from test_youtube import BASH, Fake

CSV = "Track URI,Track Name,Album Name,Artist Name(s),Duration (ms)\n"


class Search:
    def search(self, query, filter, limit):
        if "Broken" in query:
            raise ConnectionError
        title = "Sure Song" if "Sure" in query else "Other"
        return [{"videoId": "sure1234567" if title == "Sure Song" else "other123456", "title": title, "artists": [{"name": "Singer"}],
                 "album": {"name": "Album"}, "duration_seconds": 100}]


class Account(Fake):
    def __init__(self, login=None):
        super().__init__()

    def get_account_info(self):
        return {"accountName": "Spare", "channelHandle": "@spare"}


@pytest.fixture
def server(tmp_path, monkeypatch):
    account = Account()
    monkeypatch.setattr(app_module, "YTMusic", Search)
    monkeypatch.setattr(youtube, "YTMusic", lambda login: account)
    for module in (youtube, import_module("transpose_playlists.match")):  # only there: wait() below needs the real one
        monkeypatch.setattr(module, "time", SimpleNamespace(sleep=lambda s: None))
    server = Server(App(Store(tmp_path)))
    server.account = account
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def file(text):
    return base64.b64encode(text if isinstance(text, bytes) else text.encode()).decode()


def ask(server, path, body=None, **headers):
    headers = {"X-Token": server.token} | {k.replace("_", "-"): v for k, v in headers.items()}
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), headers)
    reply = connection.getresponse()
    text = reply.read().decode()
    return reply.status, json.loads(text) if path.startswith("/api") else text, reply


def wait(server, phase):
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        state = ask(server, "/api/state")[1]
        if state["phase"] == phase:
            return state
        time.sleep(0.01)
    raise AssertionError(state)


def test_whole_flow_and_login_is_never_saved(server, tmp_path):
    ask(server, "/api/add", {"name": "Mix.csv", "file": file(CSV + "u1,Sure Song,Album,Singer,100000\nu2,Strange,X,Nobody,5000\nu1,Sure Song,Album,Singer,100000\n")})
    ask(server, "/api/match", {})
    state = wait(server, "review")
    assert state["songs"] == 2 and [s["title"] for s in state["review"]] == ["Strange"]
    assert ask(server, "/api/create", {})[0] == 400  # not connected yet
    assert ask(server, "/api/choose", {"choices": {"u2": "javascript:x"}})[0] == 400
    assert ask(server, "/api/choose", {"choices": {"u2": "chosen12345"}})[0] == 200
    status, state, _ = ask(server, "/api/connect", {"login": BASH})
    assert status == 200 and state["account"] == "Spare" and "fake" not in json.dumps(state)
    ask(server, "/api/create", {})
    state = wait(server, "done")
    assert state["reports"][0]["songs"] == 3 and state["reports"][0]["in_order"] and state["account"] is None
    assert server.app.client is None
    saved = (tmp_path / "data.json").read_text()
    assert "SAPISID" not in saved and "fake" not in saved and "chosen12345" in saved
    if os.name == "posix":
        assert (tmp_path / "data.json").stat().st_mode & 0o777 == 0o600

    ask(server, "/api/restart", {})  # a newer export of the same playlist
    ask(server, "/api/add", {"name": "Mix (1).csv", "file": file(CSV + "u3,Sure Song 3,Album,Singer,100000\nu1,Sure Song,Album,Singer,100000\nu2,Strange,X,Nobody,5000\n")})
    ask(server, "/api/match", {})
    wait(server, "review")
    ask(server, "/api/choose", {"choices": {"u3": "newest12345"}})
    ask(server, "/api/connect", {"login": BASH})
    ask(server, "/api/create", {})
    assert wait(server, "done")["reports"][0]["added"] == 1
    assert [i["videoId"] for i in server.account.lists["PL1"]] == ["newest12345", "sure1234567", "chosen12345", "sure1234567"]


def test_failed_searches_are_reported_and_retried(server):
    ask(server, "/api/add", {"name": "a.csv", "file": file(CSV + "u1,Broken,A,S,1000\n")})
    ask(server, "/api/match", {})
    state = wait(server, "review")
    assert state["failed"] == 1 and "u1" not in server.app.store.data["matches"]


def test_other_sites_and_programs_are_refused(server):
    port = server.server_port
    assert ask(server, "/api/state", X_Token="wrong")[0] == 404
    assert ask(server, "/api/restart", {}, X_Token="")[0] == 403
    assert ask(server, "/api/restart", {}, Origin="https://evil.example")[0] == 403
    assert ask(server, "/api/restart", {}, Host=f"evil.example:{port}")[0] == 403
    assert ask(server, "/", Host="evil.example")[0] == 404
    assert ask(server, "/api/restart", {}, Origin=f"http://127.0.0.1:{port}")[0] == 200
    assert server.server_address[0] == "127.0.0.1"


def test_page_is_locked_down(server):
    status, page, reply = ask(server, "/")
    policy = reply.getheader("Content-Security-Policy")
    assert status == 200 and server.token not in page and "NONCE" not in page
    assert "default-src 'none'" in policy and "unsafe" not in policy
    assert "innerHTML" not in page and reply.getheader("Cache-Control") == "no-store"


def test_bad_requests_do_not_break_it(server):
    assert ask(server, "/api/add", {"name": "x.csv", "file": "not base64!"})[0] == 400
    assert ask(server, "/api/add", {})[0] == 400
    assert ask(server, "/api/nothing", {})[0] == 404
    assert ask(server, "/api/connect", {"login": "hello"})[0] == 400
    assert ask(server, "/api/state")[1]["phase"] == "add"


def test_damaged_save_file_is_set_aside(tmp_path):
    (tmp_path / "data.json").write_text("{oops")
    assert Store(tmp_path).data["matches"] == {} and (tmp_path / "data.broken.json").exists()


def test_many_playlists_at_once_from_a_zip(server):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("exports/Road_Trip.csv", CSV + "u1,One,A,B,1000\n")
        archive.writestr("exports/Gym.csv", CSV + "u2,Two,A,B,1000\nu3,Three,A,B,1000\n")
        archive.writestr("exports/Empty.csv", CSV)
        archive.writestr("notes.txt", "hello")
    state = ask(server, "/api/add", {"name": "spotify_playlists.zip", "file": file(data.getvalue())})[1]
    state = ask(server, "/api/add", {"name": "Extra.csv", "file": file(CSV + "u4,Four,A,B,1000\n")})[1]
    assert [(p["name"], p["songs"]) for p in state["playlists"]] == [("Road Trip", 1), ("Gym", 2), ("Extra", 1)]
    assert ask(server, "/api/add", {"name": "bad.zip", "file": file(b"PK nope")})[0] == 400


def test_refused_playlist_keeps_matches_and_can_be_tried_again(server):
    ask(server, "/api/add", {"name": "a.csv", "file": file(CSV + "u1,Sure Song,Album,Singer,100000\n")})
    ask(server, "/api/match", {})
    wait(server, "review")
    ask(server, "/api/connect", {"login": BASH})
    server.account.blocked = True
    ask(server, "/api/create", {})
    state = wait(server, "review")
    for _ in range(500):  # the message arrives just after the phase
        state = ask(server, "/api/state")[1]
        if state["error"]:
            break
        time.sleep(0.01)
    assert "Try later" in state["error"] and state["account"] == "Spare" and "fake" not in json.dumps(state)
    server.account.blocked = False
    ask(server, "/api/create", {})
    assert wait(server, "done")["reports"][0]["songs"] == 1


def test_secrets_never_reach_the_screen_or_the_terminal(server, capfd, monkeypatch):
    def explode(*args, **kwargs):
        raise RuntimeWarning(BASH)
    ask(server, "/api/add", {"name": "a.csv", "file": file(CSV + "u1,Strange,Album,Singer,100000\n")})
    ask(server, "/api/match", {})
    wait(server, "review")
    monkeypatch.setattr(app_module.judge, "suggest", explode)
    ask(server, "/api/suggest", {"service": "Groq", "key": "gsk_topsecret"})
    ask(server, "/api/connect", {"login": BASH})
    time.sleep(0.1)
    state = json.dumps(ask(server, "/api/state")[1])
    printed = "".join(capfd.readouterr())
    for secret in ("fake/x", "SAPISIDHASH", "gsk_topsecret"):
        assert secret not in state and secret not in printed


def test_going_back_keeps_files_choices_and_login(server):
    ask(server, "/api/add", {"name": "a.csv", "file": file(CSV + "u1,Strange,A,S,1000\n")})
    ask(server, "/api/match", {})
    wait(server, "review")
    ask(server, "/api/choose", {"choices": {"u1": "chosen12345"}})
    ask(server, "/api/connect", {"login": BASH})
    state = ask(server, "/api/back", {})[1]
    assert state["phase"] == "add" and [p["name"] for p in state["playlists"]] == ["a"]
    ask(server, "/api/add", {"name": "b.csv", "file": file(CSV + "u2,Sure Song,Album,Singer,100000\n")})
    ask(server, "/api/match", {})
    state = wait(server, "review")
    assert state["songs"] == 2 and state["review"][0]["choice"] == "chosen12345" and state["account"] == "Spare"
    ask(server, "/api/create", {})
    wait(server, "done")
    assert ask(server, "/api/back", {})[0] == 400  # finished: start a new move instead


def test_unused_login_is_dropped(server):
    ask(server, "/api/connect", {"login": BASH})
    server.app._expire(object())
    assert server.app.client is not None
    server.app._expire(server.app.client)
    assert server.app.client is None


def test_new_rules_search_again_but_keep_decisions(tmp_path):
    (tmp_path / "data.json").write_text(json.dumps({"rules": 1, "matches": {"a": {}}, "choices": {"a": "x"}}))
    assert Store(tmp_path).data["matches"] == {} and Store(tmp_path).data["choices"] == {"a": "x"}
