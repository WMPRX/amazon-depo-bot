"""amazon.com.tr istemcisi: Amazon Depo tekliflerini ve aramalarını okur."""
from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass, field
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

from .util import BASE, durum_puani, fiyat_parse, log

DEPO_SATICI = "amazon depo"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]


@dataclass
class Teklif:
    asin: str
    baslik: str
    durum: str  # "İkinci El - Yeni Gibi"
    fiyat: float | None
    teklif_id: str
    aciklama: str = ""  # Depo'nun durum notu ("Ambalaj zarar görmüş" vb.)
    resim: str = ""

    @property
    def durum_puani(self) -> int:
        return durum_puani(self.durum)

    @property
    def link(self) -> str:
        return f"{BASE}/dp/{self.asin}"

    @property
    def aod_link(self) -> str:
        return f"{BASE}/dp/{self.asin}?aod=1"


@dataclass
class UrunTeklifleri:
    asin: str
    baslik: str = ""
    resim: str = ""
    depo: list[Teklif] = field(default_factory=list)
    yeni_en_dusuk: float | None = None  # Sıfır ürünün en düşük fiyatı (indirim hesabı için)
    toplam_teklif: int = 0

    @property
    def depo_en_dusuk(self) -> float | None:
        f = [t.fiyat for t in self.depo if t.fiyat]
        return min(f) if f else None


class EngelHatasi(Exception):
    """Amazon geçici olarak 503 / doğrulama sayfası döndürdü."""


class Amazon:
    def __init__(self) -> None:
        self.istek_sayisi = 0
        self.engel_sayisi = 0
        self.yeni_oturum()

    def yeni_oturum(self) -> None:
        self.s = requests.Session()
        self.s.headers.update(
            {
                "User-Agent": random.choice(USER_AGENTS),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.6,en;q=0.5",
            }
        )

    def get(self, url: str) -> str:
        son_hata: Exception | None = None
        for deneme in range(3):
            self.istek_sayisi += 1
            try:
                r = self.s.get(url, timeout=25)
                if r.status_code == 503 or "validateCaptcha" in r.text:
                    self.engel_sayisi += 1
                    raise EngelHatasi(f"Amazon geçici engel (HTTP {r.status_code})")
                if r.status_code == 404:
                    return ""
                r.raise_for_status()
                return r.text
            except (requests.RequestException, EngelHatasi) as e:
                son_hata = e
                bekle = 8 * (deneme + 1) + random.uniform(0, 6)
                log(f"  ! {e}; {bekle:.0f} sn sonra tekrar denenecek")
                time.sleep(bekle)
                self.yeni_oturum()
        raise son_hata  # type: ignore[misc]

    # ------------------------------------------------------------------ #
    def urun_teklifleri(self, asin: str) -> UrunTeklifleri:
        """Bir ürünün tüm tekliflerini (All Offers Display) okur."""
        url = (
            f"{BASE}/gp/product/ajax/aodAjaxMain/ref=dp_aod_ALL_mbc"
            f"?asin={asin}&pc=dp&experienceId=aodAjaxMain"
        )
        html = self.get(url)
        sonuc = UrunTeklifleri(asin=asin)
        if not html:
            return sonuc
        return self.aod_parse(asin, html)

    @staticmethod
    def aod_parse(asin: str, html: str) -> UrunTeklifleri:
        soup = BeautifulSoup(html, "lxml")
        sonuc = UrunTeklifleri(asin=asin)
        t = soup.select_one("#aod-asin-title-text")
        sonuc.baslik = t.get_text(" ", strip=True) if t else asin
        img = soup.select_one("#aod-asin-image-id")
        sonuc.resim = img.get("src", "") if img else ""
        cnt = soup.select_one("#aod-total-offer-count")
        try:
            sonuc.toplam_teklif = int(cnt.get("value", 0)) if cnt else 0
        except ValueError:
            pass

        gorulen: set[str] = set()
        for o in soup.select("#aod-pinned-offer, #aod-offer"):
            heading = o.select_one("#aod-offer-heading")
            durum = re.sub(r"\s+", " ", heading.get_text(" ", strip=True)) if heading else ""
            fiyat = Amazon._fiyat(o)
            sold = o.select_one("#aod-offer-soldBy")
            satici = sold.get_text(" ", strip=True).lower() if sold else ""

            if durum.lower().startswith("yeni") and fiyat:
                if sonuc.yeni_en_dusuk is None or fiyat < sonuc.yeni_en_dusuk:
                    sonuc.yeni_en_dusuk = fiyat

            if DEPO_SATICI not in satici:
                continue
            inp = o.select_one('input[name$="[offerListingId]"]')
            tid = inp.get("value") if inp and inp.get("value") else f"{durum}|{fiyat}"
            if tid in gorulen:
                continue
            gorulen.add(tid)
            notlar = [
                e.get_text(" ", strip=True)
                for e in o.select("#aod-condition-container [id^=condition-text-block-title]")
            ]
            aciklama = next((n for n in reversed(notlar) if n and n.lower() != "durum"), "")
            sonuc.depo.append(
                Teklif(asin, sonuc.baslik, durum or "İkinci El", fiyat, tid, aciklama, sonuc.resim)
            )
        return sonuc

    @staticmethod
    def _fiyat(o) -> float | None:
        p = o.select_one(".apex-pricetopay-accessibility-label") or o.select_one(".a-price .a-offscreen")
        fiyat = fiyat_parse(p.get_text(strip=True) if p else None)
        if fiyat is None:
            w = o.select_one(".a-price-whole")
            f = o.select_one(".a-price-fraction")
            if w:
                fiyat = fiyat_parse(w.get_text(strip=True).rstrip(",.") + "," + (f.get_text(strip=True) if f else "00"))
        return fiyat

    # ------------------------------------------------------------------ #
    def depo_arama(self, kelime: str, sayfa: int = 1) -> list[tuple[str, str, str]]:
        """Amazon Depo (warehouse-deals) araması: [(asin, başlık, resim)]"""
        url = f"{BASE}/s?k={quote_plus(kelime)}&i=warehouse-deals&s=date-desc-rank&page={sayfa}"
        return self.arama_parse(self.get(url))

    @staticmethod
    def arama_parse(html: str) -> list[tuple[str, str, str]]:
        soup = BeautifulSoup(html or "", "lxml")
        sonuc = []
        for it in soup.select('div[data-component-type="s-search-result"][data-asin]'):
            asin = it.get("data-asin", "").strip()
            if not re.fullmatch(r"[A-Z0-9]{10}", asin):
                continue
            h = it.select_one("h2")
            img = it.select_one("img.s-image")
            sonuc.append((asin, h.get_text(" ", strip=True) if h else asin, img.get("src", "") if img else ""))
        return sonuc
