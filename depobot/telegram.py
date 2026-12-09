"""Telegram Bot API istemcisi (mesaj, fotoğraf, butonlar, komut dinleme)."""
from __future__ import annotations

import json
import os
import time

import requests

from .util import log

KOMUTLAR = [
    ("liste", "Takip listesini göster"),
    ("ekle", "Ürün ekle: /ekle <link veya ASIN> [max fiyat]"),
    ("ara", "Kelime takibi ekle: /ara <kelime> [| max fiyat]"),
    ("sil", "Takibi sil: /sil <no>"),
    ("fiyat", "Max fiyat ayarla: /fiyat <no> <tutar>"),
    ("kontrol", "Bir ürünü hemen kontrol et: /kontrol <link veya ASIN>"),
    ("gecmis", "Fiyat geçmişi: /gecmis <no>"),
    ("durum", "Botun durumu"),
    ("durdur", "Bildirimleri duraklat"),
    ("devam", "Bildirimleri sürdür"),
    ("yardim", "Yardım"),
]


class Telegram:
    def __init__(self) -> None:
        self.token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        self.chat_ids = [c.strip() for c in os.environ.get("TELEGRAM_CHAT_ID", "").split(",") if c.strip()]
        self.aktif = bool(self.token and self.chat_ids)
        if not self.aktif:
            log("UYARI: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID yok; mesajlar sadece loga yazılacak.")

    def _api(self, metod: str, http_timeout: float = 20, **data) -> dict | None:
        if not self.token:
            return None
        for deneme in range(3):
            try:
                r = requests.post(f"https://api.telegram.org/bot{self.token}/{metod}", data=data, timeout=http_timeout)
                j = r.json()
                if j.get("ok"):
                    return j.get("result")
                if r.status_code == 429:
                    time.sleep(int(j.get("parameters", {}).get("retry_after", 5)))
                    continue
                log(f"  ! Telegram {metod}: {r.status_code} {str(j.get('description'))[:150]}")
                return None
            except (requests.RequestException, ValueError) as e:
                log(f"  ! Telegram bağlantı hatası ({metod}): {str(e).replace(self.token, '***')[:200]}")
                time.sleep(2 + deneme * 3)
        return None

    # ------------------------------------------------------------------ #
    def gonder(self, metin: str, chat_id: str | None = None, butonlar: list | None = None,
               resim: str | None = None, sessiz: bool = False) -> None:
        hedefler = [chat_id] if chat_id else self.chat_ids
        if not self.aktif:
            log("TELEGRAM (simülasyon):\n" + metin + (f"\n[butonlar: {butonlar}]" if butonlar else ""))
            return
        ortak = {"parse_mode": "HTML", "disable_notification": "true" if sessiz else "false"}
        if butonlar:
            ortak["reply_markup"] = json.dumps({"inline_keyboard": butonlar})
        for cid in hedefler:
            if resim and len(metin) <= 1024:
                if self._api("sendPhoto", chat_id=cid, photo=resim, caption=metin, **ortak):
                    continue
            self._api("sendMessage", chat_id=cid, text=metin[:4096], disable_web_page_preview="true", **ortak)

    def cevapla_callback(self, cb_id: str, metin: str) -> None:
        self._api("answerCallbackQuery", callback_query_id=cb_id, text=metin[:190])

    def guncellemeler(self, offset: int, timeout: int) -> list[dict]:
        """Long polling: komut gelene kadar en fazla `timeout` saniye bekler."""
        if not self.token:
            time.sleep(max(timeout, 0))
            return []
        r = self._api(
            "getUpdates", http_timeout=timeout + 15, offset=offset, timeout=max(int(timeout), 0),
            allowed_updates=json.dumps(["message", "callback_query"]),
        )
        if r is None:
            time.sleep(min(timeout, 5))
        return r or []

    def komutlari_kaydet(self) -> None:
        if self.token:
            self._api("setMyCommands", commands=json.dumps([{"command": k, "description": d} for k, d in KOMUTLAR]))

    def yetkili(self, chat_id) -> bool:
        return str(chat_id) in self.chat_ids
