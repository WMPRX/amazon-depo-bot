"""Takip listesini kontrol eden ve bildirim kararlarını veren çekirdek mantık."""
from __future__ import annotations

import random
import re
import time
import unicodedata

from .amazon import Amazon, Teklif, UrunTeklifleri
from .store import Veri
from .telegram import Telegram
from .util import DURUM_ADLARI, fiyat_str, html_escape, log, saat_araliginda, simdi, ts

GECMIS_MAX_NOKTA = 600
BILDIRIM_MAX = 300


class Kontrolcu:
    def __init__(self, amz: Amazon, tg: Telegram, veri: Veri) -> None:
        self.amz = amz
        self.tg = tg
        self.veri = veri
        self.sessiz_mod = False  # ilk kurulumda mevcutları bildirmemek için
        bu = self.veri.state.setdefault("bildirilen_urunler", {})
        if not bu:  # özellik öncesi bildirilmiş ürünleri de say
            for b in reversed(self.veri.bildirimler):
                if b.get("tip") in ("yeni", "dusus") and b.get("asin"):
                    bu[b["asin"]] = {"ts": b["ts"], "takip": ""}

    # ------------------------------------------------------------------ #
    def bekle(self, ayarlar: dict) -> None:
        lo, hi = ayarlar.get("istekler_arasi_bekleme_sn", [2, 5])
        time.sleep(random.uniform(float(lo), float(hi)))

    def tur(self, cfg: dict) -> int:
        """Tüm aktif takipleri bir kez kontrol eder. Gönderilen bildirim sayısını döner."""
        ayarlar = cfg["ayarlar"]
        gonderilen = 0
        st = self.veri.status.setdefault("takipler", {})
        aktif_idler = {t["id"] for t in cfg["takip"]}
        for k in list(st):
            if k not in aktif_idler:
                del st[k]

        for takip in cfg["takip"]:
            if not takip.get("aktif", True):
                continue
            durum = st.setdefault(takip["id"], {"ardisik_hata": 0})
            try:
                if takip["tur"] == "asin" and takip.get("asin"):
                    gonderilen += self._asin_kontrol(takip, ayarlar, durum)
                elif takip["tur"] == "arama" and takip.get("arama"):
                    gonderilen += self._arama_kontrol(takip, ayarlar, durum)
                else:
                    continue
                durum["ardisik_hata"] = 0
                durum["hata"] = ""
            except Exception as e:  # bir takibin hatası diğerlerini durdurmasın
                log(f"  ! Hata ({takip['ad']}): {e}")
                durum["ardisik_hata"] = durum.get("ardisik_hata", 0) + 1
                durum["hata"] = str(e)[:200]
                if durum["ardisik_hata"] == 15 and ayarlar.get("hata_bildirimi", True):
                    self.tg.gonder(
                        f"⚠️ <b>{html_escape(takip['ad'])}</b> 15 kez üst üste kontrol edilemedi.\n"
                        f"Son hata: <code>{html_escape(str(e)[:200])}</code>\n"
                        "Amazon geçici olarak engelliyor olabilir; bot denemeye devam ediyor.",
                        sessiz=True,
                    )
                self.amz.yeni_oturum()
            durum["son_kontrol"] = ts()
            self.bekle(ayarlar)
        return gonderilen

    # ------------------------------------------------------------------ #
    def _asin_kontrol(self, takip: dict, ayarlar: dict, durum: dict) -> int:
        log(f"ASIN: {takip['ad']} ({takip['asin']})")
        u = self.amz.urun_teklifleri(takip["asin"])
        log(f"  {len(u.depo)} Depo teklifi, en düşük {fiyat_str(u.depo_en_dusuk)} (sıfır: {fiyat_str(u.yeni_en_dusuk)})")
        self._gecmis_ekle(u)
        durum.update(
            baslik=u.baslik, resim=u.resim, asin=u.asin, depo_sayisi=len(u.depo),
            depo_en_dusuk=u.depo_en_dusuk, yeni_en_dusuk=u.yeni_en_dusuk,
            teklifler=[{"durum": t.durum, "fiyat": t.fiyat, "aciklama": t.aciklama} for t in u.depo][:10],
        )
        n = self._degerlendir(u, takip, ayarlar)
        durum["bildirildi"] = (self.veri.state.get("bildirilen_urunler", {}).get(u.asin) or {}).get("ts")
        return n

    def _arama_kontrol(self, takip: dict, ayarlar: dict, durum: dict) -> int:
        kelime = takip["arama"]
        log(f"Arama: {takip['ad']} ({kelime!r})")
        sonuclar = self.amz.depo_arama(kelime)
        self.bekle(ayarlar)
        eslesen = [(a, b) for a, b, _ in sonuclar if kelime_filtresi(b, takip)]
        log(f"  {len(sonuclar)} sonuç, filtreden geçen {len(eslesen)}")
        gorulen = self.veri.state["arama_asinleri"].setdefault(takip["id"], {})
        limit = int(ayarlar.get("arama_detay_limiti", 8))
        yenileme = int(ayarlar.get("arama_tekrar_kontrol_dk", 15)) * 60
        an = ts()
        eslesen.sort(key=lambda x: gorulen.get(x[0], 0))  # önce hiç bakılmamışlar
        gonderilen, incelenen = 0, 0
        for asin, _ in eslesen:
            if incelenen >= limit:
                break
            if an - gorulen.get(asin, 0) < yenileme:
                continue
            u = self.amz.urun_teklifleri(asin)
            incelenen += 1
            gorulen[asin] = an
            self._gecmis_ekle(u)
            gonderilen += self._degerlendir(u, takip, ayarlar)
            self.bekle(ayarlar)
        durum.update(sonuc_sayisi=len(sonuclar), eslesen=len(eslesen), incelenen=incelenen)
        return gonderilen

    # ------------------------------------------------------------------ #
    def _degerlendir(self, u: UrunTeklifleri, takip: dict, ayarlar: dict) -> int:
        if not u.baslik:  # sayfa okunamadı; mevcut kayıtları silme
            return 0
        teklifler_st = self.veri.state["teklifler"]
        gonderilen = 0
        mevcut_keyler = set()
        for t in sorted(u.depo, key=lambda x: x.fiyat or 1e15):
            key = f"{t.asin}|{t.teklif_id}"
            mevcut_keyler.add(key)
            uygun, neden = filtre_uygun(t, u, takip)
            eski = teklifler_st.get(key)
            if eski is None:
                teklifler_st[key] = {"fiyat": t.fiyat, "ilk": ts(), "zaman": ts(), "takip": takip["id"],
                                     "baslik": t.baslik[:90], "bildirildi": False}
                eski = teklifler_st[key]
                if uygun:
                    log(f"  ★ YENİ: {t.durum} {fiyat_str(t.fiyat)}")
                    gonderilen += self._bildir("yeni", t, u, takip, ayarlar)
                    eski["bildirildi"] = True
                else:
                    log(f"  - yeni teklif filtreye takıldı ({neden}): {fiyat_str(t.fiyat)}")
            else:
                eski_fiyat = eski.get("fiyat")
                if uygun and not eski.get("bildirildi"):
                    # önceden filtreye takılan teklif artık uygun (ör. fiyat düştü / filtre değişti)
                    gonderilen += self._bildir("yeni", t, u, takip, ayarlar)
                    eski["bildirildi"] = True
                elif (uygun and ayarlar.get("fiyat_dususunde_bildir", True) and t.fiyat and eski_fiyat
                      and t.fiyat < eski_fiyat * (1 - float(ayarlar.get("min_fiyat_dususu_yuzde", 1)) / 100)):
                    log(f"  ↓ FİYAT DÜŞTÜ: {fiyat_str(eski_fiyat)} -> {fiyat_str(t.fiyat)}")
                    gonderilen += self._bildir("dusus", t, u, takip, ayarlar, eski_fiyat=eski_fiyat)
                eski["fiyat"] = t.fiyat
                eski["zaman"] = ts()

        # Artık listede olmayan (satılan) teklifler
        for key in [k for k in teklifler_st if k.startswith(u.asin + "|") and k not in mevcut_keyler]:
            eski = teklifler_st.pop(key)
            if eski.get("bildirildi") and ayarlar.get("tukendiginde_bildir") and not ayarlar.get("urun_basina_tek_bildirim"):
                self.tg.gonder(
                    f"❌ <b>Amazon Depo teklifi kalktı</b>\n📦 {html_escape(eski.get('baslik', u.asin))}\n"
                    f"💰 Son fiyat: {fiyat_str(eski.get('fiyat'))}",
                    sessiz=True,
                )
                self._kaydet_bildirim("tukendi", u.asin, eski.get("baslik", ""), eski.get("fiyat"), None, "", takip, u.resim)
        return gonderilen

    def _bildir(self, tip: str, t: Teklif, u: UrunTeklifleri, takip: dict, ayarlar: dict,
                eski_fiyat: float | None = None) -> int:
        bu = self.veri.state.setdefault("bildirilen_urunler", {})
        if ayarlar.get("urun_basina_tek_bildirim"):
            onceki = bu.get(t.asin)
            gun = float(ayarlar.get("tek_bildirim_sifirlama_gun") or 0)
            if onceki and (gun <= 0 or ts() - onceki["ts"] < gun * 86400):
                log(f"  · {t.asin} daha önce bildirildi; tek bildirim ayarı nedeniyle atlandı")
                return 0
        bu[t.asin] = {"ts": ts(), "takip": takip["id"]}
        self._kaydet_bildirim(tip, t.asin, t.baslik, t.fiyat, eski_fiyat, t.durum, takip, u.resim)
        if self.sessiz_mod:
            return 0
        sessiz_saat = ayarlar.get("sessiz_saatler", {})
        sessiz = bool(sessiz_saat.get("aktif")) and saat_araliginda(sessiz_saat.get("baslangic", "00:00"),
                                                                     sessiz_saat.get("bitis", "08:00"))
        butonlar = [[{"text": "🛒 Amazon'da aç", "url": t.aod_link}]]
        if takip["tur"] == "asin":
            butonlar.append([{"text": "🔕 Takibi bırak", "callback_data": f"sil:{takip['id']}"},
                             {"text": "⏸ Duraklat", "callback_data": f"pasif:{takip['id']}"}])
        else:
            butonlar.append([{"text": "📌 Bu ürünü ayrıca takip et", "callback_data": f"ekle:{t.asin}"}])
        self.tg.gonder(mesaj_olustur(tip, t, u, takip, eski_fiyat), butonlar=butonlar,
                       resim=u.resim if ayarlar.get("resimli_bildirim", True) else None, sessiz=sessiz)
        return 1

    def _kaydet_bildirim(self, tip, asin, baslik, fiyat, eski_fiyat, durum, takip, resim) -> None:
        b = self.veri.bildirimler
        b.insert(0, {"ts": ts(), "tip": tip, "asin": asin, "baslik": (baslik or "")[:120], "fiyat": fiyat,
                     "eski_fiyat": eski_fiyat, "durum": durum, "takip": takip["ad"], "resim": resim,
                     "sessiz": self.sessiz_mod})
        del b[BILDIRIM_MAX:]

    def _gecmis_ekle(self, u: UrunTeklifleri) -> None:
        if not u.baslik:
            return
        h = self.veri.history.setdefault(u.asin, {"p": []})
        h["baslik"] = u.baslik[:150]
        h["resim"] = u.resim
        nokta = [ts(), u.depo_en_dusuk, u.yeni_en_dusuk]
        p = h["p"]
        # Sadece değişiklikte veya 6 saatte bir nokta ekle (dosya küçük kalsın)
        if not p or p[-1][1:] != nokta[1:] or nokta[0] - p[-1][0] > 6 * 3600:
            p.append(nokta)
            del p[:-GECMIS_MAX_NOKTA]

    # ------------------------------------------------------------------ #
    def gunluk_ozet(self, cfg: dict) -> None:
        oz = cfg["ayarlar"].get("gunluk_ozet", {})
        if not oz.get("aktif"):
            return
        bugun = simdi().strftime("%Y-%m-%d")
        if self.veri.state.get("son_ozet") == bugun or simdi().strftime("%H:%M") < oz.get("saat", "09:00"):
            return
        self.veri.state["son_ozet"] = bugun
        st = self.veri.status.get("takipler", {})
        satirlar = []
        for i, t in enumerate(cfg["takip"], 1):
            d = st.get(t["id"], {})
            ikon = "⏸" if not t.get("aktif", True) else ("🟢" if d.get("depo_sayisi") else "⚪️")
            ek = ""
            if t["tur"] == "asin":
                ek = f" — Depo: {d.get('depo_sayisi', 0)} adet, en düşük {fiyat_str(d.get('depo_en_dusuk'))}" \
                    if d.get("depo_sayisi") else " — Depo'da yok"
            satirlar.append(f"{ikon} {i}. {html_escape(t['ad'])}{ek}")
        son24 = [b for b in self.veri.bildirimler if b["ts"] > ts() - 86400 and b["tip"] != "tukendi"]
        self.tg.gonder(
            "☀️ <b>Günlük Amazon Depo özeti</b>\n\n" + ("\n".join(satirlar) or "Takip listesi boş.")
            + f"\n\n🔔 Son 24 saatte {len(son24)} bildirim · 🔁 {self.veri.status.get('tur', 0)} tur kontrol",
            sessiz=True,
        )


# --------------------------------------------------------------------------- #
def norm(s: str) -> str:
    """Büyük/küçük harf, Türkçe karakter ve noktalama farklarını yok sayar."""
    s = unicodedata.normalize("NFKD", str(s).replace("İ", "i").replace("I", "ı").lower())
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ı", "i")
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


def kelime_filtresi(baslik: str, takip: dict) -> bool:
    b = f" {norm(baslik)} "
    icermeli = [norm(k) for k in takip.get("icermeli") or [] if norm(k)]
    if not icermeli and takip.get("tur") == "arama":
        # Filtre boşsa: arama kelimelerinin HEPSİ başlıkta geçmeli
        # (Amazon araması gevşek; "galaxy s26 ultra" için iPhone da döndürebiliyor)
        icermeli = norm(takip.get("arama", "")).split()
    if any(k not in b for k in icermeli):
        return False
    if any(k in b for k in (norm(k) for k in takip.get("icermemeli") or []) if k):
        return False
    return True


def indirim_yuzde(t: Teklif, u: UrunTeklifleri) -> float | None:
    if t.fiyat and u.yeni_en_dusuk and u.yeni_en_dusuk > 0:
        return round((1 - t.fiyat / u.yeni_en_dusuk) * 100, 1)
    return None


def filtre_uygun(t: Teklif, u: UrunTeklifleri, takip: dict) -> tuple[bool, str]:
    mx = takip.get("max_fiyat")
    if mx and t.fiyat and t.fiyat > float(mx):
        return False, f"max fiyat {fiyat_str(float(mx))}"
    md = int(takip.get("min_durum") or 0)
    if md and t.durum_puani and t.durum_puani < md:
        return False, f"durum < {DURUM_ADLARI[md]}"
    mi = takip.get("min_indirim_yuzde")
    ind = indirim_yuzde(t, u)
    if mi and ind is not None and ind < float(mi):
        return False, f"indirim %{ind} < %{mi}"
    if takip["tur"] == "arama" and not kelime_filtresi(t.baslik, takip):
        return False, "kelime filtresi"
    return True, ""


def mesaj_olustur(tip: str, t: Teklif, u: UrunTeklifleri, takip: dict, eski_fiyat: float | None) -> str:
    if tip == "dusus":
        ust = "📉 <b>AMAZON DEPO'DA FİYAT DÜŞTÜ!</b>"
        fiyat = f"<s>{fiyat_str(eski_fiyat)}</s> ➜ <b>{fiyat_str(t.fiyat)}</b>"
    else:
        ust = "🚨 <b>AMAZON DEPO'DA YENİ ÜRÜN!</b>"
        fiyat = f"<b>{fiyat_str(t.fiyat)}</b>"
    ind = indirim_yuzde(t, u)
    satirlar = [
        ust, "",
        f"📦 {html_escape(t.baslik[:180])}",
        f"🏷 {html_escape(t.durum)}",
    ]
    if t.aciklama:
        satirlar.append(f"📝 <i>{html_escape(t.aciklama[:200])}</i>")
    satirlar.append(f"💰 {fiyat}")
    if u.yeni_en_dusuk:
        satirlar.append(f"🆕 Sıfırı: {fiyat_str(u.yeni_en_dusuk)}" + (f"  (<b>%{ind:g} ucuz</b>)" if ind and ind > 0 else ""))
    if len(u.depo) > 1:
        satirlar.append(f"📚 Depo'da toplam {len(u.depo)} teklif var")
    satirlar.append(f"🔎 Takip: {html_escape(takip['ad'])}")
    return "\n".join(satirlar)
