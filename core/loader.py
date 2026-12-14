"""Reading (CSV or Excel), column mapping, type conversion and cleaning of uploaded order files.

The goal is that a real export, from any shop system and in English or
Turkish formatting, loads without the user having to fix the file first:
encoding and delimiter are detected, headers are matched to the standard
schema, dates are parsed in whichever common format the file uses, and every
row that is dropped is counted with its reason.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from core import schema

ENCODINGS: tuple[str, ...] = ("utf-8-sig", "cp1254", "latin-1")  # cp1254 = Windows Turkish
DELIMITERS: str = ",;\t|"
# A required date column where fewer than this share of non-empty values parse is an error.
MIN_PARSE_RATE: float = 0.5

_TR_FOLD = str.maketrans({"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g",
                          "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"})

# Single-word aliases that are specific enough to match inside a longer header.
_CONTAINS_OK = {"rating", "category", "kategori", "region", "bolge", "seller", "satici",
                "vendor", "carrier", "courier", "province", "magaza", "puan"}

_TR_MONTHS = {
    "ocak": "Jan", "subat": "Feb", "mart": "Mar", "nisan": "Apr", "mayis": "May", "haziran": "Jun",
    "temmuz": "Jul", "agustos": "Aug", "eylul": "Sep", "ekim": "Oct", "kasim": "Nov", "aralik": "Dec",
}

# Candidate formats; the one that parses the most values wins.
_DAY_FIRST = ["%d.%m.%Y", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%y", "%d/%m/%y"]
_MONTH_FIRST = ["%m/%d/%Y", "%m-%d-%Y", "%m/%d/%y"]
_TIME_SUFFIXES = ["", " %H:%M", " %H:%M:%S"]
_ISO = ["%Y-%m-%d", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d", "%Y/%m/%d %H:%M:%S", "%Y.%m.%d"]
_NAMED_MONTH = ["%d %b %Y", "%d %b %Y %H:%M", "%d %b %Y %H:%M:%S", "%b %d %Y", "%b %d, %Y", "%d %B %Y"]

NA_TOKENS = {"", "nan", "nat", "none", "null", "na", "n/a", "-", "--", "yok", "bos", "?"}


class LoaderError(ValueError):
    """A problem the user must fix; the message is shown in the app as-is."""


@dataclass
class LoadResult:
    """Clean data plus everything the app needs to explain what happened."""

    data: pd.DataFrame
    total_rows: int
    dropped: dict[str, int] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    date_formats: dict[str, str] = field(default_factory=dict)
    optional_present: list[str] = field(default_factory=list)

    @property
    def kept_rows(self) -> int:
        return len(self.data)

    @property
    def date_range(self) -> tuple[pd.Timestamp, pd.Timestamp] | None:
        if self.data.empty:
            return None
        return self.data["order_date"].min(), self.data["order_date"].max()


# --- reading -----------------------------------------------------------------

def decode_bytes(raw: bytes) -> tuple[str, str]:
    """Decode file bytes, trying UTF-8 first, then Windows-Turkish, then Latin-1."""
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1", errors="replace"), "latin-1"


def detect_delimiter(text: str) -> str:
    """Pick the delimiter from the first lines; falls back to the most frequent candidate."""
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=DELIMITERS).delimiter
    except csv.Error:
        first = sample.splitlines()[0] if sample else ""
        return max(DELIMITERS, key=first.count) if first else ","


def _to_bytes(source: bytes | str | io.IOBase) -> bytes:
    """Raw bytes from a path, bytes, or a file-like object (e.g. Streamlit's UploadedFile)."""
    if isinstance(source, str):
        with open(source, "rb") as f:
            return f.read()
    if isinstance(source, bytes):
        return source
    raw = source.read()
    return raw.encode("utf-8") if isinstance(raw, str) else raw


def _tidy(df: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Strip headers, drop unnamed and fully empty columns/rows, and check something is left."""
    df.columns = [str(c).strip() for c in df.columns]
    df = df.loc[:, [c for c in df.columns if c and not c.startswith("Unnamed:")]]
    df = df.loc[~(df.apply(lambda col: col.str.strip()) == "").all(axis=1)] if not df.empty else df
    if df.empty or df.shape[1] < 2:
        raise LoaderError(f"The file has no data rows or only one column. Is it {kind}?")
    return df.reset_index(drop=True)


def read_csv(source: bytes | str | io.IOBase) -> pd.DataFrame:
    """Read an uploaded CSV with every column as text (types are set after mapping)."""
    raw = _to_bytes(source)
    if not raw.strip():
        raise LoaderError("The file is empty.")
    text, _ = decode_bytes(raw)
    sep = detect_delimiter(text)
    try:
        df = pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False,
                         skipinitialspace=True)
    except (pd.errors.ParserError, ValueError) as e:
        raise LoaderError(f"The file could not be read as CSV ({e}).") from e
    return _tidy(df, "a CSV export")


# --- Excel -----------------------------------------------------------------------

_XLSX_MAGIC = b"PK\x03\x04"          # .xlsx / .xlsm are zip archives
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"     # old .xls, or a password-protected workbook


def is_excel(raw: bytes) -> bool:
    """True when the bytes look like an Excel workbook (new or old format)."""
    return raw[:4] in (_XLSX_MAGIC, _OLE_MAGIC)


def read_workbook(source: bytes | str | io.IOBase) -> dict[str, pd.DataFrame]:
    """All sheets of an .xlsx workbook, every cell as text.

    Real Excel dates become 'YYYY-MM-DD HH:MM:SS' text, which parse_dates reads like any ISO date.
    """
    raw = _to_bytes(source)
    if raw[:4] == _OLE_MAGIC:
        raise LoaderError("This looks like an old .xls file or a password-protected workbook. "
                          "Open it in Excel, save it as .xlsx (without a password) or CSV, and upload it again.")
    try:
        sheets = pd.read_excel(io.BytesIO(raw), sheet_name=None, dtype=str, keep_default_na=False,
                               engine="openpyxl")
    except Exception as e:  # zip/xml errors from a damaged or non-Excel file
        raise LoaderError(f"The file could not be read as an Excel workbook ({e}).") from e
    if not sheets:
        raise LoaderError("The workbook has no sheets.")
    return {str(name): df.astype(str) for name, df in sheets.items()}


def _sheet_score(df: pd.DataFrame) -> tuple[int, int]:
    """How much a sheet looks like an order table: required fields matched, then rows."""
    if df.shape[1] < 2:
        return (-1, 0)
    mapping = suggest_mapping([str(c).strip() for c in df.columns])
    return (sum(mapping[c] is not None for c in schema.REQUIRED), len(df))


def best_sheet(sheets: dict[str, pd.DataFrame]) -> str:
    """The sheet that looks most like an order table (ties: the first one)."""
    return max(sheets, key=lambda name: _sheet_score(sheets[name]))


def sheet_table(sheets: dict[str, pd.DataFrame], name: str) -> pd.DataFrame:
    """One sheet, tidied like a CSV (headers stripped, empty rows and columns dropped)."""
    if name not in sheets:
        raise LoaderError(f"Sheet '{name}' was not found in the workbook.")
    return _tidy(sheets[name].copy(), f"the right sheet ('{name}')")


def read_excel(source: bytes | str | io.IOBase, sheet: str | None = None) -> pd.DataFrame:
    """Read one sheet of an .xlsx workbook; without a name, the most order-like sheet."""
    sheets = read_workbook(source)
    return sheet_table(sheets, sheet if sheet is not None else best_sheet(sheets))


def read_table(source: bytes | str | io.IOBase, sheet: str | None = None) -> pd.DataFrame:
    """Read a CSV or an Excel workbook, decided by the file's content, not its name."""
    raw = _to_bytes(source)
    if not raw.strip():
        raise LoaderError("The file is empty.")
    return read_excel(raw, sheet) if is_excel(raw) else read_csv(raw)


# --- column mapping ----------------------------------------------------------

def normalize_header(name: str) -> str:
    """'Sipariş Tarihi (UTC)' -> 'siparis_tarihi_utc'."""
    s = re.sub(r"([a-z])([A-Z])", r"\1_\2", str(name))  # orderDate -> order_Date
    s = s.translate(_TR_FOLD).lower()
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return "_".join(re.findall(r"[a-z0-9]+", s))


# Headers with these words hold dates, so they are never suggested for text/score fields.
_DATE_WORDS = {"date", "dates", "tarih", "tarihi", "time", "timestamp", "zaman", "zamani", "at", "on", "eta"}


def _contains_tokens(header: str, alias: str) -> bool:
    h, a = header.split("_"), alias.split("_")
    return any(h[i:i + len(a)] == a for i in range(len(h) - len(a) + 1))


def _match_score(header: str, standard: str) -> float:
    """0 = no match. Exact matches beat containment; longer aliases beat shorter ones."""
    aliases = schema.ALIASES[standard]
    if standard not in schema.DATE_COLUMNS and _DATE_WORDS & set(header.split("_")):
        return 0.0
    if header == standard or header in aliases:
        return 1000 - aliases.index(header) if header in aliases else 1000
    best = 0.0
    for alias in aliases:
        if ("_" in alias or alias in _CONTAINS_OK) and _contains_tokens(header, alias):
            best = max(best, len(alias))
    return best


def suggest_mapping(columns: list[str]) -> dict[str, str | None]:
    """Suggest a source column for every standard column (None when nothing fits).

    Each source column is used at most once; the strongest matches are assigned first.
    """
    normalized = {c: normalize_header(c) for c in columns}
    candidates = []
    for std in schema.ALL:
        for col, norm in normalized.items():
            score = _match_score(norm, std)
            if score:
                candidates.append((score, std, col))
    mapping: dict[str, str | None] = {std: None for std in schema.ALL}
    used: set[str] = set()
    for score, std, col in sorted(candidates, key=lambda t: -t[0]):
        if mapping[std] is None and col not in used:
            mapping[std] = col
            used.add(col)
    return mapping


def validate_mapping(mapping: dict[str, str | None], columns: list[str]) -> None:
    """Raise LoaderError if a required field is unmapped or a column is used twice."""
    missing = [c for c in schema.REQUIRED if not mapping.get(c)]
    if missing:
        raise LoaderError("Please choose a column for: " + ", ".join(missing) + ".")
    unknown = [v for v in mapping.values() if v and v not in columns]
    if unknown:
        raise LoaderError("Column not found in the file: " + ", ".join(unknown) + ".")
    chosen = [v for v in mapping.values() if v]
    dupes = sorted({v for v in chosen if chosen.count(v) > 1})
    if dupes:
        raise LoaderError("The same column is used for more than one field: " + ", ".join(dupes) + ".")


# --- type conversion -----------------------------------------------------------

def _clean_text(s: pd.Series) -> pd.Series:
    s = s.astype("string").str.strip()
    return s.mask(s.str.lower().isin(NA_TOKENS))


def _prepare_date_text(s: pd.Series) -> pd.Series:
    """Unify separators, drop timezone suffixes and translate Turkish month names."""
    t = s.str.replace(r"(\d)T(\d)", r"\1 \2", regex=True)  # ISO 2024-01-01T10:00
    t = t.str.replace(r"(\.\d+)?(Z|[+-]\d{2}:?\d{2})$", "", regex=True)  # keep local wall-clock time
    t = t.str.replace(r"\s+", " ", regex=True).str.strip()
    folded = t.str.translate(_TR_FOLD).str.lower()
    if folded.str.contains("|".join(_TR_MONTHS), na=False).any():
        for tr, en in _TR_MONTHS.items():
            folded = folded.str.replace(rf"\b{tr}\b", en, regex=True)
        t = folded.str.replace(r"(\d{1,2})\s*([a-z]{3})", r"\1 \2", regex=True)
    return t


def parse_dates(s: pd.Series, column_label: str = "") -> tuple[pd.Series, str, list[str]]:
    """Parse a text column into datetimes.

    Returns (parsed, format_used, warnings). Values that cannot be parsed
    become NaT. Day-first formats win ties against month-first, because a
    tie means every value is ambiguous (day <= 12); a warning says so.
    """
    text = _clean_text(s)
    present = text.dropna()
    warnings: list[str] = []
    if present.empty:
        return pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]"), "empty", warnings

    # Excel serial day numbers (e.g. 45292 = 2024-01-01)
    numeric = pd.to_numeric(present.str.replace(",", ".", regex=False), errors="coerce")
    if numeric.notna().all() and numeric.between(20000, 80000).all():
        out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
        out[present.index] = pd.to_datetime(numeric, unit="D", origin="1899-12-30")
        return out, "Excel serial number", warnings

    prepared = _prepare_date_text(present)
    sample = prepared.sample(min(len(prepared), 2000), random_state=0) if len(prepared) > 2000 else prepared

    def rate(fmt: str, data: pd.Series) -> float:
        return pd.to_datetime(data, format=fmt, errors="coerce").notna().mean()

    day_first = [f + t for f in _DAY_FIRST for t in _TIME_SUFFIXES]
    month_first = [f + t for f in _MONTH_FIRST for t in _TIME_SUFFIXES]
    scored = [(rate(f, sample), 0, f) for f in _ISO + day_first + _NAMED_MONTH]
    scored += [(rate(f, sample), 1, f) for f in month_first]  # tie-break: day-first first
    best_rate, _, best_fmt = sorted(scored, key=lambda t: (-t[0], t[1]))[0]

    if best_rate < 1.0:
        # Mixed formats (e.g. some rows with a time, some without): let pandas try each value.
        dayfirst = best_fmt in day_first or best_rate == 0
        mixed = pd.to_datetime(prepared, format="mixed", dayfirst=dayfirst, errors="coerce")
        single = pd.to_datetime(prepared, format=best_fmt, errors="coerce")
        parsed, fmt_label = (mixed, "mixed") if mixed.notna().sum() > single.notna().sum() else (single, best_fmt)
    else:
        parsed, fmt_label = pd.to_datetime(prepared, format=best_fmt, errors="coerce"), best_fmt

    if best_fmt in day_first and best_rate > 0:
        mf = best_fmt.replace("%d", "§").replace("%m", "%d").replace("§", "%m")
        if mf in month_first and rate(mf, sample) == best_rate:
            warnings.append(
                f"{column_label or 'A date column'}: every date has a day of 12 or less, so day/month "
                f"order is ambiguous. Read as day-first (31.12.2024 style)."
            )

    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    out[present.index] = parsed.astype("datetime64[ns]")
    return out, fmt_label, warnings


def parse_score(s: pd.Series) -> tuple[pd.Series, int]:
    """Parse review scores (comma or dot decimals). Values outside 1-5 become NaN.

    Returns (scores, count_out_of_range).
    """
    text = _clean_text(s)
    nums = pd.to_numeric(text.str.replace(",", ".", regex=False), errors="coerce")
    out_of_range = nums.notna() & ~nums.between(1, 5)
    return nums.mask(out_of_range).astype(float), int(out_of_range.sum())


# --- full pipeline -------------------------------------------------------------

def _sample_values(s: pd.Series, mask: pd.Series, n: int = 3) -> str:
    vals = s[mask].dropna().astype(str).unique()[:n]
    return ", ".join(f"'{v}'" for v in vals)


def load(raw: pd.DataFrame, mapping: dict[str, str | None]) -> LoadResult:
    """Map, convert and clean an uploaded frame into the standard schema.

    Cleaning rules (each dropped row is counted under one reason, in this order):
    missing order id, duplicate order id (first kept), order/promised date
    missing or unreadable, not yet delivered (no delivery date), delivery date
    unreadable, delivered before ordered, promised before ordered.
    """
    validate_mapping(mapping, list(raw.columns))
    total = len(raw)
    warnings: list[str] = []
    dropped: dict[str, int] = {}
    formats: dict[str, str] = {}

    df = pd.DataFrame(index=raw.index)
    df["order_id"] = _clean_text(raw[mapping["order_id"]])

    raw_dates: dict[str, pd.Series] = {}
    for col in schema.DATE_COLUMNS:
        src = mapping[col]
        parsed, fmt, w = parse_dates(raw[src], f"'{src}'")
        text = _clean_text(raw[src])
        non_empty = text.notna()
        failed = non_empty & parsed.isna()
        if non_empty.sum() and failed.sum() / non_empty.sum() > 1 - MIN_PARSE_RATE:
            raise LoaderError(
                f"Column '{src}' (mapped to {col}) does not look like dates: "
                f"{failed.sum():,} of {non_empty.sum():,} values could not be read, "
                f"e.g. {_sample_values(text, failed)}. Check the column choice or the date format."
            )
        if col != "delivered_date" and non_empty.sum() == 0:
            raise LoaderError(f"Column '{src}' (mapped to {col}) is empty.")
        df[col] = parsed
        raw_dates[col] = text
        formats[col] = fmt
        warnings.extend(w)

    optional_present: list[str] = []
    for col in schema.OPTIONAL:
        src = mapping.get(col)
        if not src:
            continue
        if col == "review_score":
            scores, bad = parse_score(raw[src])
            if bad:
                warnings.append(f"{bad:,} review scores outside 1-5 were ignored.")
            if scores.notna().sum() == 0:
                warnings.append(f"Column '{src}' has no usable 1-5 scores; the review section is hidden.")
                continue
            df[col] = scores
        else:
            text = _clean_text(raw[src])
            if text.notna().sum() == 0:
                warnings.append(f"Column '{src}' is empty; its section is hidden.")
                continue
            df[col] = text.astype(object).where(text.notna(), None)
        optional_present.append(col)

    def drop(mask: pd.Series, reason: str) -> None:
        nonlocal df
        n = int(mask.sum())
        if n:
            dropped[reason] = dropped.get(reason, 0) + n
            df = df[~mask]

    drop(df["order_id"].isna(), "Missing order ID")
    dup = df["order_id"].duplicated(keep="first")
    if dup.any():
        n_dup = int(dup.sum())
        warnings.append(
            f"{n_dup:,} {'row repeats' if n_dup == 1 else 'rows repeat'} an order ID already seen "
            f"(e.g. one row per item); the first row of each order was kept."
        )
    drop(dup, "Duplicate order ID")
    drop(df["order_date"].isna(), "Order date missing or unreadable")
    drop(df["promised_date"].isna(), "Promised date missing or unreadable")
    delivered_text = raw_dates["delivered_date"].loc[df.index]
    drop(delivered_text.isna(), "Not yet delivered (no delivery date)")
    drop(df["delivered_date"].isna(), "Delivery date unreadable")
    drop(df["delivered_date"].dt.normalize() < df["order_date"].dt.normalize(), "Delivered before ordered")
    drop(df["promised_date"].dt.normalize() < df["order_date"].dt.normalize(), "Promised before ordered")

    df = df.sort_values("order_date").reset_index(drop=True)
    if df.empty:
        raise LoaderError(
            "No delivered orders are left after cleaning. "
            + ("Rows dropped: " + "; ".join(f"{k}: {v:,}" for k, v in dropped.items()) + "."
               if dropped else "")
        )
    if len(df) < 30:
        warnings.append(f"Only {len(df)} delivered orders: results will be noisy.")

    return LoadResult(
        data=df,
        total_rows=total,
        dropped=dropped,
        warnings=warnings,
        date_formats=formats,
        optional_present=optional_present,
    )


def load_file(source: bytes | str | io.IOBase,
              mapping: dict[str, str | None] | None = None) -> LoadResult:
    """Convenience: read + (auto-)map + load in one call."""
    raw = read_table(source)
    return load(raw, mapping or suggest_mapping(list(raw.columns)))
