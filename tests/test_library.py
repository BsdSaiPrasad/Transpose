import pytest

from transpose_playlists.library import ExportError, read_playlist

HEAD = "Track URI,ISRC,Track Name,Album Name,Artist Name(s),Duration (ms)\n"


def test_reads_order_repeats_and_bom():
    name, tracks = read_playlist("Liked_Songs.csv", "\ufeff" + HEAD + 'u1,I1,One,A,"X;Y",61000\nu2,I2,రెండు,B,Z,1500\nu1,I1,One,A,X,61000\n')
    assert name == "Liked Songs"
    assert [t["title"] for t in tracks] == ["One", "రెండు", "One"]
    assert [t["key"] for t in tracks] == ["u1", "u2", "u1#2"]
    assert tracks[0]["artist"] == "X, Y" and tracks[0]["seconds"] == 61


def test_second_download_is_the_same_playlist():
    row = HEAD + "u1,I1,One,A,X,1000\n"
    assert read_playlist("Liked_Songs (1).csv", row)[0] == read_playlist("Liked_Songs.csv", row)[0]


@pytest.mark.parametrize("text", ["", "hello", "a,b\n1,2\n", HEAD])
def test_other_files_are_refused(text):
    with pytest.raises(ExportError):
        read_playlist("x.csv", text)
