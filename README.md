# 🛒 Amazon Depo Bot

**amazon.com.tr** üzerinde **"Amazon Depo"** satıcısından (ikinci el / yenilenmiş) istediğiniz
bir ürün listelendiğinde **Telegram** üzerinden anında bildirim gönderen bot.
Tamamen **GitHub Actions** üzerinde çalışır, sunucu gerekmez.

## ✨ Özellikler
- 🎯 **ASIN takibi**: Belirli bir ürüne Amazon Depo teklifi gelince haber verir.
- 🔎 **Kelime araması**: Amazon Depo içinde arama yapar (ör. "playstation 5").
- 💰 **Maksimum fiyat** filtresi, **içermeli / içermemeli** kelime filtreleri.
- 📉 Bilinen bir Depo teklifinin **fiyatı düşerse** de bildirir.
- 🔁 Yaklaşık **her 60 saniyede** bir kontrol, 7/24 kesintisiz çalışma.
- 🧠 Daha önce bildirilen teklifleri `state.json` içinde hatırlar, aynı bildirimi iki kez atmaz.

## 🚀 Kurulum (5 dakika)

### 1) Telegram botu oluşturun
1. Telegram'da **@BotFather**'a yazın → `/newbot` → isim verin.
2. Verdiği **token**'ı kopyalayın (ör. `123456:ABC-DEF...`).
3. Oluşturduğunuz bota Telegram'dan bir mesaj atın (ör. "merhaba").
4. Tarayıcıda şu adresi açın: `https://api.telegram.org/bot<TOKEN>/getUpdates`
   Çıkan yanıttaki `"chat":{"id": 123456789 ...}` sayısı sizin **chat ID**'nizdir.

### 2) GitHub Secrets ekleyin
Repo → **Settings → Secrets and variables → Actions → New repository secret**
| Ad | Değer |
|---|---|
| `TELEGRAM_BOT_TOKEN` | BotFather'dan aldığınız token |
| `TELEGRAM_CHAT_ID` | Chat ID (birden fazla kişi için virgülle ayırın) |

### 3) Takip listenizi yazın
`config.yaml` dosyasını GitHub üzerinden düzenleyin:
```yaml
takip:
  - ad: "iPhone 18 Pro Max"
    asin: B0HJ9ZP2TT        # ürün linkindeki /dp/XXXXXXXXXX kısmı
    max_fiyat: 140000

  - ad: "PlayStation 5"
    arama: "playstation 5 konsol"
    icermeli: ["playstation 5"]
    icermemeli: ["kılıf"]
    max_fiyat: 25000
```
> Bot çalışırken `config.yaml`'ı değiştirirseniz bir sonraki turda (≈1 dk) otomatik olarak yeni hâlini kullanır.

### 4) Çalıştırın
Repo → **Actions** sekmesi → (istenirse "I understand… enable" deyin) → **Amazon Depo Bot** →
**Run workflow**. Sonra her saat başı otomatik tetiklenir; bir çalışma ~5,75 saat sürer ve
biter bitmez kuyruktaki yenisi başlar.

## ⚠️ Önemli notlar
- **Repo PUBLIC olmalı.** Public repolarda GitHub Actions dakikaları ücretsiz ve sınırsızdır.
  Private repoda aylık 2.000 dakika sınırı birkaç günde biter.
  (Token ve chat ID *Secrets* içinde olduğu için public repoda görünmez.)
- GitHub, 60 gün hiçbir commit olmayan repolarda zamanlanmış görevleri durdurur. Bot yeni teklif
  bulduğunda `state.json` commit'lediği için genelde sorun olmaz; durursa Actions'tan tekrar
  **Enable** demeniz yeterli.
- Amazon zaman zaman otomatik isteklere geçici olarak `503` / doğrulama sayfası döndürebilir.
  Bot bu durumda bekleyip tekrar dener ve sonraki turda devam eder. Çok sık oluyorsa
  `kontrol_araligi_sn` değerini artırın (ör. 120).
- En güvenilir yöntem **ASIN takibidir**. `arama` modu her turda sınırlı sayıda ürünü inceler.

## 💻 Bilgisayarda çalıştırma
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="..." TELEGRAM_CHAT_ID="..."
python bot.py --test-telegram   # test mesajı
python bot.py                   # tek tur
python bot.py --sure 600        # 600 dakika boyunca döngü
```
