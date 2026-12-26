(() => {
  const name = document.documentElement.dataset.studio;
  if (!['PyVoyager', 'HMZtoHDD', 'HMZLauncher'].includes(name)) return;
  if (!window.HTMLDialogElement || !HTMLDialogElement.prototype.showModal ||
      matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const nav = performance.getEntriesByType('navigation')[0];
  const tabMark = 'hmz-intro:' + name;
  if (nav?.type === 'back_forward') return;
  if (nav?.type !== 'reload' && window.name === tabMark) return;
  window.name = tabMark;

  const launcher = `<svg class="pi-art" viewBox="0 0 360 220" aria-hidden="true">
    <g class="pi-orbit" fill="none" stroke="currentColor">
      <ellipse cx="180" cy="110" rx="148" ry="66" stroke-dasharray="2 7"/>
      <ellipse cx="180" cy="110" rx="122" ry="88" opacity=".35"/>
    </g>
    <g class="pi-window" stroke="currentColor" stroke-width="2" fill="#211834">
      <polygon points="180,46 244,79 180,112 116,79" fill="#2d4c35"/>
      <polygon points="116,79 180,112 180,174 116,141" fill="#1d182b"/>
      <polygon points="244,79 180,112 180,174 244,141" fill="#2a1f42"/>
      <path class="pi-route" d="M180 34l14 26-14 14-14-14z" fill="#c084fc" stroke="#f3e8ff" stroke-width="1.8"/>
    </g>
    <circle class="pi-beacon" cx="180" cy="34" r="5" fill="#4ade80"/>
  </svg>`;

  const base = new URL('.', document.currentScript.src);
  const sound = new Audio(new URL('assets/product-intro.mp3', base).href);
  sound.volume = 0.55;
  sound.preload = 'auto';
  const dialog = document.createElement('dialog');
  dialog.className = 'product-intro pi-browser';
  dialog.setAttribute('aria-label', name + ' açılışı');
  dialog.innerHTML = `<img class="pi-spawn" src="assets/forsaken-spawn.webp" alt="" aria-hidden="true"><div class="pi-stage">
    <div class="pi-visual">${launcher}</div>
    <div class="pi-kicker">HMZSTUDIOS</div>
    <h2>${name}</h2>
    <div class="pi-progress" aria-hidden="true"><i></i></div>
    <button type="button" class="pi-skip">Açılışı geç →</button>
  </div>`;
  document.body.append(dialog);
  let played = false, pending = false, closed = false;
  const gestures = ['click', 'pointerup', 'touchend', 'keyup'];
  function detachGestures() {
    gestures.forEach(type => document.removeEventListener(type, onGesture, true));
  }
  function playSound() {
    if (closed || !dialog.open || played || pending) return;
    pending = true;
    sound.play().then(() => {
      if (closed) { sound.pause(); return; }
      played = true;
      detachGestures();
    }).catch(() => {}).finally(() => { pending = false; });
  }
  function onGesture(event) {
    if (!event.isTrusted || event.repeat) return;
    playSound();
  }
  dialog.showModal();
  gestures.forEach(type => document.addEventListener(type, onGesture, true));
  playSound();
  const timer = setTimeout(() => dialog.close(), 4000);
  dialog.querySelector('.pi-skip').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    clearTimeout(timer);
    closed = true;
    detachGestures();
    sound.pause();
    sound.currentTime = 0;
    dialog.remove();
  }, { once: true });
  window.addEventListener('pageshow', event => { if (event.persisted && dialog.open) dialog.close(); }, { once: true });
})();
