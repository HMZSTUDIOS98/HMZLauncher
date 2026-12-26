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

## Ekran Görüntüleri ve Tanıtım

### Ana Ekran
Buğulu Minecraft panoraması üzerinde iki bölgeli Legacy Launcher düzeni: solda kurulu sürümlerin, haberlerin ve sürüm notlarının yer aldığı canlı panel; sağda ise hesap seçimi, yüklü sürüm listesi ve tek tıkla başlatma alanı bulunur.

<p align="center">
  <img src="docs/screenshots/main.jpg" alt="HMZLauncher Ana Ekran" width="100%" />
</p>

### Hesap Yönetimi (`← Hesap ekle`)
Sağ panelden ayrılmadan **Ely.by kostüm sistemi** (resmi OAuth2 + PKCE), **Microsoft** (OAuth2 + PKCE) veya **Bedava (şifresiz)** profil eklenebilir. Tüm yerel oturum belirteçleri Windows DPAPI ile şifrelenerek saklanır.

<p align="center">
  <img src="docs/screenshots/accounts.jpg" alt="Hesap Ekleme" width="100%" />
</p>

### Sürüm İndir & Mod Yöneticisi
`Vanilla`, `Snapshot`, `Old Beta`, `Old Alpha` ve entegre `OptiFine` dahil yüzlerce Minecraft sürümü aranıp tek tıkla kurulabilir. Sağdaki mod panelinden `OptiFine`, `Fabric`, `Forge`, `NeoForge` ve `Quilt` kurulumu yapılabilir; **Modlu Sürüm Güncelle** bölümü yeni sürümü kurup eski modlu sürümü otomatik kaldırır.

<p align="center">
  <img src="docs/screenshots/versions.jpg" alt="Sürüm İndir ve Mod Yöneticisi" width="100%" />
</p>

### Minecraft Haberleri & Tüm Sürüm Notları
Resmi `minecraft.net` haber akışı ve ilk sürümlerden en güncel sürümlere kadar tüm Minecraft sürümlerinin ayrıntılı sürüm notları doğrudan başlatıcı içinden okunabilir.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/news.jpg" alt="Minecraft Haberleri" width="100%" /><br />
      <sub>Resmi Minecraft Haberleri</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/patch-notes.jpg" alt="Sürüm Notları" width="100%" /><br />
      <sub>Aranabilir Sürüm Notları</sub>
    </td>
  </tr>
</table>

### Ayarlar & Geliştirici Konsolu
Oyun klasörü, çözünürlük/tam ekran, RAM miktarı, otomatik Java algılama, özel JVM argümanları, arka plan seçimi ve otomatik güncelleme denetimi tek ekranda toplanır. Geliştirici Konsolu ise indirme, mod kurulumu ve oyun çıktısını zaman damgalarıyla canlı olarak gösterir.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/screenshots/settings.jpg" alt="Ayarlar" width="100%" /><br />
      <sub>Minecraft &amp; Başlatıcı Ayarları</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/screenshots/console.jpg" alt="Geliştirici Konsolu" width="100%" /><br />
      <sub>Zaman Damgalı Geliştirici Konsolu</sub>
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
