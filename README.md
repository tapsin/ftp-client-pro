# 🦉 FTP Client Pro

Profesyonel bir FTP istemcisi - Python ve Tkinter ile geliştirilmiş, modern arayüzü ve güçlü özellikleriyle.

## 🌟 Özellikler

- **Çift Panel Tasarım**: Yerel dosyalar (sol) ve uzak FTP dosyaları (sağ) yan yana yönetimi
- **FTP Bağlantı Yönetimi**: Dropdown menüsünden bağlantı ekle, düzenle, sil ve bağlan
- **Dosya Transfer**: Upload/Download butonları ve drag-drop (alternatif: Ctrl+V clipboard paste)
- **Çakışma Çözümü**: Dosya üzerine yazarken akıllı çakışma dialog'u (boyut ve tarih karşılaştırması)
- **Persistent Storage**: SQLite veritabanında FTP bağlantı bilgilerini sakla
- **System Tray**: Arka planda çalışması için system tray desteği
- **İşlem Günlüğü**: Tüm dosya transferleri ve işlemler loglanır
- **Türkçe Arayüz**: Tüm etiketler ve mesajlar Türkçe
- **Emoji İkonlar**: Modern ve göz alıcı ikon desteği

## 📋 Gereksinimler

- Python 3.8+
- Tkinter (genellikle Python ile birlikte gelir)
- ftplib (Python standart kütüphanesi)
- sqlite3 (Python standart kütüphanesi)
- PIL/Pillow (image handling)
- pystray (system tray support)

## 🚀 Kurulum

> **Yazma izni:** `ftp_client.exe` dosyasını, kullanıcı hesabınızın dosya oluşturup değiştirebildiği bir klasöre koyun. Uygulama bağlantı veritabanını bu klasörde tutar ve otomatik güncelleme sırasında EXE ile simge dosyalarını burada yeniler.

### PyInstaller ile Standalone EXE Oluştur

```bash
# Gerekli kütüphaneleri yükle
pip install pillow pystray

# PyInstaller ile executable oluştur
pyinstaller --onefile --windowed --icon=icon.ico --add-data="icon.ico:." ftp_client.py
```

Executable şurada bulunur: `dist/ftp_client.exe`

### Kaynak Kodundan Çalıştır

```bash
# Gerekli kütüphaneleri yükle
pip install pillow pystray

# Programı çalıştır
python ftp_client.py
```

## 🎮 Kullanım

1. **Bağlantı Ekle**: "Yeni Bağlantı" tuşuna tıkla ve FTP sunucusu bilgilerini gir
2. **Bağlan**: Dropdown'dan bağlantı seç ve "Bağlan" tuşuna tıkla
3. **Dosya Transfer**:
   - Upload: Dosya seç ve "Upload" tuşuna tıkla
   - Download: Uzak dosya seç ve "Download" tuşuna tıkla
   - Clipboard Paste: Dosya kopyala (Ctrl+C) ve FTP programında Ctrl+V bas
4. **Çakışma Çöz**: Dosya varsa, çakışma dialog'unda hangi dosyaların değiştirilmesini istersen seç
5. **Logları Görüntüle**: Altta bulunan log panelinde tüm işlemleri takip et

## 📂 Proje Yapısı

```
FTP_Program/
├── ftp_client.py              # Ana uygulama dosyası
├── icon.ico                   # Pencere ikonu
├── ilrehberim-icon250x250.png # Logo
├── ftp_connections.db         # SQLite bağlantı veritabanı (otomatik oluşturulur)
└── dist/
    └── ftp_client.exe         # Standalone executable
```

## 🔐 Güvenlik

- Parolalar SQLite veritabanında saklanır (yerel kullanım için)
- Hiçbir veriler uzak sunuculara gönderilmez
- Bağlantı bilgileri nur yerel olarak depolanır

## 📝 Lisans

MIT License - Bkz. LICENSE dosyası

## 👥 Katkıda Bulun

Pull request'ler ve issue'lar hoş karşılanır. Büyük değişiklikler için önce issue açıp değişikliği tartışmayı tercih edin.

## 📧 İletişim

Sorular veya öneriler için: sercantapsin@gmail.com

---

**Yapı ve Destek**:
- 🇹🇷 Türkçe arayüz ve dokümantasyon
- 💻 Windows, macOS ve Linux uyumluluğu
- 🔄 Düzenli güncellemeler ve iyileştirmeler

**Teşekkürler**! Projeyi kullanarak bize destek ver ⭐

---

## 💝 Destekle / Donate

Eğer bu proje sana yararlı olduysa, lütfen destekle:

### Cryptocurrency
| Blockchain | Adres |
|-----------|-------|
| **USDT (Tron/TRC20)** | `TYCK6ZyMS6UDt787foPH2QwFuvkdqMw1Jv` |

### Diğer Yöntemler
- **[NOWPayments Donation](https://nowpayments.io/donation/tapsin)** - Çeşitli kripto ve fiat seçenekleri
- **[GitHub Sponsors](https://github.com/sponsors/tapsin)** - GitHub üzerinden aylık destek
- **[Ko-fi](https://ko-fi.com/tapsin)** - Tek seferlik veya aylık bağış
- ⭐ **GitHub'da yıldız ver** - Tamamen ücretsiz ama çok yardımcı!

Tüm bağışlar projenin geliştirilmesi ve sürdürülmesine katkı sağlar. Teşekkürler! 🙏

---

Made with ❤️ by Sercan Tapşin
