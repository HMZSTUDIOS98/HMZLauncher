(() => {
  'use strict';

  const root = document.documentElement;
  const studio = root.dataset.studio || 'HMZLauncher';
  let timer;
  let showcase;

  const memes = [
    'Family Home For the Reborn kayıtlarına göre "GLORY TO THE SPAWN" diye bağırmak bedava; ama 200 modlu Forge paketini açmak için RAM kaydırıcısını da yükseltmek şart.',
    'Two Time, Ghostfire Dagger ile Oblation barını doldurup ikinci can ritüelini tamamlayana kadar HMZLauncher çoktan OptiFine 1.21.4 sürümünü başlatmış olur.',
    'Azure (Aspen), tarikatın ikinci can sırrını fazla kurcalayıp Nightshade çayırına çekildi; sen de yedek almadan Snapshot dünyanı açarsan sonun pek farklı olmaz.',
    'The Spectre, Followers of the Morning Star adına Aspen\'i Azurewrath (Sinbearer of Wrath) olarak diriltti. HMZLauncher ise eski Java 8 hatalarını mezara gömmeyi tercih etti.',
    'Nightshade çiçekleri arasındaki suçluluk hissi ağır olabilir; ama mods klasörüne yanlış Minecraft sürümü atıp oyunu çökertmekten kesinlikle daha hafif.',
    'Two Time ikinci canını kurban ritüeliyle kazandı; HMZLauncher profilleri ise Ely.by OAuth2 (PKCE) ve Windows DPAPI ile tek satır şifre yazdırmadan oturumunu koruyor.',
    'Spawn sembolü 360 derece dönerken unutma: "GLORY TO THE SPAWN" demek Legacy Launcher nostaljisini getirir, geliştirici konsolu ise hatayı 3 saniyede yakalar.',
    'Sinbearer of Wrath bile zaman damgalı geliştirici konsolunu görünce sakinleşir; çünkü "Oyun neden açılmadı?" gizemi yerini net log satırlarına bırakır.',
    '25 Aralık – 25 Ocak arası HMZSTUDIOS Spawn döngüsü aktif: Two Time ve Azure (Azurewrath) portrelerine tıklayıp gerçek Forsaken kayıtlarını okuyabilirsin.',
  ];

  const characterQuips = {
    twotime: [
      'Two Time: "Ghostfire Dagger ile Oblation barını doldurmak sabır ister; ama Legacy panelin sağından tek tıkla Oyuna gir demek saniyeler sürüyor."',
      'Two Time: "Nightshade çayırındaki o gece hâlâ peşimi bırakmıyor... Yine de modlu sürümleri güncellerken eskisini otomatik temizlemek içimi biraz olsun rahatlatıyor."',
      'Two Time: "GLORY TO THE SPAWN — ikinci canım hazır, Ely.by kostüm belirtecin ise Windows DPAPI kasasında kilitli."',
    ],
    azure: [
      'Azure (Aspen / Azurewrath): "Family Home For the Reborn\'un sırrını çözdüğümde Nightshade çayırında ihanete uğradım. The Spectre beni Sinbearer of Wrath olarak geri getirdi — sen bari dünyalarının yedeğini al."',
      'Azurewrath: "Followers of the Morning Star gölgelerinden uyarı: 1.21 mod paketini Java 8 ile açmaya kalkarsan öfkemden kurtulamazsın."',
      'Azure (Aspen): "Two Time hâlâ Oblation barından bahsediyor; ben ise HMZLauncher\'da sorunsuz çalışan Ely.by OAuth2 köprüsünü izliyorum."',
    ],
  };

  function eventWindow(now) {
    const year = now.getUTCFullYear();
    for (const y of [year - 1, year]) {
      const start = Date.UTC(y, 11, 25);
      const end = Date.UTC(y + 1, 0, 25);
      if (now.getTime() >= start && now.getTime() < end) {
        return { active: true, next: end };
      }
    }
    return { active: false, next: Date.UTC(year, 11, 25) };
  }

  function mountShowcase() {
    const normPath = (location.pathname || '/').toLowerCase().replace(/index\.html$/, '');
    const isHome = normPath === '/hmzlauncher/' || normPath === '/hmzlauncher' || normPath === '/' || normPath === '';
    const hero = document.querySelector('main .hero');
    if (!hero || !isHome || showcase) return;

    let memeIdx = 0;
    const charIdx = { twotime: 0, azure: 0 };

    showcase = document.createElement('section');
    showcase.className = 'anniversary-showcase';
    showcase.setAttribute('aria-labelledby', 'anniversary-title');
    showcase.innerHTML =
      '<div class="anniv-aura" aria-hidden="true"></div>' +
      '<span class="anniv-spark s1" aria-hidden="true"></span>' +
      '<span class="anniv-spark s2" aria-hidden="true"></span>' +
      '<span class="anniv-spark s3" aria-hidden="true"></span>' +
      '<span class="anniv-spark s4" aria-hidden="true"></span>' +
      '<span class="anniv-spark s5" aria-hidden="true"></span>' +
      '<div class="anniversary-inner">' +
        '<div class="anniversary-copy">' +
          '<div class="anniversary-head">' +
            '<img class="anniv-spawn-emblem" src="/HMZLauncher/assets/forsaken-spawn.webp?v=hd" alt="" width="34" height="34" aria-hidden="true">' +
            '<p class="anniversary-date">25 Aralık · 25 Ocak · GLORY TO THE SPAWN</p>' +
          '</div>' +
          '<h2 id="anniversary-title">Forsaken Yıl Dönümü Etkinliği</h2>' +
          '<p class="anniversary-sub">Family Home For the Reborn kayıtları, Two Time &amp; Azurewrath dosyaları ve geliştirici notları bir ay boyunca burada.</p>' +
          '<div class="anniversary-badges">' +
            '<span class="anniv-badge">Spawn Cult · Aktif</span>' +
            '<span class="anniv-badge">Two Time · Oblation Hazır</span>' +
            '<span class="anniv-badge">Azure · Sinbearer of Wrath</span>' +
            '<span class="anniv-badge">' + studio + '</span>' +
          '</div>' +
          '<div class="anniversary-meme-box">' +
            '<p id="anniversary-meme-text"></p>' +
            '<button type="button" class="anniversary-meme-btn" id="anniversary-meme-btn">Yeni Forsaken Lore / Meme →</button>' +
          '</div>' +
        '</div>' +
        '<div class="anniversary-art">' +
          '<button type="button" class="anniv-portrait-card" data-character="twotime" aria-label="Two Time karakter notunu göster">' +
            '<img src="/HMZLauncher/assets/intro/two-time-portrait.webp" alt="Two Time">' +
            '<span class="anniv-portrait-label"><span>Two Time</span><small>Nightshade · Lore</small></span>' +
          '</button>' +
          '<button type="button" class="anniv-portrait-card" data-character="azure" aria-label="Azure karakter notunu göster">' +
            '<img src="/HMZLauncher/assets/intro/azure-event.webp" alt="Azure">' +
            '<span class="anniv-portrait-label"><span>Azure</span><small>Azurewrath · Lore</small></span>' +
          '</button>' +
        '</div>' +
      '</div>';

    const memeTextEl = showcase.querySelector('#anniversary-meme-text');
    const memeBtn = showcase.querySelector('#anniversary-meme-btn');
    const storageKey = 'hmz_anniv_meme_idx:HMZLauncher';
    let lastIdx = -1;
    try { lastIdx = Number(sessionStorage.getItem(storageKey)); } catch (e) {}
    memeIdx = Math.floor(Math.random() * memes.length);
    if (memes.length > 1 && memeIdx === lastIdx) {
      memeIdx = (memeIdx + 1 + Math.floor(Math.random() * (memes.length - 1))) % memes.length;
    }
    try { sessionStorage.setItem(storageKey, String(memeIdx)); } catch (e) {}
    memeTextEl.textContent = memes[memeIdx];

    memeBtn.addEventListener('click', () => {
      memeIdx = (memeIdx + 1) % memes.length;
      memeTextEl.textContent = memes[memeIdx];
    });

    showcase.querySelectorAll('.anniv-portrait-card[data-character]').forEach((card) => {
      card.addEventListener('click', () => {
        const key = card.dataset.character;
        const list = characterQuips[key];
        if (!list) return;
        memeTextEl.textContent = list[charIdx[key] % list.length];
        charIdx[key] += 1;
      });
    });

    hero.insertAdjacentElement('afterend', showcase);
  }

  function update() {
    window.clearTimeout(timer);
    const now = new Date();
    const state = eventWindow(now);
    root.classList.toggle('anniversary-active', state.active);
    if (state.active) {
      mountShowcase();
    } else if (showcase) {
      showcase.remove();
      showcase = null;
    }
    timer = window.setTimeout(update, Math.min(state.next - now.getTime() + 50, 2147483647));
  }

  update();
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) update();
  });
  window.addEventListener('pageshow', update);
})();
