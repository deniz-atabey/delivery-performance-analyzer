"""Tests for core.loader: reading, mapping, parsing and cleaning (no Olist dependency)."""

from __future__ import annotations

import pandas as pd
import pytest

from core import loader as L
from core import metrics as m
from core import schema


def csv_bytes(text: str, encoding: str = "utf-8") -> bytes:
    return text.strip().encode(encoding)


# --- reading -----------------------------------------------------------------

def test_read_comma_utf8():
    df = L.read_csv(csv_bytes("a,b\n1,2\n3,4"))
    assert list(df.columns) == ["a", "b"] and len(df) == 2


def test_read_semicolon_windows_turkish_encoding():
    raw = csv_bytes("Sipariş No;Şehir\n1;İstanbul\n2;Muğla", encoding="cp1254")
    df = L.read_csv(raw)
    assert list(df.columns) == ["Sipariş No", "Şehir"]
    assert df["Şehir"].tolist() == ["İstanbul", "Muğla"]


def test_read_utf8_bom_and_tab():
    df = L.read_csv("﻿id\tdate\n1\t2024-01-01".encode("utf-8"))
    assert list(df.columns) == ["id", "date"]


def test_read_keeps_values_as_text():
    df = L.read_csv(csv_bytes("id;score\n007;4,5"))  # leading zeros and comma decimals survive
    assert df["id"].iloc[0] == "007"


def test_read_empty_file_raises():
    with pytest.raises(L.LoaderError):
        L.read_csv(b"   ")


# --- mapping -------------------------------------------------------------------

@pytest.mark.parametrize("header,expected", [
    ("Sipariş Tarihi (UTC)", "siparis_tarihi_utc"),
    ("orderDate", "order_date"),
    ("TESLİM TARİHİ", "teslim_tarihi"),
    ("  Müşteri   Puanı ", "musteri_puani"),
])
def test_normalize_header(header, expected):
    assert L.normalize_header(header) == expected


def test_suggest_mapping_standard_names():
    assert L.suggest_mapping(list(schema.ALL)) == {c: c for c in schema.ALL}


def test_suggest_mapping_turkish_headers():
    cols = ["Sipariş No", "Sipariş Tarihi", "Tahmini Teslim Tarihi", "Teslim Tarihi",
            "İl", "Müşteri Puanı", "Kategori", "Kargo Firması"]
    assert L.suggest_mapping(cols) == dict(zip(schema.ALL, cols))


def test_suggest_mapping_olist_raw_headers():
    cols = ["order_id", "customer_id", "order_status", "order_purchase_timestamp", "order_approved_at",
            "order_delivered_carrier_date", "order_delivered_customer_date", "order_estimated_delivery_date"]
    mp = L.suggest_mapping(cols)
    assert mp["order_date"] == "order_purchase_timestamp"
    assert mp["promised_date"] == "order_estimated_delivery_date"
    assert mp["delivered_date"] == "order_delivered_customer_date"
    assert mp["seller_id"] is None  # a *_carrier_date column is a date, not a seller


def test_suggest_mapping_longer_alias_wins():
    # "tahmini teslim tarihi" contains "teslim tarihi" but is the promise
    mp = L.suggest_mapping(["Kargo Teslim Tarihi", "Tahmini Teslim Tarihi"])
    assert mp["promised_date"] == "Tahmini Teslim Tarihi"
    assert mp["delivered_date"] == "Kargo Teslim Tarihi"


def test_suggest_mapping_unknown_columns_stay_unmapped():
    assert all(v is None for v in L.suggest_mapping(["foo", "bar"]).values())


def test_validate_mapping_errors():
    cols = ["a", "b", "c", "d"]
    with pytest.raises(L.LoaderError, match="delivered_date"):
        L.validate_mapping({"order_id": "a", "order_date": "b", "promised_date": "c"}, cols)
    with pytest.raises(L.LoaderError, match="more than one"):
        L.validate_mapping({"order_id": "a", "order_date": "b", "promised_date": "b",
                            "delivered_date": "d"}, cols)


# --- dates ---------------------------------------------------------------------

@pytest.mark.parametrize("values,expected", [
    (["2024-03-15", "2024-12-01"], ["2024-03-15", "2024-12-01"]),
    (["2024-03-15T14:30:00Z", "2024-12-01T09:00:00+03:00"], ["2024-03-15 14:30", "2024-12-01 09:00"]),
    (["15.03.2024", "01.12.2024"], ["2024-03-15", "2024-12-01"]),
    (["15.03.2024 14:30", "01.12.2024 09:05"], ["2024-03-15 14:30", "2024-12-01 09:05"]),
    (["15/03/2024", "01/12/2024"], ["2024-03-15", "2024-12-01"]),
    (["03/15/2024", "12/01/2024"], ["2024-03-15", "2024-12-01"]),  # US: 15 can't be a month
    (["15 Mart 2024", "1 Aralık 2024"], ["2024-03-15", "2024-12-01"]),
    (["12 Temmuz 2024", "3 Şubat 2024"], ["2024-07-12", "2024-02-03"]),
    (["15 Mar 2024", "01 Dec 2024"], ["2024-03-15", "2024-12-01"]),
    (["45366", "45627"], ["2024-03-15", "2024-12-01"]),  # Excel serial numbers
])
def test_parse_dates_formats(values, expected):
    parsed, _, _ = L.parse_dates(pd.Series(values))
    assert parsed.tolist() == [pd.Timestamp(e) for e in expected]


def test_parse_dates_ambiguous_slashes_read_day_first_and_warn():
    parsed, _, warnings = L.parse_dates(pd.Series(["03/04/2024", "05/06/2024"]), "'Tarih'")
    assert parsed.iloc[0] == pd.Timestamp("2024-04-03")
    assert warnings and "ambiguous" in warnings[0]


def test_parse_dates_dotted_dates_are_day_first_without_warning():
    # month-first dates are written with slashes; dotted dates are day-first in practice
    parsed, _, warnings = L.parse_dates(pd.Series(["03.04.2024", "05.06.2024"]))
    assert parsed.iloc[0] == pd.Timestamp("2024-04-03")
    assert warnings == []


def test_parse_dates_mixed_with_and_without_time():
    parsed, _, _ = L.parse_dates(pd.Series(["15.03.2024", "16.03.2024 10:00"]))
    assert parsed.notna().all()


def test_parse_dates_empty_and_bad_values():
    parsed, _, _ = L.parse_dates(pd.Series(["2024-01-05", "", "yok", "not a date"]))
    assert parsed.iloc[0] == pd.Timestamp("2024-01-05")
    assert parsed.iloc[1:].isna().all()


# --- scores --------------------------------------------------------------------

def test_parse_score_comma_decimals_and_range():
    scores, bad = L.parse_score(pd.Series(["4,5", "3", "5.0", "", "9", "0"]))
    assert scores.iloc[:3].tolist() == [4.5, 3.0, 5.0]
    assert scores.iloc[3:].isna().all()
    assert bad == 2


# --- cleaning --------------------------------------------------------------------

FOUR_COLS = """order_id,order_date,promised_date,delivered_date
A1,2024-01-01 10:00,2024-01-06,2024-01-05 12:00
A2,2024-01-02 10:00,2024-01-07,2024-01-09 12:00
A3,2024-01-03 10:00,2024-01-08,
A4,2024-01-04 10:00,2024-01-09,2024-01-02 12:00
A2,2024-01-02 10:00,2024-01-07,2024-01-09 12:00
,2024-01-05 10:00,2024-01-10,2024-01-10 12:00
A7,2024-01-07 10:00,2024-01-12,2024-01-12 18:00
"""


def test_load_four_required_columns_only():
    res = L.load_file(csv_bytes(FOUR_COLS))
    assert res.total_rows == 7
    assert res.data["order_id"].tolist() == ["A1", "A2", "A7"]
    assert res.dropped == {
        "Missing order ID": 1,
        "Duplicate order ID": 1,
        "Not yet delivered (no delivery date)": 1,
        "Delivered before ordered": 1,
    }
    assert res.optional_present == []
    assert list(res.data.columns) == list(schema.REQUIRED)
    assert any("first row of each order" in w for w in res.warnings)


def test_four_column_file_runs_through_all_metrics():
    df = m.add_delivery_columns(L.load_file(csv_bytes(FOUR_COLS)).data)
    k = m.kpis(df)
    assert k["orders"] == 3 and k["late_orders"] == 1
    assert m.delay_distribution(df)["orders"].sum() == 3
    assert not m.trend(df).empty or m.trend(df).attrs["freq"] in ("W", "M")
    assert not m.has_data(df, "region") and not m.has_data(df, "review_score")


def test_load_turkish_export_end_to_end():
    text = (
        "Sipariş No;Sipariş Tarihi;Tahmini Teslim Tarihi;Teslim Tarihi;İl;Müşteri Puanı\n"
        "1001;15.03.2024 14:30;20.03.2024;19.03.2024 11:00;İstanbul;4,5\n"
        "1002;16.03.2024 09:00;21.03.2024;25.03.2024 16:20;Muğla;2\n"
        "1003;17.03.2024 18:45;22.03.2024;;İzmir;\n"
    )
    res = L.load_file(text.encode("cp1254"))
    assert res.kept_rows == 2
    assert res.dropped == {"Not yet delivered (no delivery date)": 1}
    assert res.optional_present == ["region", "review_score"]
    assert res.data["review_score"].tolist() == [4.5, 2.0]
    df = m.add_delivery_columns(res.data)
    assert df["is_late"].tolist() == [False, True]
    assert df["region"].tolist() == ["İstanbul", "Muğla"]


def test_load_wrong_date_column_gives_clear_error():
    text = "id,date,promised,delivered\n1,2024-01-01,hello,2024-01-03\n2,2024-01-02,world,2024-01-04"
    with pytest.raises(L.LoaderError, match="'promised'.*does not look like dates"):
        L.load_file(csv_bytes(text))


def test_load_unreadable_single_delivery_date_is_dropped_with_reason():
    rows = [f"{i},2024-01-{i:02d},2024-01-{i + 5:02d},2024-01-{i + 3:02d}" for i in range(1, 10)]
    rows.append("10,2024-01-10,2024-01-15,soon")
    res = L.load_file(csv_bytes("id,date,promised,delivered\n" + "\n".join(rows)))
    assert res.dropped == {"Delivery date unreadable": 1}


def test_load_promised_before_ordered_dropped():
    text = "id,date,promised,delivered\n1,2024-01-10,2024-01-05,2024-01-12\n2,2024-01-10,2024-01-15,2024-01-12"
    res = L.load_file(csv_bytes(text))
    assert res.dropped == {"Promised before ordered": 1}


def test_load_all_rows_dropped_raises():
    text = "id,date,promised,delivered\n1,2024-01-10,2024-01-15,\n2,2024-01-10,2024-01-15,"
    with pytest.raises(L.LoaderError, match="No delivered orders"):
        L.load_file(csv_bytes(text))


def test_load_empty_optional_column_is_hidden_with_warning():
    text = "id,date,promised,delivered,region\n1,2024-01-01,2024-01-05,2024-01-04,\n2,2024-01-02,2024-01-06,2024-01-05,"
    res = L.load_file(csv_bytes(text))
    assert "region" not in res.data.columns
    assert any("empty" in w for w in res.warnings)


def test_load_result_date_range():
    res = L.load_file(csv_bytes(FOUR_COLS))
    assert res.date_range == (pd.Timestamp("2024-01-01 10:00"), pd.Timestamp("2024-01-07 10:00"))


# --- Excel -------------------------------------------------------------------

def xlsx_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    import io
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name, index=False)
    return buf.getvalue()


def turkish_orders() -> pd.DataFrame:
    """A Turkish shop export: real Excel date cells, a text date column, comma-free numbers, gaps."""
    import datetime as dt
    return pd.DataFrame({
        "Sipariş No": [1001, 1002, 1003, 1004],
        "Sipariş Tarihi": [dt.datetime(2024, 3, 1, 14, 30), dt.datetime(2024, 3, 2),
                           dt.datetime(2024, 3, 3), dt.datetime(2024, 3, 4)],
        "Tahmini Teslim Tarihi": [dt.datetime(2024, 3, 5)] * 4,
        "Teslim Tarihi": ["04.03.2024", "07.03.2024", None, "05.03.2024"],
        "Şehir": ["İstanbul", "İzmir", "Muğla", "Ağrı"],
        "Puan": [5, 2.5, None, 4],
    })


def test_excel_is_detected_by_content_not_name():
    raw = xlsx_bytes({"Siparişler": turkish_orders()})
    assert L.is_excel(raw) and not L.is_excel(b"a,b\n1,2")
    df = L.read_table(raw)
    assert list(df.columns)[:2] == ["Sipariş No", "Sipariş Tarihi"]
    assert df["Sipariş No"].tolist() == ["1001", "1002", "1003", "1004"]


def test_excel_turkish_export_loads_end_to_end():
    res = L.load_file(xlsx_bytes({"Siparişler": turkish_orders()}))
    assert res.total_rows == 4 and res.kept_rows == 3  # one not delivered yet
    d = res.data.set_index("order_id")
    assert d.loc["1001", "order_date"] == pd.Timestamp("2024-03-01 14:30")
    assert d.loc["1002", "delivered_date"] == pd.Timestamp("2024-03-07")
    assert d.loc["1002", "review_score"] == 2.5
    assert d.loc["1004", "region"] == "Ağrı"
    assert m.on_time_rate(m.add_delivery_columns(res.data)) == pytest.approx(2 / 3)


def test_excel_picks_the_order_sheet_and_allows_choosing():
    notes = pd.DataFrame({"Not": ["Mart raporu"], "Hazırlayan": ["Deniz"]})
    sheets = L.read_workbook(xlsx_bytes({"Özet": notes, "Siparişler": turkish_orders()}))
    assert list(sheets) == ["Özet", "Siparişler"]
    assert L.best_sheet(sheets) == "Siparişler"
    assert list(L.sheet_table(sheets, "Özet").columns) == ["Not", "Hazırlayan"]
    with pytest.raises(L.LoaderError, match="not found"):
        L.sheet_table(sheets, "Yok")


def test_excel_drops_blank_rows_and_columns():
    df = turkish_orders()
    df.loc[10] = [None] * df.shape[1]  # a blank line in the middle of the sheet
    df["Unnamed: 9"] = None
    out = L.read_excel(xlsx_bytes({"S": df}))
    assert len(out) == 4 and "Unnamed: 9" not in out.columns


def test_old_xls_or_password_protected_gets_a_clear_message():
    with pytest.raises(L.LoaderError, match="save it as .xlsx"):
        L.read_table(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)


def test_damaged_xlsx_gets_a_clear_message():
    with pytest.raises(L.LoaderError, match="Excel workbook"):
        L.read_table(b"PK\x03\x04 not really a zip")
