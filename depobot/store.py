"""Ayarlar (config.json, main dalı) ve bot verileri (data dalı) yönetimi.

- config.json  -> main dalında. Web arayüzü ve Telegram komutları burayı düzenler.
- _data/       -> 'data' dalının çalışma kopyası. state/history/status/bildirimler.
  'data' dalı tek commit olarak tutulur (amend + force push), böylece repo şişmez.
"""
from __future__ import annotations

import copy
import json
import os
import subprocess
from pathlib import Path

from .util import log, ts, yeni_id

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.json"
DATA_DIR = ROOT / "_data"
DATA_BRANCH = "data"
IN_ACTIONS = os.environ.get("GITHUB_ACTIONS") == "true"

VARSAYILAN_AYARLAR = {
    "kontrol_araligi_sn": 60,
    "istekler_arasi_bekleme_sn": [2, 5],
    "duraklatildi": False,
    "urun_basina_tek_bildirim": True,
    "tek_bildirim_sifirlama_gun": 0,
    "fiyat_dususunde_bildir": True,
    "min_fiyat_dususu_yuzde": 1,
    "tukendiginde_bildir": False,
    "ilk_calistirmada_mevcutlari_bildir": True,
    "resimli_bildirim": True,
    "arama_detay_limiti": 8,
    "arama_tekrar_kontrol_dk": 15,
    "sessiz_saatler": {"aktif": False, "baslangic": "00:00", "bitis": "08:00"},
    "gunluk_ozet": {"aktif": True, "saat": "09:00"},
    "hata_bildirimi": True,
}

VARSAYILAN_TAKIP = {
    "id": "",
    "ad": "",
    "tur": "asin",          # asin | arama
    "asin": "",
    "arama": "",
    "max_fiyat": None,
    "min_indirim_yuzde": None,
    "min_durum": 0,         # 0=hepsi, 1=Kabul Edilebilir, 2=İyi, 3=Çok İyi, 4=Yeni Gibi
    "icermeli": [],
    "icermemeli": [],
    "aktif": True,
    "eklenme": 0,
}


def git(*args: str, cwd: Path = ROOT, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=check, timeout=120)


# --------------------------------------------------------------------------- #
# config.json
# --------------------------------------------------------------------------- #
def takip_normalize(t: dict) -> dict:
    n = copy.deepcopy(VARSAYILAN_TAKIP)
    n.update({k: v for k, v in t.items() if v is not None or k in ("max_fiyat", "min_indirim_yuzde")})
    if not n["id"]:
        n["id"] = yeni_id()
    if n.get("asin") and not n.get("arama"):
        n["tur"] = "asin"
    elif n.get("arama") and not n.get("asin"):
        n["tur"] = "arama"
    n["asin"] = (n.get("asin") or "").strip().upper()
    n["min_durum"] = int(n.get("min_durum") or 0)
    if not n["ad"]:
        n["ad"] = n["asin"] or n["arama"]
    return n


def config_yukle() -> dict:
    try:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        cfg = {}
    ayarlar = copy.deepcopy(VARSAYILAN_AYARLAR)
    for k, v in (cfg.get("ayarlar") or {}).items():
        if isinstance(v, dict) and isinstance(ayarlar.get(k), dict):
            ayarlar[k].update(v)
        else:
            ayarlar[k] = v
    return {"ayarlar": ayarlar, "takip": [takip_normalize(t) for t in cfg.get("takip") or []]}


def config_degistir(fn, mesaj: str) -> dict:
    """En güncel config'i çeker, fn(cfg) ile değiştirir ve kaydeder."""
    config_cek()
    cfg = config_yukle()
    fn(cfg)
    CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if IN_ACTIONS:
        try:
            git_kimlik(ROOT)
            git("add", "config.json")
            if git("diff", "--cached", "--quiet", check=False).returncode:
                git("commit", "-m", f"{mesaj} [bot]")
                for _ in range(3):
                    if git("push", "-q", check=False).returncode == 0:
                        break
                    git("pull", "--rebase", "-q", check=False)
                else:
                    log("  ! config.json push edilemedi")
        except subprocess.CalledProcessError as e:
            log(f"  ! config.json kaydedilemedi: {e.stderr}")
    return cfg


def config_cek() -> None:
    """Web arayüzünden yapılan değişiklikleri almak için main dalını günceller."""
    if IN_ACTIONS:
        git("pull", "--rebase", "--autostash", "-q", check=False)


def git_kimlik(cwd: Path) -> None:
    git("config", "user.name", "amazon-depo-bot", cwd=cwd)
    git("config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com", cwd=cwd)


# --------------------------------------------------------------------------- #
# data dalı
# --------------------------------------------------------------------------- #
class Veri:
    DOSYALAR = {
        "state": {"teklifler": {}, "arama_asinleri": {}, "tg_offset": 0, "son_ozet": "", "ilk_kurulum_bitti": False},
        "history": {},
        "status": {},
        "bildirimler": [],
    }

    def __init__(self) -> None:
        self._hazirla()
        self.d: dict = {}
        for ad, vars_ in self.DOSYALAR.items():
            p = DATA_DIR / f"{ad}.json"
            try:
                self.d[ad] = json.loads(p.read_text(encoding="utf-8"))
            except (FileNotFoundError, json.JSONDecodeError):
                self.d[ad] = copy.deepcopy(vars_)
            if isinstance(vars_, dict):
                for k, v in vars_.items():
                    self.d[ad].setdefault(k, copy.deepcopy(v))
        self.son_push = 0

    @property
    def state(self) -> dict:
        return self.d["state"]

    @property
    def history(self) -> dict:
        return self.d["history"]

    @property
    def status(self) -> dict:
        return self.d["status"]

    @property
    def bildirimler(self) -> list:
        return self.d["bildirimler"]

    def _hazirla(self) -> None:
        if not IN_ACTIONS:
            DATA_DIR.mkdir(exist_ok=True)
            return
        if (DATA_DIR / ".git").exists():
            return
        if git("fetch", "--depth", "1", "origin", DATA_BRANCH, check=False).returncode == 0:
            git("worktree", "add", "-f", "-B", DATA_BRANCH, str(DATA_DIR), "FETCH_HEAD")
        else:
            log("data dalı yok, oluşturuluyor")
            git("worktree", "add", "-f", "--detach", str(DATA_DIR), "HEAD")
            git("checkout", "--orphan", DATA_BRANCH, cwd=DATA_DIR)
            git("rm", "-rfq", ".", cwd=DATA_DIR, check=False)
            (DATA_DIR / "README.md").write_text(
                "Bu dal Amazon Depo Bot'un otomatik verilerini tutar. Elle düzenlemeyin.\n", encoding="utf-8"
            )
        git_kimlik(DATA_DIR)

    def kaydet(self, push: bool = False) -> None:
        for ad, veri in self.d.items():
            (DATA_DIR / f"{ad}.json").write_text(
                json.dumps(veri, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
            )
        if push:
            self.push()

    def push(self) -> None:
        if not IN_ACTIONS:
            return
        try:
            git("add", "-A", cwd=DATA_DIR)
            if git("rev-parse", "--verify", "-q", "HEAD", cwd=DATA_DIR, check=False).returncode == 0:
                git("commit", "--amend", "-q", "-m", "bot verileri", cwd=DATA_DIR)
            else:
                git("commit", "-q", "-m", "bot verileri", cwd=DATA_DIR)
            git("push", "-f", "-q", "origin", f"HEAD:{DATA_BRANCH}", cwd=DATA_DIR)
            self.son_push = ts()
        except subprocess.CalledProcessError as e:
            log(f"  ! data dalı push edilemedi: {e.stderr}")
