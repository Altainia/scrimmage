"""Lists of things from FRC seasons (fields, game pieces) are newest season first."""

from scrimmage.years import newest_first, year_of


def test_year_of_reads_a_leading_season():
    assert year_of("2026") == 2026 and year_of("2026-bump") == 2026 and year_of("2023-charge-station") == 2023
    assert year_of("ladder") is None and year_of("reef") is None and year_of("20260") is None
    assert year_of(None) is None


def test_newest_first_keeps_undated_after_in_their_order():
    names = ["2013", "ladder", "2026-bump", "2024", "intake", "2026", "2013-pyramid", "station"]
    assert newest_first(names) == ["2026", "2026-bump", "2024", "2013", "2013-pyramid", "ladder", "intake", "station"]
    assert newest_first([{"k": "2020"}, {"k": None}, {"k": "2022"}], key=lambda x: x["k"]) == \
        [{"k": "2022"}, {"k": "2020"}, {"k": None}]


def test_the_test_tabs_fields_are_newest_first():
    from scrimmage.assembler.test_session import field_choices
    files = [f["file"] for f in field_choices()]
    assert files[0] is None   # the plain field stays first
    dated = [f for f in files[1:] if year_of(f) is not None]
    assert files[1:len(dated) + 1] == dated, "every dated field before the undated ones"
    years = [year_of(f) for f in dated]
    assert years == sorted(years, reverse=True) and years[0] == 2026
    assert files[1:4] == ["2026", "2026-bump", "2026-trench"]


def _newest_first(names):
    years = [year_of(n) for n in names]
    dated = [y for y in years if y is not None]
    return dated == sorted(dated, reverse=True) and years[:len(dated)] == dated


def test_game_piece_lists_are_newest_first():
    from scrimmage.bench.fields import choices
    from scrimmage.launcher.inputs import PRESETS
    pieces = choices("pieces", {})
    assert sorted(pieces) == sorted([*PRESETS["ball"], *PRESETS["piece"]]) and _newest_first(pieces)
    assert pieces[0] == "2026-fuel"


def test_the_palettes_and_measures_ball_lists_are_newest_first():
    from scrimmage.blocks import palette
    from scrimmage.launcher.inputs import PRESETS
    assert palette.ball_presets() == newest_first(PRESETS["ball"])
    assert palette.piece_presets() == {"balls": newest_first(PRESETS["ball"]), "pieces": newest_first(PRESETS["piece"])}
    assert _newest_first(palette.ball_presets()) and _newest_first(palette.piece_presets()["pieces"])
