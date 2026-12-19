(() => {
  const dialog = document.querySelector('#gift-qr');
  const qr = dialog.querySelector('img');
  const label = dialog.querySelector('h2');
  const note = dialog.querySelector('[role=status]');
  const save = dialog.querySelector('[download]');
  const share = dialog.querySelector('.gift-share');
  const copy = dialog.querySelector('.gift-copy');
  const fallback = dialog.querySelector('input');
  const lang = document.documentElement.lang.startsWith('zh') ? 'zh' : 'en';
  const text = (en, zh) => lang === 'zh' ? zh : en;
  let request, file, link;
  // Follow a language change made on the homepage in another tab.
  const pref = 'monkeygift.home-language.v1';
  function syncLanguage(next) {
    if (!['zh','en'].includes(next) || next === lang) return;
    const url = new URL('/account/', location.origin);
    url.searchParams.set('lang', next);
    location.replace(url);
  }
  window.addEventListener('storage', event => {
    if (event.key === pref) syncLanguage(event.newValue);
  });

  function showCode(button) {
    const ticket = button.closest('.gift-ticket');
    label.textContent = ticket.querySelector('h2').textContent;
    link = button.dataset.entry;
    fallback.hidden = true;
    fallback.value = link;
    note.textContent = '';
    file = null;
    share.hidden = !navigator.share;
    share.disabled = true;
    save.hidden = true;
    save.href = button.href;
    qr.src = button.href;
    dialog.showModal();
    request = new AbortController();
    const signal = request.signal;
    fetch(button.href, { signal }).then(response => {
      if (!response.ok || response.headers.get('Content-Type') !== 'image/png') throw Error();
      return response.blob();
    }).then(blob => {
      if (signal.aborted) return;
      save.hidden = false;
      if (navigator.share) {
        const png = new File([blob], 'MonkeyGift.png', {type: 'image/png'});
        if (navigator.canShare?.({files:[png]})) file = png;
        share.textContent = file ? text('Share QR code', '分享二维码') : text('Share link', '分享链接');
        share.disabled = false;
      }
    }).catch(() => {
      if (!signal.aborted) note.textContent = text('Couldn’t load the QR code. Please refresh and try again.', '二维码加载失败，请刷新后重试。');
    });
  }

  document.addEventListener('click', event => {
    const button = event.target.closest('.gift-code');
    if (!button || !dialog.showModal) return;
    event.preventDefault();
    showCode(button);
  });
  dialog.addEventListener('close', () => {
    request.abort();
    file = null;
    qr.removeAttribute('src');
  });
  dialog.addEventListener('click', event => {
    if (event.target === dialog && !dialog.matches(':hover')) dialog.close();
  });
  share.onclick = async () => {
    try {
      await navigator.share(file ? {files:[file], title:label.textContent} : {url:link, title:label.textContent});
    } catch (err) {
      if (err.name !== 'AbortError') note.textContent = text('Save the QR code or copy the link to share it.', '请保存二维码或复制礼物链接后分享。');
    }
  };
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(link);
      note.textContent = text('Gift link copied.', '已复制礼物链接。');
    } catch {
      fallback.hidden = false;
      fallback.select();
      note.textContent = text('Select and copy the gift link.', '请选择并复制礼物链接。');
    }
  };

  // Only replace pending tickets. Leave claim forms and open dialogs alone.
  let busy = false;
  async function refresh() {
    const pending = document.querySelectorAll('[data-pending]');
    if (busy || document.hidden || !pending.length) return;
    busy = true;
    try {
      const response = await fetch('/account/?lang=' + lang, {cache:'no-store', headers:{'X-Gift-Refresh':'1'}});
      if (!response.ok) return;
      const page = new DOMParser().parseFromString(await response.text(), 'text/html');
      for (const ticket of pending) {
        const ready = page.getElementById(ticket.id);
        if (ready && !ticket.contains(document.activeElement) && (ready.classList.contains('is-ready') || ready.hasAttribute('data-pending'))) ticket.replaceWith(ready);
      }
    } catch { /* Retry on the next tick when connectivity returns. */ }
    finally { busy = false; }
  }
  setInterval(refresh, 15000);
  document.addEventListener('visibilitychange', refresh);
  window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    try { syncLanguage(localStorage.getItem(pref)); } catch { /* storage disabled */ }
    refresh();
  });
})();
