import math

import pandas as pd

from movie_rec.data_loader import build_embedding_text, dataframe_to_movies, parse_json_names


def test_parse_json_names_basic():
    raw = '[{"id": 28, "name": "Action"}, {"id": 12, "name": "Adventure"}]'
    assert parse_json_names(raw) == ["Action", "Adventure"]
    assert parse_json_names(raw, limit=1) == ["Action"]


def test_parse_json_names_handles_garbage():
    assert parse_json_names(None) == []
    assert parse_json_names(float("nan")) == []
    assert parse_json_names("not json") == []
    assert parse_json_names('{"name": "x"}') == []


def test_embedding_text_format():
    text = build_embedding_text("Heat", ["Crime"], "Cops and robbers.", ["heist"], ["Al Pacino"])
    assert text == "Title: Heat. Genres: Crime. Summary: Cops and robbers. Keywords: heist. Starring: Al Pacino."
    text = build_embedding_text("Heat", ["Crime"], "Cops and robbers.", ["heist"], ["Al Pacino"], "Michael Mann", 1995)
    assert text.endswith("Starring: Al Pacino. Directed by Michael Mann. Released 1995.")


def test_dataframe_to_movies_missing_fields():
    df = pd.DataFrame(
        [
            {"id": 1, "title": "A", "overview": float("nan"), "genres": "[]", "keywords": None, "cast": None,
             "runtime": float("nan"), "vote_average": 7.0, "vote_count": 5, "release_date": "1999-03-31"},
            {"id": 2, "title": "", "overview": "x", "genres": "[]", "keywords": "[]", "cast": "[]",
             "runtime": 100, "vote_average": 1, "vote_count": 1, "release_date": None},
        ]
    )
    movies = dataframe_to_movies(df)
    assert len(movies) == 1  # empty title dropped
    m = movies[0]
    assert m.runtime is None and m.overview == "" and m.release_year == 1999
    assert "No summary available" in m.text_for_embedding


def test_full_catalog_loads(catalog):
    assert len(catalog) == 4803
    assert len({m.movie_id for m in catalog}) == 4803
    avatar = next(m for m in catalog if m.title == "Avatar")
    assert avatar.top_cast == ["Sam Worthington", "Zoe Saldana", "Sigourney Weaver"]
    assert "Science Fiction" in avatar.genres
    assert avatar.runtime == 162
    assert avatar.director == "James Cameron"
    assert "Directed by James Cameron" in avatar.text_for_embedding
    assert not math.isnan(avatar.vote_average)
