#!/usr/bin/env python3
"""
Amazon Depo Takip Botu
======================
amazon.com.tr üzerinde "Amazon Depo" (ikinci el / yenilenmiş) satıcısından
istediğiniz bir ürün listelendiğinde Telegram üzerinden anında bildirim gönderir.

İki takip türü vardır (config.yaml):
  - asin  : Belirli bir ürünün Amazon Depo tekliflerini izler (en güvenilir yöntem).
  - arama : Anahtar kelimeyle Amazon Depo (warehouse-deals) aramasını izler.

Kullanım:
  python bot.py                 # tek tur kontrol yapar ve çıkar
  python bot.py --sure 345      # 345 dakika boyunca döngüde çalışır (GitHub Actions)
  python bot.py --test-telegram # Telegram ayarlarını test eder
"""

from __future__ import annotations

import argparse
import json
import os
import random
import re
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from urllib.parse import quote_plus

import requests
import yaml
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.yaml"
STATE_PATH = ROOT / "state.json"

BASE = "https://www.amazon.com.tr"
DEPO_SATICI = "amazon depo"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
]


def log(msg: str) -> None:
    print(time.strftime("[%Y-%m-%d %H:%M:%S]"), msg, flush=True)


# --------------------------------------------------------------------------- #
# Yardımcılar
# --------------------------------------------------------------------------- #
def fiyat_parse(text: str | None) -> float | None:
    """'148.816,55 TL' -> 148816.55"""
    if not text:
        return None
    m = re.search(r"[\d.]+(?:,\d+)?", text.replace("\xa0", " "))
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
    return f"{s} TL"


def html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


@dataclass
class Teklif:
    asin: str
    baslik: str
    durum: str  # "İkinci El - Yeni Gibi" vb.
    fiyat: float | None
    teklif_id: str  # offerListingId (yoksa durum+fiyat'tan üretilir)

    @property
    def link(self) -> str:
        return f"{BASE}/dp/{self.asin}"

    @property
    def aod_link(self) -> str:
        return f"{BASE}/dp/{self.asin}?aod=1"


class CaptchaError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Amazon istemcisi
# --------------------------------------------------------------------------- #
class Amazon:
    def __init__(self) -> None:
        self.yeni_oturum()

    def yeni_oturum(self) -> None:
        self.s = requests.Session()
        self.s.headers.update(
            {
                "User-Agent": random.choice(USER_AGENTS),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.6,en;q=0.5",
                "Cache-Control": "no-cache",
                "Pragma": "no-cache",
            }
        )

    def get(self, url: str) -> str:
        son_hata: Exception | None = None
        for deneme in range(3):
            try:
                r = self.s.get(url, timeout=25)
                text = r.text
                if r.status_code == 503 or "validateCaptcha" in text or "/errors/validateCaptcha" in text:
                    raise CaptchaError(f"Captcha/503 (HTTP {r.status_code})")
                if r.status_code == 404:
                    return ""
                r.raise_for_status()
                return text
            except (requests.RequestException, CaptchaError) as e:
                son_hata = e
                bekle = 5 * (deneme + 1) + random.uniform(0, 5)
                log(f"  ! İstek başarısız ({e}); {bekle:.0f} sn sonra yeni oturumla tekrar denenecek")
                time.sleep(bekle)
                self.yeni_oturum()
        raise son_hata  # type: ignore[misc]

    # Belirli bir ASIN için tüm teklifler (All Offers Display)
    def depo_teklifleri(self, asin: str) -> tuple[str, list[Teklif]]:
        url = (
            f"{BASE}/gp/product/ajax/aodAjaxMain/ref=dp_aod_ALL_mbc"
            f"?asin={asin}&pc=dp&experienceId=aodAjaxMain"
        )
        html = self.get(url)
        if not html:
            return "", []
        soup = BeautifulSoup(html, "lxml")
        t = soup.select_one("#aod-asin-title-text")
        baslik = t.get_text(" ", strip=True) if t else asin

        teklifler: list[Teklif] = []
        for o in soup.select("#aod-pinned-offer, #aod-offer"):
            sold = o.select_one("#aod-offer-soldBy")
            satici = sold.get_text(" ", strip=True).lower() if sold else ""
            if DEPO_SATICI not in satici:
                continue
            heading = o.select_one("#aod-offer-heading")
            durum = re.sub(r"\s+", " ", heading.get_text(" ", strip=True)) if heading else "İkinci El"
            p = o.select_one(".apex-pricetopay-accessibility-label") or o.select_one(
                ".a-price .a-offscreen"
            )
            fiyat = fiyat_parse(p.get_text(strip=True) if p else None)
            if fiyat is None:
                w = o.select_one(".a-price-whole")
                f = o.select_one(".a-price-fraction")
                if w:
                    fiyat = fiyat_parse(w.get_text(strip=True) + (f.get_text(strip=True) if f else ""))
            inp = o.select_one('input[name$="[offerListingId]"]')
            tid = inp.get("value") if inp and inp.get("value") else f"{durum}|{fiyat}"
            if any(x.teklif_id == tid for x in teklifler):
                continue  # sabitlenmiş teklif listede de tekrar görünebiliyor
            teklifler.append(Teklif(asin, baslik, durum, fiyat, tid))
        return baslik, teklifler

    # Amazon Depo araması (warehouse-deals)
    def depo_arama(self, kelime: str, sayfa: int = 1) -> list[tuple[str, str, str]]:
        url = f"{BASE}/s?k={quote_plus(kelime)}&i=warehouse-deals&s=date-desc-rank&page={sayfa}"
        html = self.get(url)
        soup = BeautifulSoup(html, "lxml")
        sonuc = []
        for it in soup.select('div[data-component-type="s-search-result"][data-asin]'):
            asin = it.get("data-asin", "").strip()
            if not re.fullmatch(r"[A-Z0-9]{10}", asin):
                continue
            h = it.select_one("h2")
            baslik = h.get_text(" ", strip=True) if h else asin
            metin = it.get_text(" ", strip=True)
            sonuc.append((asin, baslik, metin))
        return sonuc


# --------------------------------------------------------------------------- #
# Telegram
# --------------------------------------------------------------------------- #
class Telegram:
    def __init__(self) -> None:
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat_ids = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
        if not self.token or not self.chat_ids:
            log("UYARI: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID tanımlı değil; mesajlar sadece loga yazılacak.")

    def gonder(self, mesaj: str) -> None:
        if not self.token or not self.chat_ids:
            log("TELEGRAM (simülasyon):\n" + mesaj)
            return
        for cid in self.chat_ids:
            for deneme in range(3):
                try:
                    r = requests.post(
                        f"https://api.telegram.org/bot{self.token}/sendMessage",
                        data={
                            "chat_id": cid,
                            "text": mesaj,
                            "parse_mode": "HTML",
                            "disable_web_page_preview": "false",
                        },
                        timeout=20,
                    )
                    if r.ok:
                        break
                    log(f"  ! Telegram hatası: {r.status_code} {r.text[:200]}")
                    if r.status_code == 429:
                        time.sleep(int(r.json().get("parameters", {}).get("retry_after", 5)))
                    elif r.status_code < 500:
                        break
                except requests.RequestException as e:
                    log(f"  ! Telegram bağlantı hatası: {e}")
                    time.sleep(3)


# --------------------------------------------------------------------------- #
# Durum (state.json) — daha önce bildirilen teklifler
# --------------------------------------------------------------------------- #
def state_yukle() -> dict:
    if STATE_PATH.exists():
        try:
            return json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"teklifler": {}, "arama_asinleri": {}}


def state_kaydet(state: dict) -> None:
    STATE_PATH.write_text(json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")


def git_commit_state() -> None:
    """GitHub Actions içinde state.json'u repoya geri yazar (bot yeniden başlasa da hatırlasın)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    try:
        if not subprocess.run(["git", "status", "--porcelain", "state.json"], cwd=ROOT,
                              capture_output=True, text=True).stdout.strip():
            return
        cmds = [
            ["git", "config", "user.name", "amazon-depo-bot"],
            ["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"],
            ["git", "add", "state.json"],
            ["git", "commit", "-m", "state: bildirilen teklifler güncellendi [skip ci]"],
            ["git", "pull", "--rebase", "-X", "theirs", "-q"],
            ["git", "push", "-q"],
        ]
        for c in cmds:
            subprocess.run(c, cwd=ROOT, check=True, capture_output=True, text=True)
        log("state.json repoya kaydedildi.")
    except subprocess.CalledProcessError as e:
        log(f"  ! state.json push edilemedi: {e.stderr or e}")


# --------------------------------------------------------------------------- #
# Ana mantık
# --------------------------------------------------------------------------- #
def config_yukle() -> dict:
    cfg = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8")) or {}
    cfg.setdefault("ayarlar", {})
    cfg.setdefault("takip", [])
    return cfg


def kelimeler_uyuyor(baslik: str, takip: dict) -> bool:
    b = baslik.lower()
    for k in takip.get("icermeli", []) or []:
        if str(k).lower() not in b:
            return False
    for k in takip.get("icermemeli", []) or []:
        if str(k).lower() in b:
            return False
    return True


def mesaj_olustur(t: Teklif, etiket: str, eski_fiyat: float | None = None) -> str:
    if eski_fiyat is not None:
        ust = "📉 <b>AMAZON DEPO FİYAT DÜŞTÜ!</b>"
        fiyat = f"<s>{fiyat_str(eski_fiyat)}</s> ➜ <b>{fiyat_str(t.fiyat)}</b>"
    else:
        ust = "🚨 <b>AMAZON DEPO'DA YENİ ÜRÜN!</b>"
        fiyat = f"<b>{fiyat_str(t.fiyat)}</b>"
    return (
        f"{ust}\n\n"
        f"📦 {html_escape(t.baslik[:200])}\n"
        f"🏷 Durum: {html_escape(t.durum)}\n"
        f"💰 Fiyat: {fiyat}\n"
        f"🔎 Takip: {html_escape(etiket)}\n\n"
        f'👉 <a href="{t.aod_link}">Tüm Amazon Depo tekliflerini gör</a>\n'
        f'🛒 <a href="{t.link}">Ürün sayfası</a>'
    )


def teklifleri_degerlendir(teklifler: list[Teklif], takip: dict, etiket: str,
                           state: dict, tg: Telegram, ayarlar: dict) -> bool:
    """Yeni/ucuzlayan teklifleri bildirir. State değiştiyse True döner."""
    degisti = False
    max_fiyat = takip.get("max_fiyat")
    fiyat_dususu = ayarlar.get("fiyat_dususunde_bildir", True)
    for t in teklifler:
        if max_fiyat and t.fiyat and t.fiyat > float(max_fiyat):
            continue
        key = f"{t.asin}|{t.teklif_id}"
        eski = state["teklifler"].get(key)
        if eski is None:
            log(f"  ★ YENİ: {t.baslik[:60]} | {t.durum} | {fiyat_str(t.fiyat)}")
            tg.gonder(mesaj_olustur(t, etiket))
            state["teklifler"][key] = {"fiyat": t.fiyat, "zaman": int(time.time()), "baslik": t.baslik[:80]}
            degisti = True
        else:
            eski_fiyat = eski.get("fiyat")
            if fiyat_dususu and t.fiyat and eski_fiyat and t.fiyat < eski_fiyat - 0.01:
                log(f"  ↓ FİYAT DÜŞTÜ: {t.baslik[:60]} | {fiyat_str(eski_fiyat)} -> {fiyat_str(t.fiyat)}")
                tg.gonder(mesaj_olustur(t, etiket, eski_fiyat=eski_fiyat))
                degisti = True
            if t.fiyat != eski_fiyat:
                eski["fiyat"] = t.fiyat
                degisti = True
            eski["zaman"] = int(time.time())
    return degisti


def bekle(ayarlar: dict) -> None:
    lo, hi = ayarlar.get("istekler_arasi_bekleme_sn", [2, 5])
    time.sleep(random.uniform(lo, hi))


def tur(amz: Amazon, cfg: dict, state: dict, tg: Telegram, ilk_kurulum: bool) -> bool:
    ayarlar = cfg["ayarlar"]
    degisti = False
    sessiz = ilk_kurulum and not ayarlar.get("ilk_calistirmada_mevcutlari_bildir", True)
    hedef_tg = _SessizTelegram() if sessiz else tg

    for takip in cfg["takip"]:
        if takip.get("aktif", True) is False:
            continue
        try:
            if "asin" in takip:
                asin = str(takip["asin"]).strip().upper()
                etiket = takip.get("ad") or asin
                log(f"ASIN kontrol: {etiket}")
                _, teklifler = amz.depo_teklifleri(asin)
                log(f"  {len(teklifler)} Amazon Depo teklifi bulundu")
                degisti |= teklifleri_degerlendir(teklifler, takip, etiket, state, hedef_tg, ayarlar)
                bekle(ayarlar)

            elif "arama" in takip:
                kelime = str(takip["arama"])
                etiket = takip.get("ad") or kelime
                log(f"Arama kontrol: {etiket!r}")
                sonuclar = amz.depo_arama(kelime)
                bekle(ayarlar)
                eslesen = [(a, b) for a, b, _ in sonuclar if kelimeler_uyuyor(b, takip)]
                log(f"  {len(sonuclar)} sonuç, filtreden geçen {len(eslesen)}")
                # Her arama turunda en fazla N ürünün teklif sayfasına bakılır.
                limit = int(takip.get("detay_limiti", ayarlar.get("arama_detay_limiti", 8)))
                gorulen = state["arama_asinleri"].setdefault(kelime, {})
                yenileme = int(ayarlar.get("arama_tekrar_kontrol_dk", 15)) * 60
                simdi = time.time()
                # Önce hiç bakılmamış, sonra en uzun süredir bakılmamış ürünler
                eslesen.sort(key=lambda x: gorulen.get(x[0], 0))
                for asin, _ in eslesen[:limit]:
                    if simdi - gorulen.get(asin, 0) < yenileme:
                        continue
                    _, teklifler = amz.depo_teklifleri(asin)
                    gorulen[asin] = int(simdi)
                    degisti = True
                    degisti |= teklifleri_degerlendir(teklifler, takip, etiket, state, hedef_tg, ayarlar)
                    bekle(ayarlar)
            else:
                log(f"  ! Geçersiz takip kaydı (asin veya arama olmalı): {takip}")
        except Exception as e:  # bir ürünün hatası diğerlerini durdurmasın
            log(f"  ! Hata ({takip.get('ad') or takip}): {e}")
            amz.yeni_oturum()
    return degisti


class _SessizTelegram(Telegram):
    def __init__(self) -> None:
        self.token, self.chat_ids = "", []

    def gonder(self, mesaj: str) -> None:
        pass


def eski_kayitlari_temizle(state: dict, gun: int = 30) -> None:
    sinir = time.time() - gun * 86400
    state["teklifler"] = {k: v for k, v in state["teklifler"].items() if v.get("zaman", 0) >= sinir}
    for k, d in state["arama_asinleri"].items():
        state["arama_asinleri"][k] = {a: z for a, z in d.items() if z >= sinir}


def main() -> int:
    ap = argparse.ArgumentParser(description="Amazon Depo -> Telegram bildirim botu")
    ap.add_argument("--sure", type=float, default=0, help="Döngüde kaç dakika çalışsın (0 = tek tur)")
    ap.add_argument("--test-telegram", action="store_true", help="Telegram'a test mesajı gönder")
    args = ap.parse_args()

    tg = Telegram()
    if args.test_telegram:
        tg.gonder("✅ Amazon Depo botu çalışıyor! Bildirimler bu sohbete gelecek.")
        return 0

    cfg = config_yukle()
    if not cfg["takip"]:
        log("config.yaml içinde takip edilecek ürün yok.")
        return 1

    state = state_yukle()
    ilk_kurulum = not STATE_PATH.exists()
    amz = Amazon()
    aralik = float(cfg["ayarlar"].get("kontrol_araligi_sn", 60))
    bitis = time.time() + args.sure * 60
    son_commit = time.time()
    tur_no = 0

    while True:
        tur_no += 1
        log(f"===== Tur {tur_no} =====")
        if tur(amz, cfg, state, tg, ilk_kurulum and tur_no == 1):
            eski_kayitlari_temizle(state)
            state_kaydet(state)
            # bildirimler kaybolmasın diye değişiklik olduğunda (en sık 10 dk'da bir) kaydet
            if time.time() - son_commit > 600:
                git_commit_state()
                son_commit = time.time()
        elif ilk_kurulum and tur_no == 1:
            state_kaydet(state)

        if args.sure <= 0 or time.time() + aralik > bitis:
            break
        uyku = aralik * random.uniform(0.85, 1.15)
        log(f"{uyku:.0f} sn bekleniyor...")
        time.sleep(uyku)
        try:  # config.yaml GitHub'da değiştiyse çalışırken yeni hâlini al
            if os.environ.get("GITHUB_ACTIONS") == "true":
                subprocess.run(["git", "pull", "--rebase", "--autostash", "-q"], cwd=ROOT,
                               capture_output=True, text=True, timeout=60)
            cfg = config_yukle()
        except Exception as e:
            log(f"  ! config.yaml okunamadı, eskisi kullanılıyor: {e}")

    state_kaydet(state)
    git_commit_state()
    log("Bitti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
