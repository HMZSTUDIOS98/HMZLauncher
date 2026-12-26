<p align="center">
  <img src="hmzlauncher/assets/logo.png" alt="HMZLauncher Logo" width="128" />
</p>

<h1 align="center">HMZLauncher</h1>

<p align="center">
  <strong>HMZSTUDIOS</strong> tarafından geliştirilen, klasik <em>Legacy Launcher</em> ruhunu modern arayüz, güçlü mod yönetimi ve yüksek güvenlikle birleştiren açık kaynaklı Minecraft: Java Edition başlatıcısı.
  <br />
  <br />
  <a href="https://hmzstudios98.github.io/HMZLauncher/">Web Sitesi</a> ·
  <a href="https://github.com/HMZSTUDIOS98/HMZLauncher/releases">İndir (Releases)</a> ·
  <a href="https://github.com/HMZSTUDIOS98/HMZLauncher/issues">Hata Bildir</a>
</p>

---

## HMZLauncher Nedir?

**HMZLauncher**, sade ve hızlı klasik başlatıcı deneyimini seven Minecraft oyuncuları için sıfırdan tasarlanmış bir masaüstü başlatıcıdır. Gereksiz reklamlar, karmaşık menüler veya hantal ekranlar olmadan; açtığın anda kurulu sürümlerine, hesaplarına, resmi Minecraft haberlerine ve tüm sürümlerin değişiklik notlarına tek pencereden ulaşmanı sağlar.

Buğulu Minecraft panoraması üzerine kurulu duman-gri (smoked-glass) paneli, HMZ mor vurguları, taşınabilir klasör yapısı ve Windows DPAPI şifreli oturum yönetimiyle hem günlük oyuncular hem de modlu oynayanlar için temiz ve güvenilir bir ortam sunar.

---

## Öne Çıkan Özellikler

### Arayüz & Deneyim
- **Otantik Legacy Launcher Düzeni:** Sol tarafta canlı merkez (`Kurulu Sürümler`, `Minecraft Haberleri`, `Sürüm Notları`), sağ tarafta dikey kontrol ve hesap paneli.
- **Panel İçi Hesap Geçişi:** Ayrı açılır pencereler yerine doğrudan sağ panel içinde `← Hesap ekle` akışı.
- **Özelleştirilebilir Arka Plan:** Legacy bulanık panorama, koyu obsidyen veya kendi seçtiğin özel görsel.

### Sürüm & Mod Yönetimi
- **990+ Minecraft Sürümü:** `Vanilla (Release)`, `Snapshot`, `Old Beta`, `Old Alpha` ve entegre `OptiFine` sürümleri filtreli ve aranabilir listede.
- **Sadece Kurulu Sürümlerle Temiz Seçim:** Ana ekrandaki sürüm seçicide yalnızca indirdiğin sürümler görünür; yeni sürüm eklemek için tek tıkla **Sürüm İndir & Mod Yöneticisi** açılır.
- **Tek Tıkla Mod Yükleyiciler:** `OptiFine`, `Fabric`, `Forge`, `NeoForge` ve `Quilt` kurulumu + doğrudan `mods` klasörüne erişim.
- **Akıllı Modlu Sürüm Güncelleme:** Kurulu bir modlu sürümün yeni sürümünü önce güvenle kurar, ardından eski sürümü otomatik olarak temizler.

### Hesap & Güvenlik
- **Ely.by Kostüm Sistemi:** Resmi OAuth2 + PKCE tarayıcı girişi ve otomatik `authlib-injector` ile skin/pelerin desteği.
- **Microsoft Hesabı:** Resmi OAuth2 + PKCE tarayıcı girişi ile orijinal Minecraft: Java Edition oturumu.
- **Bedava (Şifresiz) Hesap:** Standart Offline UUIDv3 ile çevrimdışı yerel profil desteği.
- **Güvenli Oturum Saklama:** Hesap belirteçleri Windows DPAPI ile şifrelenerek saklanır; indirilen bileşenler ve güncellemeler SHA-256 doğrulamasından geçer.

### Haberler, Sürüm Notları & Geliştirici Araçları
- **Resmi Minecraft Haberleri:** `minecraft.net` duyuruları doğrudan başlatıcı içinde.
- **Tüm Sürümler İçin Sürüm Notları:** En güncel sürümlerden en eski Alpha/Beta ve 1 Nisan sürümlerine kadar tam değişiklik notları.
- **Detaylı Ayarlar & Canlı Konsol:** RAM (bellek) ayarı, otomatik Java algılama, çözünürlük/tam ekran, özel JVM argümanları, otomatik güncelleme denetimi ve zaman damgalı **Geliştirici Konsolu**.
- **Temiz Klasör Yapısı:** Minecraft dosyalarını başlatıcının kurulu olduğu klasör altında (`minecraft/`) düzenli şekilde tutar.

---

## Ekran Görüntüleri

<p align="center">
  <img src="docs/screenshots/main.jpg" alt="HMZLauncher Ana Ekran" width="100%" />
  <br />
  <sub>Ana Ekran</sub>
</p>

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/accounts.jpg" alt="Hesap Ekleme" width="100%" /><br />
      <sub>Hesap Ekleme (Ely.by, Microsoft, Bedava)</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/versions.jpg" alt="Sürüm İndir ve Mod Yöneticisi" width="100%" /><br />
      <sub>Sürüm İndir &amp; Mod Yöneticisi</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/news.jpg" alt="Minecraft Haberleri" width="100%" /><br />
      <sub>Minecraft Haberleri</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/patch-notes.jpg" alt="Sürüm Notları" width="100%" /><br />
      <sub>Sürüm Notları</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/settings.jpg" alt="Ayarlar" width="100%" /><br />
      <sub>Minecraft &amp; Başlatıcı Ayarları</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/console.jpg" alt="Geliştirici Konsolu" width="100%" /><br />
      <sub>Geliştirici Konsolu</sub>
    </td>
  </tr>
</table>

## Çalıştırma (Python 3.11+)

```powershell
pip install -r requirements.txt
python main.py
```

---

<p align="center">
  <sub>Resmi bir Minecraft ürünü değildir. Mojang AB veya Microsoft tarafından onaylanmamıştır ve bağlantılı değildir.</sub>
</p>
