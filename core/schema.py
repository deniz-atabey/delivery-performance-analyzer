"""Standard schema used internally by the Delivery Performance Analyzer.

Every uploaded file is mapped onto these column names before any metric is
computed. Required columns must be present; optional columns unlock extra
dashboard and report sections and are silently skipped when absent.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Column:
    """Definition of one standard column."""

    name: str
    dtype: str  # "str" | "datetime" | "float"
    required: bool
    description: str


COLUMNS: tuple[Column, ...] = (
    Column("order_id", "str", True, "Unique order identifier"),
    Column("order_date", "datetime", True, "When the order was placed"),
    Column("promised_date", "datetime", True, "Delivery date promised to the customer"),
    Column("delivered_date", "datetime", True, "When the order actually reached the customer"),
    Column("region", "str", False, "Customer region / state / city"),
    Column("review_score", "float", False, "Customer rating, 1-5"),
    Column("category", "str", False, "Product category"),
    Column("seller_id", "str", False, "Seller, warehouse or fulfilment partner"),
)

# Header aliases used for automatic column mapping. Written in normalized form
# (see loader.normalize_header): lowercase ASCII, Turkish letters folded,
# words joined by "_". English, Turkish and common platform export names.
ALIASES: dict[str, tuple[str, ...]] = {
    "order_id": (
        "order_id", "orderid", "order_no", "order_number", "order_num", "order_ref", "order",
        "siparis_id", "siparis_no", "siparis_numarasi", "siparis_kodu", "siparis", "id",
    ),
    "order_date": (
        "order_date", "order_purchase_timestamp", "purchase_date", "order_created_at",
        "created_at", "order_time", "order_placed", "date_ordered", "date",
        "siparis_tarihi", "siparis_zamani", "olusturulma_tarihi", "tarih",
    ),
    "promised_date": (
        "promised_date", "order_estimated_delivery_date", "estimated_delivery_date",
        "estimated_delivery", "expected_delivery_date", "expected_delivery", "promised_delivery_date",
        "delivery_due_date", "due_date", "target_delivery_date", "sla_date", "eta",
        "tahmini_teslim_tarihi", "tahmini_teslimat_tarihi", "beklenen_teslim_tarihi",
        "taahhut_edilen_teslim_tarihi", "vaat_edilen_teslim_tarihi", "planlanan_teslim_tarihi",
        "son_teslim_tarihi", "hedef_teslim_tarihi", "soz_verilen_teslim_tarihi",
        "termin_tarihi", "termin", "promised", "promise", "due", "deadline",
    ),
    "delivered_date": (
        "delivered_date", "order_delivered_customer_date", "delivery_date", "delivered_at",
        "actual_delivery_date", "date_delivered", "delivered_on",
        "teslim_tarihi", "teslimat_tarihi", "teslim_edilme_tarihi", "gerceklesen_teslim_tarihi",
        "teslim_edildigi_tarih", "fiili_teslim_tarihi", "delivered", "teslim", "teslimat",
    ),
    "region": (
        "region", "customer_state", "state", "province", "shipping_province", "shipping_state",
        "shipping_city", "city", "customer_city", "delivery_region",
        "bolge", "il", "sehir", "teslimat_ili", "teslimat_sehri", "musteri_ili", "ilce",
    ),
    "review_score": (
        "review_score", "rating", "score", "stars", "customer_rating", "review_rating",
        "puan", "musteri_puani", "degerlendirme", "degerlendirme_puani", "yildiz", "memnuniyet",
    ),
    "category": (
        "category", "product_category", "product_category_name", "product_type", "category_name",
        "kategori", "urun_kategorisi", "kategori_adi", "urun_grubu",
    ),
    "seller_id": (
        "seller_id", "seller", "seller_name", "vendor", "vendor_name", "merchant", "warehouse",
        "carrier", "courier", "shipping_company",
        "satici", "satici_id", "satici_adi", "magaza", "depo", "kargo_firmasi", "kargo_sirketi", "kargo",
    ),
}

REQUIRED: tuple[str, ...] = tuple(c.name for c in COLUMNS if c.required)
OPTIONAL: tuple[str, ...] = tuple(c.name for c in COLUMNS if not c.required)
ALL: tuple[str, ...] = tuple(c.name for c in COLUMNS)
DATE_COLUMNS: tuple[str, ...] = tuple(c.name for c in COLUMNS if c.dtype == "datetime")
