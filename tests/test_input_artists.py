from __future__ import annotations

from pathlib import Path

from spotify_tools.input_artists import load_artist_inputs


def test_load_artist_inputs_csv_prefers_artist_column(tmp_path: Path) -> None:
    path = tmp_path / "artists.csv"
    path.write_text("artist,artist_id\nName A,AAAAAAAAAAAAAAAAAAAAAA\nName B,BBBBBBBBBBBBBBBBBBBBBB\n", encoding="utf-8")

    assert load_artist_inputs(path) == ["Name A", "Name B"]


def test_load_artist_inputs_csv_uses_artist_id_column_when_present(tmp_path: Path) -> None:
    path = tmp_path / "resolved.csv"
    path.write_text(
        "input,input_norm,artist_id,artist_name,source,reason\n"
        "Above & Beyond,above & beyond,AAAAAAAAAAAAAAAAAAAAAA,Above & Beyond,auto,single_candidate\n"
        "Test,test,BBBBBBBBBBBBBBBBBBBBBB,Test,auto,single_candidate\n",
        encoding="utf-8",
    )

    assert load_artist_inputs(path) == ["AAAAAAAAAAAAAAAAAAAAAA", "BBBBBBBBBBBBBBBBBBBBBB"]


def test_load_artist_inputs_csv_falls_back_to_first_column(tmp_path: Path) -> None:
    path = tmp_path / "artists.csv"
    path.write_text("name\nOne\nTwo\n", encoding="utf-8")

    assert load_artist_inputs(path) == ["name", "One", "Two"]

