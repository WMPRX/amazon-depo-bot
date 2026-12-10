# 📦 Amazon Depo Bot

**amazon.com.tr**'de **Amazon Depo** satıcısından (ikinci el / yenilenmiş) istediğiniz ürün
listelendiğinde **Telegram**'dan anında bildirim gönderen bot.
Tamamen **GitHub** üzerinde çalışır: bot **GitHub Actions**'ta, yönetim paneli **GitHub Pages**'te. Sunucu gerekmez.

## ✨ Özellikler

**Takip**
- 📦 **Belirli ürün takibi:** Ürün linkini verin, Amazon Depo teklifi çıktığı an haber alın.
- 🔎 **Kelime takibi:** Amazon Depo içinde arama yapar (ör. "playstation 5"), istenen/istenmeyen kelime filtreleri.
- 💰 **Filtreler:** maksimum fiyat, sıfırına göre en az indirim oranı, en düşük kabul edilen durum
  (*Kabul Edilebilir → İyi → Çok İyi → Yeni Gibi*).
- 🔁 ~60 saniyede bir kontrol, 7/24 kesintisiz çalışma.

**Bildirimler**
- 🖼 Ürün fotoğraflı bildirim: durum, Depo notu ("ambalaj hasarlı" vb.), fiyat, sıfır fiyatı ve **% indirim**.
- 🔕 **Aynı ürün için tek bildirim** (varsayılan açık): bir ürün bir kez bildirilir; istenirse X gün sonra tekrar.
- 📉 **Fiyat düşüşü** bildirimi (en az % düşüş oranı ayarlanabilir), isteğe bağlı **satıldı** bildirimi.
- 🔘 Bildirim altında butonlar: *Amazon'da aç*, *Takibi bırak*, *Duraklat*, *Bu ürünü ayrıca takip et*.
- 🌙 **Sessiz saatler** (gece bildirimleri titreşimsiz), ☀️ **günlük özet**, ⚠️ uzun süreli hata uyarısı.

**Yönetim**
- 🖥 **Web paneli:** takip ekle/düzenle/sil, aç/kapat, fiyat geçmişi grafikleri, bildirim geçmişi,
  ayarlar, botu başlat/yeniden başlat/durdur/duraklat, Telegram testi. Mobil uyumlu, koyu tema.
- 💬 **Telegram komutları:** botu telefondan yönetin (aşağıda).

## 🚀 Kurulum

### 1) Telegram botu
1. Telegram'da **@BotFather** → `/newbot` → isim verin → **token**'ı kopyalayın.
2. Botunuza bir mesaj atın, sonra tarayıcıda `https://api.telegram.org/bot<TOKEN>/getUpdates` açın.
   `"chat":{"id": 123456789}` sayısı **chat ID**'nizdir.
   *(Alternatif: Bot çalışırken yetkisiz bir sohbetten yazarsanız bot size o sohbetin ID'sini söyler.)*

### 2) GitHub Secrets
Repo → **Settings → Secrets and variables → Actions → New repository secret**

| Ad | Değer |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather'dan aldığınız token |
| `TELEGRAM_CHAT_ID` | Chat ID (birden fazla kişi/grup için virgülle ayırın) |

### 3) Web panelini açın (GitHub Pages)
1. Repo → **Settings → Pages** → *Source: Deploy from a branch* → **main** / **/docs** → Save.
2. Birkaç dakika sonra panel `https://<kullanıcı-adınız>.github.io/Amazon-depo-bot/` adresinde açılır.
3. Panel bir **erişim anahtarı** ister (yalnızca sizin tarayıcınızda saklanır):
   - <https://github.com/settings/personal-access-tokens/new> → *Only select repositories* → **Amazon-depo-bot**
   - *Permissions*: **Contents: Read and write**, **Actions: Read and write** → *Generate token*

> Paneli kurmadan önce görmek isterseniz adresin sonuna `?demo` ekleyin.

### 4) Botu başlatın
Panelde **Başlat**'a basın (veya repo → **Actions → Amazon Depo Bot → Run workflow**).
Bot her saat otomatik tetiklenir; bir çalışma ~5,75 saat sürer ve biter bitmez kuyruktaki yenisi başlar.

## 💬 Telegram komutları

| Komut | Açıklama |
|---|---|
| `/liste` | Takip listesi ve anlık Depo durumu |
| `/ekle <link> [max fiyat]` | Ürün takibe ekle — linki doğrudan göndermek de yeterli |
| `/ara <kelime> [\| max fiyat]` | Kelime takibi ekle (ör. `/ara playstation 5 \| 25000`) |
| `/sil <no>` | Takibi sil |
| `/fiyat <no> <tutar>` | Maksimum fiyatı değiştir (`0` = sınırsız) |
| `/kontrol <link veya no>` | Bir ürünün Depo tekliflerini hemen kontrol et |
| `/gecmis <no>` | Fiyat geçmişi |
| `/sifirla <no>` | "Tek bildirim" açıkken ürünün tekrar bildirilmesine izin ver |
| `/durum` | Botun durumu |
| `/durdur` · `/devam` | Kontrolleri duraklat / sürdür |

Komutlara yalnızca `TELEGRAM_CHAT_ID` içindeki sohbetler erişebilir.

## 🧠 Nasıl çalışır?

```
config.json (main dalı)  ◄── Web paneli & Telegram komutları düzenler
        │  (bot her turda git pull ile günceller)
        ▼
bot.py (GitHub Actions) ──► amazon.com.tr "Tüm teklifler" ──► Telegram bildirimi
        │
        ▼
data dalı: state.json · history.json · status.json · bildirimler.json  ──► Web paneli okur
```
- `data` dalı tek bir commit olarak tutulur (üzerine yazılır), repo şişmez.
- Bot beklerken Telegram'ı dinler; komutlar birkaç saniye içinde yanıtlanır.

| Dosya | Görev |
|---|---|
| `bot.py` | Ana döngü |
| `depobot/amazon.py` | Amazon teklif ve arama okuyucu |
| `depobot/checker.py` | Filtreler, bildirim kararları, fiyat geçmişi, günlük özet |
| `depobot/commands.py` | Telegram komutları ve butonlar |
| `depobot/store.py` | config.json ve data dalı yönetimi |
| `docs/` | Web paneli |

## ⚠️ Önemli notlar
- **Repo PUBLIC olmalı.** Public repolarda Actions dakikaları ücretsiz ve sınırsızdır; private repoda
  aylık 2.000 dakika birkaç günde biter. Token ve chat ID *Secrets*'ta olduğu için görünmez.
  (Takip listeniz ve fiyat geçmişi ise herkese açık olur.)
- **Durdur** çalışan botu keser ama saatlik zamanlayıcı en geç 1 saatte yeniden başlatır.
  Kalıcı susturmak için **Duraklat** kullanın (Telegram komutları çalışmaya devam eder).
- Amazon zaman zaman otomatik isteklere geçici `503` döndürebilir; bot bekleyip tekrar dener.
  Sık oluyorsa kontrol aralığını artırın (ör. 120 sn).
- GitHub, 60 gün etkinlik olmayan repolarda zamanlanmış görevleri durdurabilir; durursa
  Actions sekmesinden yeniden **Enable** deyin.

## 💻 Bilgisayarda çalıştırma
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..." TELEGRAM_CHAT_ID="..."
python bot.py --test-telegram   # test mesajı
python bot.py --sure 600        # 600 dakika çalış
```
Paneli yerelde denemek için: `python -m http.server -d docs` → <http://localhost:8000/?demo>
