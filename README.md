<p align="center">
  <img src="hmzlauncher/assets/logo.png" alt="HMZLauncher Logo" width="128" />
</p>

<h1 align="center">HMZLauncher</h1>

<p align="center">
  <strong>HMZSTUDIOS</strong> tarafından geliştirilen, Legacy Launcher tarzı modern Minecraft başlatıcısı.
  <br />
  <a href="https://hmzstudios98.github.io/HMZLauncher/">Web Sitesi</a> ·
  <a href="https://github.com/HMZSTUDIOS98/HMZLauncher/releases">Sürümler</a>
</p>

---

## Özellikler

- **Otantik Legacy Launcher Arayüzü:** Buğulu Minecraft panoraması üzerinde sağ dikey duman-gri kontrol/giriş paneli, panel içi `← Hesap ekle` geçişleri ve özelleştirilebilir arka plan.
- **Tüm Minecraft Sürümleri:** `Vanilla (Release)`, `Snapshot`, `Old Beta`, `Old Alpha` ve entegre `OptiFine` sürümleri tek yerden yönetilir.
- **Mod Yükleyiciler ve Güncelleme:** `OptiFine`, `Fabric`, `Forge`, `NeoForge` ve `Quilt` kurulumu, modlu sürüm güncelleme (yenisini kurup eskisini otomatik kaldırma) ve tek tıkla `mods` klasörü erişimi.
- **Esnek Hesap Yönetimi:**
  - **Ely.by kostüm sistemi** (resmi OAuth2 + PKCE tarayıcı girişi ve otomatik `authlib-injector` kostüm desteği)
  - **Microsoft** (OAuth2 + PKCE tarayıcı girişi)
  - **Bedava (şifresiz)** (Standart Offline UUIDv3 yerel profil)
  - Windows DPAPI ile şifreli yerel oturum saklama
- **Canlı Haberler & Tüm Sürüm Notları:** Resmi `minecraft.net` haberleri ve Minecraft'ın tüm sürümleri için canlı sürüm notları.
- **Ayarlar & Geliştirici Konsolu:** RAM seçimi, otomatik Java algılama, çözünürlük/tam ekran, ek JVM argümanları, otomatik güncelleme denetimi ve zaman damgalı canlı konsol.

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
