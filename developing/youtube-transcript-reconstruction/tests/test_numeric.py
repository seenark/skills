from __future__ import annotations

from scripts.numeric import compare_candidates, extract_numeric_candidates, extract_numeric_claims


def by_raw(text: str, raw: str):
    return next(item for item in extract_numeric_candidates(text) if item.raw == raw)


def test_thai_english_units_and_risk_kinds() -> None:
    candidates = extract_numeric_candidates(
        "รองเท้ายาว 265 มิล หรือ 26.5 ซม. ไซซ์ 10 US และ 9 UK น้ำหนัก 227 กรัม ราคา 5,400 บาท"
    )
    values = {candidate.raw: candidate for candidate in candidates}
    assert values["265 มิล"].unit == "mm"
    assert values["26.5 ซม."].unit == "cm"
    assert values["10 US"].kind == "shoe_size"
    assert values["9 UK"].kind == "shoe_size"
    assert all(values[key].risk == "high" for key in (
        "265 มิล",
        "10 US",
        "9 UK",
        "227 กรัม",
        "5,400 บาท",
    ))
    assert values["26.5 ซม."].risk in {"low", "high"}


def test_equivalent_dimensions_and_conflicts_do_not_change_display_units() -> None:
    mm = [by_raw("foot length 280 mm", "280 mm")]
    cm = [by_raw("foot length 28.0 cm", "28.0 cm")]
    conflict = [by_raw("foot length 277 mm", "277 mm")]
    assert compare_candidates(mm, cm) == "agree"
    assert mm[0].unit == "mm" and cm[0].unit == "cm"
    assert compare_candidates(mm, conflict) == "conflict"
    assert by_raw("foot length 280 cm", "280 cm").unit == "cm"


def test_time_ranges_are_one_pace_candidate() -> None:
    candidate = by_raw("pace 4:45–4:47", "4:45–4:47")
    assert candidate.kind == "pace"
    assert candidate.unit == "s/km"
    assert candidate.value == 285
    assert candidate.value_end == 287


def test_claims_preserve_source_only_and_conflict_values() -> None:
    claims = extract_numeric_claims(7, "foot length 227 mm", "foot length 277 mm")
    assert claims and claims[0].status == "conflict"
    assert claims[0].youtube_candidates[0].raw == "227 mm"
    only = extract_numeric_claims(8, "", "version 3")
    assert only and only[0].status == "single_source"
