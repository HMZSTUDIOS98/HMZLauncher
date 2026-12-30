(() => {
  'use strict';

  // 1. Mobile / Tablet Navigation Drawer & Active Page Link
  const toggleBtn = document.querySelector('.nav-toggle');
  const nav = document.getElementById('main-nav');
  const mobileQuery = window.matchMedia('(max-width: 960px)');

  if (toggleBtn && nav) {
    const setOpen = (isOpen, { restoreFocus = false } = {}) => {
      nav.classList.toggle('open', isOpen);
      toggleBtn.setAttribute('aria-expanded', String(isOpen));
      toggleBtn.setAttribute('aria-label', isOpen ? 'Menüyü kapat' : 'Menüyü aç');
      if (!isOpen && restoreFocus) {
        toggleBtn.focus();
      }
    };

    toggleBtn.addEventListener('click', () => {
      setOpen(!nav.classList.contains('open'));
    });

    nav.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => setOpen(false));
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && nav.classList.contains('open')) {
        setOpen(false, { restoreFocus: true });
      }
    });

    document.addEventListener('pointerdown', (e) => {
      if (!nav.classList.contains('open')) return;
      if (nav.contains(e.target) || toggleBtn.contains(e.target)) return;
      setOpen(false);
    });

    const handleMediaChange = (e) => {
      if (!e.matches) setOpen(false);
    };
    if (typeof mobileQuery.addEventListener === 'function') {
      mobileQuery.addEventListener('change', handleMediaChange);
    }

    const normalizePath = (p) => {
      let path = (p || '/').toLowerCase().replace(/index\.html$/, '');
      if (!path.startsWith('/')) path = '/' + path;
      if (!path.endsWith('/')) path += '/';
      return path;
    };
    const current = normalizePath(location.pathname);
    nav.querySelectorAll('a[data-page]').forEach((link) => {
      const isCurrent = normalizePath(link.dataset.page) === current;
      link.classList.toggle('active', isCurrent);
      if (isCurrent) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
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
        desc: 'Buğulu Minecraft panoraması, sağda duman-gri giriş kartı ve tek tıkla Oyuna gir. F3 açıkken bile kafan karışmaz.',
        cta: 'Oyuna gir',
      },
      accounts: {
        url: 'Hesap ekle · Ely.by OAuth2 + Microsoft + Bedava',
        status: 'PKCE Güvenli',
        title: 'Ely.by Kostüm Sistemi & Çoklu Hesap',
        desc: 'Tarayıcıdan resmi Ely.by OAuth2 (PKCE) girişi, Microsoft doğrulaması ve şifresiz yerel profiller; belirteçler DPAPI ile kilitli.',
        cta: 'Hesap ekle',
      },
      mods: {
        url: 'OptiFine · Fabric · Forge · NeoForge · Quilt',
        status: 'Otomatik Kurulum',
        title: 'Vanilla, Snapshot, Beta, Alpha & Modlar',
        desc: 'Nostaljik Old Alpha dünyalarından en taze modlu sürümlere kadar tek panelden kurulum; bozuk Java sürümü aramak yok.',
        cta: 'Kur ve oyna',
      },
    };

    const tabs = [...mock.querySelectorAll('.mock-tab[data-tab]')];
    const selectTab = (tab) => {
      const data = tabData[tab.dataset.tab];
      if (!data) return;
      tabs.forEach((item) => {
        const active = item === tab;
        item.classList.toggle('is-selected', active);
        item.setAttribute('aria-pressed', String(active));
      });
      urlEl.textContent = data.url;
      statusEl.textContent = data.status;
      titleEl.textContent = data.title;
      descEl.textContent = data.desc;
      if (ctaEl) ctaEl.textContent = data.cta;
    };

    tabs.forEach((tab, index) => {
      tab.setAttribute('aria-pressed', String(tab.classList.contains('is-selected')));
      tab.addEventListener('click', () => selectTab(tab));
      tab.addEventListener('keydown', (e) => {
        if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
        e.preventDefault();
        const nextIndex = (index + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
        tabs[nextIndex].focus();
        selectTab(tabs[nextIndex]);
      });
    });
  }

  // 3. Back-To-Top Visibility
  const toTop = document.querySelector('.to-top');
  if (toTop) {
    const updateToTop = () => {
      toTop.classList.toggle('show', window.scrollY > 320);
    };
    window.addEventListener('scroll', updateToTop, { passive: true });
    updateToTop();
  }

  // 4. Download Toast (Real Release Copy)
  const toast = document.createElement('div');
  toast.className = 'dl-toast';
  toast.setAttribute('role', 'status');
  toast.setAttribute('aria-live', 'polite');
  toast.innerHTML =
    '<div class="dl-toast-top">' +
      '<strong>HMZLauncher İndiriliyor</strong>' +
      '<button type="button" class="dl-toast-close">Kapat</button>' +
    '</div>' +
    '<p>GitHub Releases paketi hazırlanıyor — Java sürümünü suçlamadan önce RAM kaydırıcısına bir göz atmayı unutma.</p>';
  document.body.appendChild(toast);

  let timer;
  const hideToast = () => toast.classList.remove('show');
  toast.querySelector('.dl-toast-close').addEventListener('click', hideToast);

  document.addEventListener('click', (e) => {
    const link = e.target.closest('a[href*="/releases/download/"], a.dl-pill, a[data-release-download]');
    if (!link) return;
    clearTimeout(timer);
    toast.classList.add('show');
    timer = setTimeout(hideToast, 6500);
  });
})();
