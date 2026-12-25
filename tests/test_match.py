from transpose_playlists.match import best_guess, judge, match, same_artist


def song(title, artist, album, seconds, isrc=""):
    return {"title": title, "artist": artist, "album": album, "seconds": seconds, "isrc": isrc}


def why(ours, theirs):
    return judge(song(*ours), song(*theirs))[1]


def test_same_recording_is_sure():
    assert why(("Kesariya", "Pritam, Arijit Singh", "Brahmastra", 268),
               ('Kesariya (From "Brahmastra")', "Arijit Singh", 'Kesariya (From "Brahmastra")', 268)) == []


def test_shortened_artist_names():
    assert same_artist("ranjith govind", "ranjith") > 0.9
    assert same_artist("devi sri prasad", "dsp") == 1
    assert same_artist("k k", "kk") == 1
    assert same_artist("pixies", "white wives") < 0.75


def test_wrong_language_is_never_sure():
    ours = ("Srivalli (Telugu)", "Sid Sriram", "Pushpa (Telugu)", 221)
    assert "different language" in why(ours, ("Srivalli (Tamil)", "Sid Sriram", "Pushpa (Tamil)", 221))
    assert why(ours, ("Srivalli", "Sid Sriram", "Pushpa", 221)) == ["language not certain"]


def test_wrong_versions_are_never_sure():
    original = ("Until I Found You", "Stephen Sanchez", "Until I Found You", 178)
    assert "different version" in why(original, ("Until I Found You (Em Beihold Version)", "Stephen Sanchez, Em Beihold", "X", 177))
    assert "different version" in why(("Resonance - Slowed", "Home", "Odyssey", 212), ("Resonance", "Home", "Odyssey", 212))
    assert "different version" in why(("Such Keh Raha Hai", "KK", "RHTDM", 329), ("Such Keh Raha Hai - Jhankar Beats", "K.K.", "RHTDM", 330))
    assert "different version" in why(("Tout donner - Guitar Version", "A", "B", 144), ("Tout donner", "A", "Tout donner", 145))


def test_remaster_is_the_same_song():
    assert why(("Army Dreamers - 2018 Remaster", "Kate Bush", "Never for Ever (2018 Remaster)", 179),
               ("Army Dreamers", "Kate Bush", "Never for Ever", 180)) == []


def test_an_artists_own_cover_is_the_best_guess():
    ours = song("Where Is My Mind? - Retrowave", "The Motion", "Where Is My Mind? - Retrowave", 220)
    rows = [("other", "You're On My Mind", "MSM Retrowave", 219),
            ("theirs", "The Pixies - Where Is My Mind (Retrowave Cover Long Version)", "The Motion", 208),
            ("stranger", "Where Is My Mind (Retrowave Cover)", "Somebody", 220)]
    options = [{"id": i, **song(t, a, "", s)} for i, t, a, s in rows]
    for o in options:
        o["score"], o["why"] = judge(ours, o)
    options.sort(key=lambda o: (bool(o["why"]), -o["score"]))
    assert options[0]["id"] == "theirs" and options[0]["why"] and best_guess(ours, options) == "theirs"


def test_best_guess_avoids_covers_and_coin_tosses():
    ours = song("Where Is My Mind? - 2007 Remaster", "Pixies", "Surfer Rosa", 235)
    options = [("cover", "White Wives", "Situationist EP", 235), ("real", "Pixies", "Death to the Pixies", 230)]
    options = [{"id": i, **song("Where Is My Mind?", a, b, s)} for i, a, b, s in options]
    for o in options:
        o["score"], o["why"] = judge(ours, o)
    options.sort(key=lambda o: -o["score"])
    assert best_guess(ours, options) == "real"

    ours = song("Srivalli (Telugu)", "Sid Sriram", "Pushpa (Telugu)", 221)
    options = [{"id": i, **song("Srivalli", "Sid Sriram", "Pushpa", 221)} for i in ("tamil", "telugu")]
    for o in options:
        o["score"], o["why"] = judge(ours, o)
    assert best_guess(ours, options) is None
    assert best_guess(ours, []) is None


class Search:
    def __init__(self, songs, by_isrc=()):
        self.songs, self.by_isrc, self.queries = songs, by_isrc, []

    def search(self, query, filter, limit):
        self.queries.append(query)
        rows = self.by_isrc if query == "ISRC1" else self.songs if filter == "songs" else []
        return [{"videoId": i, "title": t, "artists": [{"name": a}], "album": {"name": b}, "duration_seconds": s} for i, t, a, b, s in rows]


def test_finds_the_language_in_video_titles():
    ours = song("Sulthana", "Sri Krishna, Mohan Krishna", "Kgf Chapter 2 [TELUGU]", 225)

    class Videos:
        def search(self, query, filter, limit):
            rows = [("hindi", "Sulthan", "Brijesh, Mohan Krishna", "K G F - 2", 226)]
            if filter == "videos" and "telugu" in query:
                rows = [("telugu", "Sulthana Lyrical(Telugu) | KGF Chapter 2 | Yash", "Mohan Krishna, Brijesh", None, 228),
                        ("cover", "Sulthana Cover (Telugu) | KGF Chapter 2", "Mohan Krishna", None, 225)]
            return [{"videoId": i, "title": t, "artists": [{"name": a}], "album": b and {"name": b}, "duration_seconds": s} for i, t, a, b, s in rows]
    found = match(Videos(), ours)
    assert found["sure"] and found["options"][0]["id"] == "telugu"


def test_match_stops_when_sure_and_uses_isrc_for_language():
    sure = Search([("aaa", "As It Was", "Harry Styles", "Harry's House", 168)])
    assert match(sure, song("As It Was", "Harry Styles", "Harry's House", 167))["sure"] and len(sure.queries) == 1

    ours = song("Srivalli (Telugu)", "Sid Sriram", "Pushpa (Telugu)", 221, "ISRC1")
    row = ("ttt", "Srivalli", "Sid Sriram", "Pushpa", 221)
    found = match(Search([("xxx", *row[1:]), row], [row]), ours)
    assert found["sure"] and found["options"][0]["id"] == "ttt"
    assert not match(Search([]), ours)["sure"]
    unlucky, lucky = Search([row]), Search([row], [row])
    assert not match(unlucky, ours)["sure"] and match(unlucky, ours, [lucky])["sure"]
