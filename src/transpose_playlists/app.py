"""The steps behind the page: add, match, review, connect, create."""
import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from ytmusicapi import YTMusic

from . import judge, youtube
from .library import read_file
from .match import RULES, best_guess, match

SAMPLE = """Track Name,Artist Name(s),Album Name,Duration (ms)
Blinding Lights,The Weeknd,After Hours,200040
As It Was,Harry Styles,Harry's House,167303
Until I Found You,Stephen Sanchez,Until I Found You,177720
Kesariya,"Pritam,Arijit Singh,Amitabh Bhattacharya",Brahmastra,268000
Vaathi Coming,"Anirudh Ravichander,Gana Balachandar",Master,228000
Srivalli (Telugu),"Devi Sri Prasad,Sid Sriram",Pushpa The Rise (Telugu),221000
Tum Hi Ho,"Mithoon,Arijit Singh",Aashiqui 2,262000
Where Is My Mind? - 2007 Remaster,Pixies,Surfer Rosa (2007 Remaster),235000
"""


IDLE = 30 * 60  # seconds before an unused login is dropped


class Store:
    """Matches and progress, so a second run is quick. Holds no login and no API key."""

    def __init__(self, folder=None):
        self.path = Path(folder or Path.home() / ".transpose") / "data.json"
        self.lock = threading.RLock()
        self.clear_memory()
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                self.data |= {k: v for k, v in saved.items() if k in self.data and isinstance(v, dict)}
                if saved.get("rules") != RULES:
                    self.data["matches"] = {}
        except FileNotFoundError:
            pass
        except ValueError:  # damaged file
            self.path.replace(self.path.with_suffix(".broken.json"))

    def clear_memory(self):
        self.data = {"matches": {}, "choices": {}, "accounts": {}}

    def save(self):
        with self.lock:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump(self.data | {"rules": RULES}, f, ensure_ascii=False)
            os.replace(temporary, self.path)

    def forget(self):
        with self.lock:
            self.clear_memory()
            self.path.unlink(missing_ok=True)


class App:
    def __init__(self, store=None):
        self.store = store or Store()
        self.lock = threading.RLock()
        self.playlists = {}
        self.phase = "add"  # add, matching, review, creating, done
        self.progress = {"done": 0, "total": 0, "label": ""}
        self.error = ""
        self.failed = 0
        self.suggesting = False
        self.suggestions = {}
        self.reports = []
        self.sign_out()

    def _start(self, work):
        def run():
            try:
                work()
            except (youtube.LoginError, judge.JudgeError) as error:
                self.error = str(error)
            except RuntimeError as error:
                self.error = str(error)
            except Exception as error:  # details could quote a request, so show only the kind
                self.error = f"YouTube Music could not be reached or changed something ({type(error).__name__}). Try again."
        threading.Thread(target=run, daemon=True).start()

    # ---------- add ----------

    def add(self, filename, data):
        with self.lock:
            self._require("add", "review", "done")
            self.playlists.update(read_file(filename, data))
            self.phase, self.error, self.reports = "add", "", []

    def remove(self, name):
        with self.lock:
            self._require("add")
            self.playlists.pop(name, None)

    def back(self):
        """Return to the files. Matches, choices and the login stay as they are."""
        with self.lock:
            self._require("add", "review")
            self.phase, self.error = "add", ""

    def _require(self, *phases):
        if self.phase not in phases:
            raise ValueError("Wait for the current step to finish.")

    def _songs(self):
        return {t["song"]: t for tracks in self.playlists.values() for t in tracks}

    # ---------- match ----------

    def match(self):
        with self.lock:
            self._require("add", "review")
            if not self.playlists:
                raise ValueError("Add a playlist first.")
            self.phase, self.error, self.failed = "matching", "", 0
            known = self.store.data["matches"]
            todo = [t for song, t in self._songs().items() if song not in known]
            self.progress = {"done": 0, "total": len(todo), "label": "Finding your songs"}

        def work():
            try:
                clients = [YTMusic() for _ in range(3)] if todo else []
                with ThreadPoolExecutor(6) as pool:
                    jobs = {pool.submit(match, clients[0], t, clients[1:]): t["song"] for t in todo}
                    for n, job in enumerate(as_completed(jobs), 1):
                        try:
                            known[jobs[job]] = job.result()
                        except Exception:
                            self.failed += 1
                        self.progress["done"] = n
                        if n % 50 == 0:
                            self.store.save()
                self.store.save()
            finally:
                self.phase = "review"
        self._start(work)

    # ---------- review ----------

    def _video(self, song):
        """The chosen video, "" for a skipped song, or None when nobody has decided yet."""
        choice = self.store.data["choices"].get(song)
        found = self.store.data["matches"].get(song)
        if choice is not None:
            return choice
        return found["options"][0]["id"] if found and found["sure"] else None

    def _unsure(self):
        matches = self.store.data["matches"]
        return [{**t, "options": matches.get(s, {}).get("options", [])} for s, t in self._songs().items()
                if not matches.get(s, {}).get("sure")]

    def choose(self, choices):
        with self.lock:
            self._require("review")
            songs = self._songs()
            for song, video in choices.items():
                if song not in songs or not (video is None or re.fullmatch(r"([\w-]{11})?", str(video))):
                    raise ValueError("That is not a YouTube link.")
            for song, video in choices.items():
                if video is None:
                    self.store.data["choices"].pop(song, None)
                else:
                    self.store.data["choices"][song] = video
            self.store.save()

    def suggest(self, service, key):
        with self.lock:
            self._require("review")
            if self.suggesting:
                return
            songs = [s for s in self._unsure() if s["options"] and self._video(s["song"]) is None]
            self.suggesting, self.error = True, ""

        def work():
            try:
                judge.suggest(service, key, songs, lambda done, picks: self.suggestions.update(picks))
            finally:
                self.suggesting = False
        self._start(work)

    # ---------- connect and create ----------

    def connect(self, text):
        client, name, account = youtube.connect(text)
        with self.lock:
            self.client, self.account_name, self.account = client, name, account
            self.error = ""
        forget = threading.Timer(IDLE, self._expire, [client])
        forget.daemon = True
        forget.start()

    def _expire(self, client):
        """Do not keep a login around when somebody walks away."""
        with self.lock:
            if self.client is client and self.phase != "creating":
                self.sign_out()

    def sign_out(self):
        self.client = self.account_name = self.account = None

    def use_another_account(self):
        with self.lock:
            self._require("review")
            self.sign_out()
            self.error = ""

    def create(self):
        with self.lock:
            self._require("review")
            if not self.client:
                raise ValueError("Connect YouTube Music first.")
            plans = {name: [(t["key"], self._video(t["song"]), t["title"]) for t in tracks if self._video(t["song"])]
                     for name, tracks in self.playlists.items()}
            plans = {name: plan for name, plan in plans.items() if plan}
            if not plans:
                raise ValueError("There are no matched songs to add.")
            self.phase, self.error, self.reports = "creating", "", []
            client, saved = self.client, self.store.data["accounts"].setdefault(self.account, {})
            self.progress = {"done": 0, "total": sum(map(len, plans.values())), "label": ""}

        def work():
            finished = False
            try:
                before = 0
                for name, plan in plans.items():
                    self.progress |= {"done": before, "label": name}

                    def save(entry, name=name):
                        saved[name] = entry
                        self.store.save()

                    def step(added, start=before):
                        self.progress["done"] = start + added

                    self.reports.append(youtube.sync(client, name, plan, saved.get(name), save, step))
                    before += len(plan)
                finished = True
            finally:
                if finished:
                    self.sign_out()  # the login is not needed any more
                self.phase = "done" if finished else "review"
        self._start(work)

    def restart(self):
        with self.lock:
            self._require("add", "review", "done")
            self.playlists, self.phase, self.error, self.reports, self.suggestions = {}, "add", "", [], {}
            self.sign_out()

    def forget(self):
        self.restart()
        self.store.forget()

    # ---------- what the page shows ----------

    def view(self):
        with self.lock:
            view = {"phase": self.phase, "error": self.error, "progress": self.progress, "failed": self.failed,
                    "suggesting": self.suggesting, "account": self.account_name, "reports": self.reports,
                    "playlists": [{"name": n, "songs": len(t)} for n, t in self.playlists.items()]}
            if self.phase == "review":
                songs = self._songs()
                view["songs"] = len(songs)
                view["review"] = [
                    {k: s[k] for k in ("song", "title", "artist", "album", "seconds")} | {
                        "options": s["options"], "choice": self.store.data["choices"].get(s["song"]),
                        "suggestion": self.suggestions.get(s["song"]),
                        "likely": best_guess(s, s["options"])}
                    for s in self._unsure()]
            return view
