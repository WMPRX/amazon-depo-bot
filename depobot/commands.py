"""Telegram komutları ve buton (callback) işlemleri."""
from __future__ import annotations

from .amazon import Amazon
from .checker import indirim_yuzde
from .store import Veri, config_degistir, config_yukle, takip_normalize
from .telegram import KOMUTLAR, Telegram
from .util import DURUM_ADLARI, asin_bul, fiyat_parse, fiyat_str, html_escape, log, simdi, ts

YARDIM = (
    "🤖 <b>Amazon Depo Bot</b>\n\n"
    + "\n".join(f"/{k} — {html_escape(d)}" for k, d in KOMUTLAR)
    + "\n\n💡 Bir Amazon linkini doğrudan gönderirseniz de takibe eklenir."
)


class KomutIsleyici:
    def __init__(self, tg: Telegram, amz: Amazon, veri: Veri) -> None:
        self.tg = tg
        self.amz = amz
        self.veri = veri
        self.config_degisti = False

    def isle(self, guncellemeler: list[dict]) -> None:
        for g in guncellemeler:
            self.veri.state["tg_offset"] = max(self.veri.state.get("tg_offset", 0), g["update_id"] + 1)
            try:
                if "callback_query" in g:
                    self._callback(g["callback_query"])
                elif "message" in g and g["message"].get("text"):
                    self._mesaj(g["message"])
            except Exception as e:
                log(f"  ! Komut işlenemedi: {e}")

    # ------------------------------------------------------------------ #
    def _callback(self, cb: dict) -> None:
        chat = cb.get("message", {}).get("chat", {}).get("id")
        if not self.tg.yetkili(chat):
            return
        islem, _, arg = (cb.get("data") or "").partition(":")
        if islem == "sil":
            ad = self._sil_id(arg)
            self.tg.cevapla_callback(cb["id"], f"🗑 Silindi: {ad}" if ad else "Zaten silinmiş")
        elif islem == "pasif":
            ad = self._aktiflik(arg, False)
            self.tg.cevapla_callback(cb["id"], f"⏸ Duraklatıldı: {ad}" if ad else "Bulunamadı")
        elif islem == "ekle":
            ad = self._asin_ekle(arg, None)
            self.tg.cevapla_callback(cb["id"], f"📌 Takibe eklendi: {ad}")
        else:
            self.tg.cevapla_callback(cb["id"], "?")

    def _mesaj(self, m: dict) -> None:
        chat = m["chat"]["id"]
        metin = m["text"].strip()
        if not self.tg.yetkili(chat):
            self.tg.gonder(
                f"⛔️ Yetkiniz yok. Bu sohbetin ID'si: <code>{chat}</code>\n"
                "Bot sahibi isterse bu ID'yi TELEGRAM_CHAT_ID secret'ına ekleyebilir.",
                chat_id=str(chat),
            )
            return
        komut, _, arg = metin.partition(" ")
        komut = komut.split("@")[0].lower().lstrip("/")
        arg = arg.strip()
        cevap = lambda s, **k: self.tg.gonder(s, chat_id=str(chat), **k)  # noqa: E731

        if not metin.startswith("/"):
            if asin_bul(metin):
                komut, arg = "ekle", metin
            else:
                return cevap("Komutları görmek için /yardim yazın.")

        log(f"Telegram komutu: /{komut} {arg}")
        if komut in ("start", "yardim", "help"):
            cevap(YARDIM)
        elif komut == "liste":
            cevap(self._liste())
        elif komut == "ekle":
            parca = arg.split()
            asin = asin_bul(parca[0]) if parca else None
            if not asin:
                return cevap("Kullanım: <code>/ekle https://www.amazon.com.tr/dp/B0XXXXXXXX 25000</code>")
            mx = fiyat_parse(parca[1]) if len(parca) > 1 else None
            ad = self._asin_ekle(asin, mx)
            cevap(f"📌 Takibe eklendi: <b>{html_escape(ad)}</b>" + (f"\n💰 Max fiyat: {fiyat_str(mx)}" if mx else "")
                  + "\nBir sonraki turda kontrol edilecek.")
        elif komut == "ara":
            kelime, _, mx = arg.partition("|")
            kelime = kelime.strip()
            if not kelime:
                return cevap("Kullanım: <code>/ara playstation 5 | 25000</code>")
            mxf = fiyat_parse(mx)

            def f(cfg):
                if any(x.get("tur") == "arama" and x.get("arama", "").lower() == kelime.lower() for x in cfg["takip"]):
                    return
                cfg["takip"].append(takip_normalize({"ad": kelime, "tur": "arama", "arama": kelime,
                                                     "icermeli": [], "max_fiyat": mxf, "eklenme": ts()}))
            config_degistir(f, f"Arama takibi eklendi: {kelime}")
            self.config_degisti = True
            cevap(f"🔎 Arama takibi eklendi: <b>{html_escape(kelime)}</b>" + (f" (max {fiyat_str(mxf)})" if mxf else ""))
        elif komut == "sil":
            t = self._no_ile(arg)
            if not t:
                return cevap("Kullanım: <code>/sil 2</code> (numara için /liste)")
            self._sil_id(t["id"])
            cevap(f"🗑 Silindi: <b>{html_escape(t['ad'])}</b>")
        elif komut == "fiyat":
            no, _, tutar = arg.partition(" ")
            t = self._no_ile(no)
            mx = fiyat_parse(tutar)
            if not t:
                return cevap("Kullanım: <code>/fiyat 2 25000</code>  (0 = sınırsız)")

            def f(cfg):
                for x in cfg["takip"]:
                    if x["id"] == t["id"]:
                        x["max_fiyat"] = mx or None
            config_degistir(f, f"Max fiyat güncellendi: {t['ad']}")
            self.config_degisti = True
            cevap(f"💰 <b>{html_escape(t['ad'])}</b> max fiyat: {fiyat_str(mx) if mx else 'sınırsız'}")
        elif komut == "kontrol":
            asin = asin_bul(arg) or ((self._no_ile(arg) or {}).get("asin"))
            if not asin:
                return cevap("Kullanım: <code>/kontrol B0XXXXXXXX</code> veya <code>/kontrol 1</code>")
            cevap("⏳ Kontrol ediliyor...")
            cevap(self._anlik_kontrol(asin))
        elif komut == "gecmis":
            t = self._no_ile(arg)
            asin = (t or {}).get("asin") or asin_bul(arg)
            cevap(self._gecmis(asin) if asin else "Kullanım: <code>/gecmis 1</code>")
        elif komut == "sifirla":
            t = self._no_ile(arg)
            asin = (t or {}).get("asin") or asin_bul(arg)
            bu = self.veri.state.setdefault("bildirilen_urunler", {})
            if t and t["tur"] == "arama":
                silinen = [a for a, v in bu.items() if v.get("takip") == t["id"]]
            elif asin:
                silinen = [asin] if asin in bu else []
            else:
                return cevap("Kullanım: <code>/sifirla 1</code> (numara için /liste)")
            for a in silinen:
                bu.pop(a, None)
            ad = html_escape((t or {}).get("ad") or asin)
            cevap(f"🔔 <b>{ad}</b> için bildirim kaydı sıfırlandı; Depo'ya düşerse tekrar bildirilecek."
                  if silinen else f"ℹ️ <b>{ad}</b> için henüz bildirim kaydı yok.")
        elif komut == "durum":
            cevap(self._durum())
        elif komut in ("durdur", "devam"):
            dur = komut == "durdur"
            config_degistir(lambda c: c["ayarlar"].__setitem__("duraklatildi", dur),
                            "Bot duraklatıldı" if dur else "Bot devam ediyor")
            self.config_degisti = True
            cevap("⏸ Kontroller duraklatıldı. /devam ile sürdürebilirsiniz." if dur else "▶️ Kontroller sürüyor.")
        else:
            cevap("Bilinmeyen komut. /yardim")

    # ------------------------------------------------------------------ #
    def _no_ile(self, no: str) -> dict | None:
        try:
            i = int(no.strip()) - 1
            tk = config_yukle()["takip"]
            return tk[i] if 0 <= i < len(tk) else None
        except ValueError:
            return None

    def _sil_id(self, tid: str) -> str | None:
        bulunan = {}

        def f(cfg):
            for x in cfg["takip"]:
                if x["id"] == tid:
                    bulunan["ad"] = x["ad"]
            cfg["takip"] = [x for x in cfg["takip"] if x["id"] != tid]
        config_degistir(f, "Takip silindi")
        self.config_degisti = True
        return bulunan.get("ad")

    def _aktiflik(self, tid: str, aktif: bool) -> str | None:
        bulunan = {}

        def f(cfg):
            for x in cfg["takip"]:
                if x["id"] == tid:
                    x["aktif"] = aktif
                    bulunan["ad"] = x["ad"]
        config_degistir(f, "Takip durumu değişti")
        self.config_degisti = True
        return bulunan.get("ad")

    def _asin_ekle(self, asin: str, mx: float | None) -> str:
        ad = (self.veri.history.get(asin) or {}).get("baslik", "")[:60] or asin
        try:
            if ad == asin:
                ad = (self.amz.urun_teklifleri(asin).baslik or asin)[:60]
        except Exception:
            pass
        sonuc = {"ad": ad}

        def f(cfg):
            for x in cfg["takip"]:
                if x.get("asin") == asin:
                    x["aktif"] = True
                    if mx:
                        x["max_fiyat"] = mx
                    sonuc["ad"] = x["ad"]
                    return
            cfg["takip"].append(takip_normalize({"ad": ad, "tur": "asin", "asin": asin, "max_fiyat": mx,
                                                 "eklenme": ts()}))
        config_degistir(f, f"Takip eklendi: {asin}")
        self.config_degisti = True
        return sonuc["ad"]

    def _liste(self) -> str:
        cfg = config_yukle()
        if not cfg["takip"]:
            return "📭 Takip listesi boş. /ekle ile ürün ekleyin."
        st = self.veri.status.get("takipler", {})
        satir = []
        for i, t in enumerate(cfg["takip"], 1):
            d = st.get(t["id"], {})
            ikon = "⏸" if not t["aktif"] else ("🟢" if d.get("depo_sayisi") else "⚪️")
            tur = "🔎" if t["tur"] == "arama" else "📦"
            ek = []
            if t.get("max_fiyat"):
                ek.append(f"max {fiyat_str(t['max_fiyat'])}")
            if t.get("min_durum"):
                ek.append(f"≥ {DURUM_ADLARI[t['min_durum']]}")
            if d.get("depo_sayisi"):
                ek.append(f"Depo: {d['depo_sayisi']} adet / {fiyat_str(d.get('depo_en_dusuk'))}")
            satir.append(f"{ikon} <b>{i}.</b> {tur} {html_escape(t['ad'][:60])}" + (f"\n      <i>{' · '.join(ek)}</i>" if ek else ""))
        if cfg["ayarlar"].get("duraklatildi"):
            satir.insert(0, "⏸ <b>Bot şu an duraklatılmış</b> (/devam)\n")
        return "📋 <b>Takip listesi</b>\n\n" + "\n".join(satir)

    def _anlik_kontrol(self, asin: str) -> str:
        try:
            u = self.amz.urun_teklifleri(asin)
        except Exception as e:
            return f"⚠️ Kontrol edilemedi: {html_escape(str(e))}"
        if not u.baslik:
            return "❓ Ürün bulunamadı."
        if not u.depo:
            return (f"📦 {html_escape(u.baslik[:150])}\n\n⚪️ Şu an Amazon Depo teklifi yok."
                    + (f"\n🆕 Sıfırı: {fiyat_str(u.yeni_en_dusuk)}" if u.yeni_en_dusuk else ""))
        sat = [f"📦 {html_escape(u.baslik[:150])}\n", f"🟢 <b>{len(u.depo)} Amazon Depo teklifi:</b>"]
        for t in sorted(u.depo, key=lambda x: x.fiyat or 1e12):
            ind = indirim_yuzde(t, u)
            sat.append(f"• {html_escape(t.durum)} — <b>{fiyat_str(t.fiyat)}</b>" + (f" (%{ind:g} ucuz)" if ind and ind > 0 else ""))
        if u.yeni_en_dusuk:
            sat.append(f"\n🆕 Sıfırı: {fiyat_str(u.yeni_en_dusuk)}")
        sat.append(f'\n<a href="{u.depo[0].aod_link}">Amazon\'da gör</a>')
        return "\n".join(sat)

    def _gecmis(self, asin: str) -> str:
        h = self.veri.history.get(asin)
        if not h or not h.get("p"):
            return "Bu ürün için henüz fiyat geçmişi yok."
        p = h["p"]
        depo = [x[1] for x in p if x[1]]
        sat = [f"📈 <b>{html_escape(h.get('baslik', asin)[:120])}</b>\n"]
        if depo:
            sat.append(f"Depo en düşük: <b>{fiyat_str(min(depo))}</b> · en yüksek: {fiyat_str(max(depo))}")
        from datetime import datetime
        from .util import TZ
        for x in p[-12:]:
            tarih = datetime.fromtimestamp(x[0], TZ).strftime("%d.%m %H:%M")
            sat.append(f"<code>{tarih}</code>  Depo: {fiyat_str(x[1]) if x[1] else '—'} · Sıfır: {fiyat_str(x[2]) if x[2] else '—'}")
        return "\n".join(sat)

    def _durum(self) -> str:
        s = self.veri.status
        cfg = config_yukle()
        bas = s.get("baslangic", 0)
        sure = (ts() - bas) // 60 if bas else 0
        return (
            "🤖 <b>Bot durumu</b>\n\n"
            f"{'⏸ Duraklatıldı' if cfg['ayarlar'].get('duraklatildi') else '▶️ Çalışıyor'}\n"
            f"🕒 Şu an: {simdi().strftime('%d.%m.%Y %H:%M')}\n"
            f"⏱ Bu çalışma: {sure} dk, {s.get('tur', 0)} tur\n"
            f"📋 Takip: {len(cfg['takip'])} ({sum(1 for t in cfg['takip'] if t['aktif'])} aktif)\n"
            f"🌐 Amazon isteği: {s.get('istek', 0)} (engel: {s.get('engel', 0)})\n"
            f"🔔 Toplam bildirim kaydı: {len(self.veri.bildirimler)}"
        )
