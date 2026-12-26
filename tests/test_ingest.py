"""Library-level checks of the upload front door (the API tests cover the same codes through HTTP)."""
import pytest

from fuelco2 import ingest

from api.helpers import csv_bytes


def test_a_clean_file_is_read_with_nothing_to_report():
    r = ingest.read_upload(csv_bytes())
    assert len(r.raw) == 400 and r.cleaning_log == [] and r.problems == [] and r.preview["rows"] == 400 and r.preview["duration_s"] == 399


@pytest.mark.parametrize("sep, text", [(";", "semicolons"), ("\t", "tabs")])
def test_other_separators_are_read_and_logged(sep, text):
    r = ingest.read_upload(csv_bytes(sep=sep))
    assert len(r.raw) == 400 and any(text in e["what"] for e in r.cleaning_log)


def test_decimal_comma_is_converted_and_logged():
    r = ingest.read_upload(csv_bytes(sep=";", decimal=","))
    assert r.raw["Vehicle Speed [km.h-1]"].dtype.kind == "f" and any("decimal comma" in e["what"] for e in r.cleaning_log)


def test_bom_is_removed_and_logged():
    r = ingest.read_upload(csv_bytes(bom=True))
    assert "DateTime" in r.raw.columns and any("byte-order mark" in e["what"] for e in r.cleaning_log)


def test_windows_1252_text_is_read_and_logged():
    data = csv_bytes().replace(b"Phi", "Phi\xb0".encode("latin-1"))
    r = ingest.read_upload(data)
    assert len(r.raw) == 400 and any("Windows-1252" in e["what"] for e in r.cleaning_log)


@pytest.mark.parametrize("data, code", [(b"", "not_csv"), (b"%PDF-1.4 " + b"x" * 100, "not_csv"), (b"\x1f\x8b" + b"\x00" * 50, "not_csv"),
                                        (csv_bytes(seconds=30), "too_few_rows"), (b"a;b\n1;2\n" * 5, "not_csv")])
def test_refusals_carry_codes(data, code):
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(data)
    assert e.value.code == code and e.value.message and e.value.code in ingest.CODES


def test_missing_columns_are_named():
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(csv_bytes(cols=["DateTime", "Phi", "Slope [%]"]))
    assert e.value.code == "missing_columns" and "vehicle speed" in e.value.message and "engine speed" in e.value.message
    assert set(e.value.details["missing"]) == {"Vehicle Speed [km.h-1]", "Engine Speed [rpm]"}


def test_unreadable_dates_are_refused_in_plain_words():
    raw = csv_bytes().replace(b"2022-01-01", b"yesterday")
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(raw)
    assert e.value.code == "missing_columns" and "dates and times" in e.value.message
