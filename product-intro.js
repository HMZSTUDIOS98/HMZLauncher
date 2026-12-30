(() => {
  'use strict';

  const root = document.documentElement;
  const name = root.dataset.studio;

  const releasePage = () => {
    root.classList.remove('intro-pending');
    root.classList.add('intro-revealed');
  };

  if (!['PyVoyager', 'HMZtoHDD', 'HMZLauncher'].includes(name)) {
    root.classList.remove('intro-pending');
    return;
  }

  if (
    !window.HTMLDialogElement ||
    !HTMLDialogElement.prototype.showModal ||
    (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  ) {
    root.classList.remove('intro-pending');
    return;
  }

  const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
  const tabMark = 'hmz-intro:' + name;
  if (nav && nav.type === 'back_forward') {
    root.classList.remove('intro-pending');
    return;
  }
  if ((!nav || nav.type !== 'reload') && window.name === tabMark) {
    root.classList.remove('intro-pending');
    return;
  }

  window.name = tabMark;

  const launcherSvg = `<svg class="pi-art" viewBox="0 0 360 220" aria-hidden="true">
    <g class="pi-orbit" fill="none" stroke="currentColor">
      <ellipse cx="180" cy="112" rx="146" ry="64" stroke-dasharray="3 7" opacity="0.85"/>
      <ellipse cx="180" cy="112" rx="118" ry="86" stroke="#4ade80" opacity="0.32"/>
    </g>
    <g class="pi-window" stroke="currentColor" stroke-width="2" fill="#131026">
      <polygon points="180,48 244,81 180,114 116,81" fill="#234f34" stroke="#4ade80"/>
      <polygon points="116,81 180,114 180,176 116,143" fill="#141127"/>
      <polygon points="244,81 180,114 180,176 244,143" fill="#24193d"/>
      <path class="pi-route" d="M180 30l15 27-15 15-15-15z" fill="#c084fc" stroke="#e9d5ff" stroke-width="1.8"/>
    </g>
    <circle class="pi-beacon" cx="180" cy="30" r="5" fill="#4ade80"/>
  </svg>`;

  const base = new URL('.', (document.currentScript && document.currentScript.src) || window.location.href);
  const sound = new Audio(new URL('assets/product-intro.mp3', base).href);
  sound.volume = 0.55;
  sound.preload = 'auto';

  const dialog = document.createElement('dialog');
  dialog.className = 'product-intro pi-launcher';
  dialog.setAttribute('aria-label', name + ' açılış animasyonu');
  dialog.innerHTML =
    '<img class="pi-spawn" src="/HMZLauncher/assets/forsaken-spawn.webp?v=hd" alt="" aria-hidden="true">' +
    '<div class="pi-stage">' +
      '<div class="pi-brand-badge">' +
        '<img class="pi-logo" src="/HMZLauncher/assets/hmzlauncher-logo.png" alt="" width="34" height="34">' +
        '<span class="pi-kicker">HMZSTUDIOS · NT v5.1-alpha</span>' +
      '</div>' +
      '<div class="pi-visual">' + launcherSvg + '</div>' +
      '<h2>' + name + '</h2>' +
      '<p class="pi-subtitle">Özel Minecraft Başlatıcı · Sürüm &amp; Hesap Kontrolü</p>' +
      '<div class="pi-progress" aria-hidden="true"><i></i></div>' +
      '<button type="button" class="pi-skip">Açılışı geç →</button>' +
    '</div>';

  document.body.append(dialog);

  let played = false;
  let pending = false;
  let closed = false;
  const gestures = ['click', 'pointerup', 'touchend', 'keyup'];

  function detachGestures() {
    gestures.forEach((type) => document.removeEventListener(type, onGesture, true));
  }

  function playSound() {
    if (closed || !dialog.open || played || pending) return;
    pending = true;
    sound.play().then(() => {
      if (closed) {
        sound.pause();
        return;
      }
      played = true;
      detachGestures();
    }).catch(() => {}).finally(() => {
      pending = false;
    });
  }

  function onGesture(event) {
    if (!event.isTrusted || event.repeat) return;
    playSound();
  }

  dialog.showModal();
  gestures.forEach((type) => document.addEventListener(type, onGesture, true));
  playSound();

  const timer = window.setTimeout(() => {
    if (dialog.open) dialog.close();
  }, 3600);

  dialog.querySelector('.pi-skip').addEventListener('click', () => {
    if (dialog.open) dialog.close();
  });

  dialog.addEventListener('close', () => {
    window.clearTimeout(timer);
    closed = true;
    detachGestures();
    sound.pause();
    sound.currentTime = 0;
    dialog.remove();
    releasePage();
  }, { once: true });

  window.addEventListener('pageshow', (event) => {
    if (event.persisted && dialog.open) dialog.close();
  }, { once: true });
})();
