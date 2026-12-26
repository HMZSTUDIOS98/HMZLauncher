(() => {
  // 1. Mobile Nav & Active Link
  const btn = document.querySelector('.nav-toggle');
  const nav = document.getElementById('main-nav');
  if (btn && nav) {
    const close = () => {
      nav.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
    };
    btn.addEventListener('click', () => {
      const open = nav.classList.toggle('open');
      btn.setAttribute('aria-expanded', String(open));
    });
    nav.querySelectorAll('a').forEach((a) => a.addEventListener('click', close));
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') close(); });

    const current = (location.pathname.split('/').pop() || 'index.html').toLowerCase();
    nav.querySelectorAll('a[data-page]').forEach((a) => {
      if (a.dataset.page === current) a.classList.add('active');
    });
  }

  // 2. Interactive Legacy Launcher Mockup Tabs
  const mock = document.getElementById('launcher-mock');
  const urlEl = document.getElementById('mock-url');
  const statusEl = document.getElementById('mock-status');
  const titleEl = document.getElementById('mock-title');
  const descEl = document.getElementById('mock-desc');
  const ctaEl = document.getElementById('mock-cta');

  if (mock && urlEl && statusEl && titleEl && descEl) {
    const tabData = {
      main: {
        url: 'OptiFine 1.21.4 • 992 Sürüm Yüklendi',
        status: 'Oyuna Hazır',
        title: 'Legacy Tarzı Kontrol Paneli',
        desc: 'Buğulu Minecraft panoraması, sağda duman-gri giriş kartı ve tek tıkla Oyuna gir.',
        cta: 'Oyuna gir',
      },
      accounts: {
        url: 'Hesap ekle · Ely.by OAuth2 + Microsoft + Bedava',
        status: 'PKCE Güvenli',
        title: 'Ely.by Kostüm Sistemi & Çoklu Hesap',
        desc: 'Tarayıcıdan resmi Ely.by OAuth2 (PKCE) girişi, Microsoft ve şifresiz yerel profiller.',
        cta: 'Hesap ekle',
      },
      mods: {
        url: 'OptiFine · Fabric · Forge · NeoForge · Quilt',
        status: 'Otomatik Kurulum',
        title: 'Vanilla, Snapshot, Beta, Alpha & Modlar',
        desc: 'Tüm tarihsel sürümlerden en yeni mod yükleyicilere kadar tek panelden kurulum.',
        cta: 'Kur ve oyna',
      },
    };

    mock.querySelectorAll('.mock-tab[data-tab]').forEach((tab) => {
      tab.addEventListener('click', () => {
        const d = tabData[tab.dataset.tab];
        if (!d) return;
        mock.querySelectorAll('.mock-tab').forEach((t) => t.classList.remove('is-selected'));
        tab.classList.add('is-selected');
        urlEl.textContent = d.url;
        statusEl.textContent = d.status;
        titleEl.textContent = d.title;
        descEl.textContent = d.desc;
        if (ctaEl) ctaEl.textContent = d.cta;
      });
    });
  }

  // 3. Download Toast (HMZ Studios signature)
  const toast = document.createElement('div');
  toast.className = 'dl-toast';
  toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite');
  toast.innerHTML =
    '<div class="dl-toast-top">' +
      '<strong>Alpha Geliştirme · HMZLauncher</strong>' +
      '<button type="button" class="dl-toast-close">Kapat</button>' +
    '</div>' +
    '<p>HMZLauncher şu anda aktif Alpha geliştirme sürecindedir. Sürüm yayınlandığında buradan doğrudan indirebileceksin.</p>';
  document.body.appendChild(toast);

  let timer;
  const hideToast = () => toast.classList.remove('show');
  toast.querySelector('.dl-toast-close').addEventListener('click', hideToast);

  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[href*="/releases/download/"], a.dl-pill');
    if (!link) return;
    clearTimeout(timer);
    toast.classList.add('show');
    timer = setTimeout(hideToast, 6500);
  });
})();
