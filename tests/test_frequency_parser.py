import pytest

from medifact.services.frequency_parser import parse_duration, parse_frequency, parse_timing


@pytest.mark.parametrize("raw,times,slots", [
    ("OD", 1, ["morning"]), ("1+0+0", 1, ["morning"]), ("1-0-0", 1, ["morning"]), ("subah", 1, ["morning"]),
    ("0+0+1", 1, ["night"]), ("HS", 1, ["night"]), ("raat", 1, ["night"]), ("at night", 1, ["night"]),
    ("BD", 2, ["morning", "night"]), ("BID", 2, ["morning", "night"]), ("1+0+1", 2, ["morning", "night"]),
    ("1-0-1", 2, ["morning", "night"]),
    ("TDS", 3, ["morning", "afternoon", "night"]), ("TID", 3, ["morning", "afternoon", "night"]),
    ("1+1+1", 3, ["morning", "afternoon", "night"]), ("1-1-1", 3, ["morning", "afternoon", "night"]),
    ("QID", 4, ["morning", "afternoon", "evening", "night"]),
    ("1+1+1+1", 4, ["morning", "afternoon", "evening", "night"]),
    ("b.d.", 2, ["morning", "night"]), ("½+0+½", 2, ["morning", "night"]),
])
def test_frequency_table(raw, times, slots):
    r = parse_frequency(raw)
    assert r.known and not r.as_needed
    assert r.times_per_day == times
    assert [s for s, _ in r.slots] == slots


def test_qid_fixed_times():
    for raw in ("QID", "1+1+1+1"):
        assert [t for _, t in parse_frequency(raw).slots] == ["08:00", "13:00", "18:00", "22:00"]


@pytest.mark.parametrize("raw", ["SOS", "PRN", "when needed", "sos (for fever)", "as needed"])
def test_as_needed_has_no_slots(raw):
    r = parse_frequency(raw)
    assert r.known and r.as_needed and r.slots == []
    assert r.label == "Take only when needed (as written)"


@pytest.mark.parametrize("raw", [None, "", "take as advised", "xyz", "0+0+0", "  "])
def test_unknown_is_null_and_flagged(raw):
    r = parse_frequency(raw)
    assert not r.known and r.parsed_code is None


@pytest.mark.parametrize("raw,expected", [
    ("AC", "before meal"), ("khane se pehle", "before meal"), ("کھانے سے پہلے", "before meal"),
    ("PC", "after meal"), ("khane ke baad", "after meal"), ("After meal", "after meal"), ("کھانے کے بعد", "after meal"),
    ("at night", "at night"), (None, None), ("with water", None),
])
def test_timing(raw, expected):
    assert parse_timing(raw) == expected


@pytest.mark.parametrize("raw,days", [
    ("x 5 days", 5), ("5/7", 5), ("1/52", 7), ("2/52", 14), ("1/12", 30), ("3 months", 90), ("x 3 months", 90),
    ("x 30 days", 30), ("X30 days", 30), ("2 weeks", 14), ("* 5 days", 5), (None, None), ("", None),
    ("continue", None), ("0 days", None),
])
def test_duration(raw, days):
    assert parse_duration(raw) == days
