"""Ortak yardımcı fonksiyonlar."""
from __future__ import annotations

import re
import secrets
import time
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Istanbul")
BASE = "https://www.amazon.com.tr"

# Amazon Depo durum sıralaması (yüksek = daha iyi)
DURUM_SIRASI = {
    "yeni gibi": 4,
    "çok iyi": 3,
    "iyi": 2,
    "kabul edilebilir": 1,
}
DURUM_ADLARI = {4: "Yeni Gibi", 3: "Çok İyi", 2: "İyi", 1: "Kabul Edilebilir", 0: "Hepsi"}


def log(msg: str) -> None:
    print(simdi().strftime("[%Y-%m-%d %H:%M:%S]"), msg, flush=True)


def simdi() -> datetime:
    return datetime.now(TZ)


def ts() -> int:
    return int(time.time())


def yeni_id() -> str:
    return secrets.token_hex(3)


def fiyat_parse(text: str | None) -> float | None:
    """'148.816,55 TL' -> 148816.55"""
    if not text:
        return None
    m = re.search(r"\d[\d.]*(?:,\d+)?", text.replace("\xa0", " "))
    if not m:
        return None
    try:
        return float(m.group(0).replace(".", "").replace(",", "."))
    except ValueError:
        return None


def fiyat_str(v: float | None) -> str:
    if v is None:
        return "?"
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if s.endswith(",00"):
        s = s[:-3]
    return f"{s} TL"


def html_escape(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


ASIN_RE = re.compile(r"(?:/dp/|/gp/product/|/gp/aw/d/|/product/|asin=)([A-Z0-9]{10})", re.I)


def asin_bul(metin: str) -> str | None:
    """Amazon linkinden veya düz metinden ASIN çıkarır."""
    metin = (metin or "").strip()
    m = ASIN_RE.search(metin)
    if m:
        return m.group(1).upper()
    if re.fullmatch(r"[A-Za-z0-9]{10}", metin):
        return metin.upper()
    return None


def durum_puani(durum: str) -> int:
    d = (durum or "").lower()
    for ad, puan in DURUM_SIRASI.items():
        if ad in d:
            # "iyi" kelimesi "çok iyi" içinde de geçer; uzun olan önce kontrol edildi
            return puan
    return 0


def saat_araliginda(bas: str, bit: str, an: datetime | None = None) -> bool:
    """'23:00'-'08:00' gibi gece yarısını aşan aralıkları da destekler."""
    an = an or simdi()
    try:
        b = tuple(map(int, bas.split(":")))
        e = tuple(map(int, bit.split(":")))
    except (ValueError, AttributeError):
        return False
    t = (an.hour, an.minute)
    return (b <= t < e) if b <= e else (t >= b or t < e)
