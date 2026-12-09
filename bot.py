#!/usr/bin/env python3
"""
Amazon Depo Takip Botu
======================
amazon.com.tr üzerinde "Amazon Depo" satıcısından istediğiniz ürün listelendiğinde
Telegram'dan anında bildirim gönderir. Telegram komutlarıyla ve web panelinden yönetilir.

  python bot.py                  # tek tur kontrol
  python bot.py --sure 345       # 345 dakika döngüde çalış (GitHub Actions)
  python bot.py --test-telegram  # Telegram test mesajı
"""
from __future__ import annotations

import argparse
import os
import random
import signal
import sys
import time

from depobot.amazon import Amazon
from depobot.checker import Kontrolcu
from depobot.commands import KomutIsleyici
from depobot.store import Veri, config_cek, config_yukle
from depobot.telegram import Telegram
from depobot.util import log, ts

PUSH_ARALIGI = 300  # data dalını en sık 5 dk'da bir güncelle


def main() -> int:
    ap = argparse.ArgumentParser(description="Amazon Depo -> Telegram bildirim botu")
    ap.add_argument("--sure", type=float, default=0, help="Döngüde kaç dakika çalışsın (0 = tek tur)")
    ap.add_argument("--test-telegram", action="store_true")
    args = ap.parse_args()

    # GitHub Actions iptal edince (SIGTERM) verileri kaydedip düzgün çık
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))

    tg = Telegram()
    if args.test_telegram:
        cfg = config_yukle()
        ok = tg.test(
            "✅ <b>Amazon Depo Bot bağlantı testi başarılı!</b>\n"
            f"📋 {len(cfg['takip'])} ürün takip listesinde.\nKomutlar için /yardim yazın."
        )
        return 0 if ok else 1

    veri = Veri()
    amz = Amazon()
    kontrol = Kontrolcu(amz, tg, veri)
    komut = KomutIsleyici(tg, amz, veri)
    tg.komutlari_kaydet()

    st = veri.status
    st.update(baslangic=ts(), tur=0, istek=0, engel=0, durum="calisiyor",
              run_id=os.environ.get("GITHUB_RUN_ID", ""), bitis_plan=ts() + int(args.sure * 60))
    bitis = time.time() + args.sure * 60
    son_tur = 0.0

    try:
        while True:
            config_cek()
            cfg = config_yukle()
            ayarlar = cfg["ayarlar"]
            aralik = max(20.0, float(ayarlar.get("kontrol_araligi_sn", 60)))

            if not ayarlar.get("duraklatildi"):
                st["tur"] = st.get("tur", 0) + 1
                log(f"===== Tur {st['tur']} =====")
                ilk = not veri.state.get("ilk_kurulum_bitti")
                kontrol.sessiz_mod = ilk and not ayarlar.get("ilk_calistirmada_mevcutlari_bildir", True)
                if kontrol.tur(cfg):
                    veri.kaydet(push=True)  # yeniden başlarsa aynı bildirimi tekrar atmasın
                veri.state["ilk_kurulum_bitti"] = True
                kontrol.sessiz_mod = False
                kontrol.gunluk_ozet(cfg)
                st["durum"] = "calisiyor"
            else:
                log("Bot duraklatılmış; sadece Telegram komutları dinleniyor.")
                st["durum"] = "duraklatildi"
            son_tur = time.time()

            st.update(son_kontrol=ts(), istek=amz.istek_sayisi, engel=amz.engel_sayisi,
                      sonraki_kontrol=ts() + int(aralik))
            veri.kaydet(push=ts() - veri.son_push >= PUSH_ARALIGI)

            if args.sure <= 0 or time.time() + aralik > bitis:
                break

            # Bekleme süresince Telegram komutlarını anında yanıtla (long polling)
            hedef = son_tur + aralik * random.uniform(0.85, 1.15)
            while (kalan := hedef - time.time()) > 1:
                gun = tg.guncellemeler(veri.state.get("tg_offset", 0), int(min(kalan, 50)))
                if gun:
                    komut.isle(gun)
                    veri.kaydet(push=False)
                    if komut.config_degisti:  # yeni ürün eklendiyse hemen kontrol et
                        komut.config_degisti = False
                        break
    except KeyboardInterrupt:
        pass
    finally:
        st.update(durum="durdu", bitis=ts())
        veri.kaydet(push=True)
        log("Bitti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
