(() => {
  const key = 'monkeygift.home-language.v1';
  const valid = v => v === 'zh' || v === 'en';
  const labels = { '/terms/': ['Terms of Service', '服务条款'], '/privacy/': ['Privacy Policy', '隐私政策'], '/ai-policy/': ['AI & Acceptable Use', 'AI 与使用政策'] };
  function saved() { try { return localStorage.getItem(key); } catch { return null; } }
  function links(lang) {
    document.querySelectorAll('.legal-nav a').forEach(a => {
      const path = new URL(a.href, location.href).pathname;
      if (labels[path]) { a.textContent = labels[path][lang === 'zh' ? 1 : 0]; a.href = path + '?lang=' + lang; }
    });
  }
  const data = document.getElementById('legal-zh');
  if (!data) {
    links(document.documentElement.lang.startsWith('zh') ? 'zh' : 'en');
    new MutationObserver(() => links(document.documentElement.lang.startsWith('zh') ? 'zh' : 'en')).observe(document.documentElement, { attributes: true, attributeFilter: ['lang'] });
    return;
  }
  const explicit = new URLSearchParams(location.search).get('lang');
  const cookie = document.cookie.match(/(?:^|;\s*)mg_ui_lang=(en|zh)(?:;|$)/)?.[1];
  const previous = saved();
  const lang = valid(explicit) ? explicit : valid(previous) ? previous : valid(cookie) ? cookie : navigator.language.startsWith('zh') ? 'zh' : 'en';
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en-GB';
  if (lang === 'zh') {
    const zh = JSON.parse(data.textContent);
    document.title = zh.title + ' | Monkey Gift';
    document.querySelector('h1').textContent = zh.title;
    document.querySelector('.date').textContent = zh.date || document.querySelector('.date').textContent;
    document.querySelectorAll('main section').forEach((section, i) => {
      section.querySelector('h2').textContent = zh.sections[i][0];
      section.querySelector('.legal-copy').innerHTML = zh.sections[i][1];
    });
  }
  links(lang);
  const brand = document.querySelector('.legal-brand');
  brand.href = '/?lang=' + lang;
  brand.textContent = lang === 'zh' ? '返回 Monkey Gift' : 'Back to Monkey Gift';
  const toggle = document.createElement('a');
  toggle.href = '?lang=' + (lang === 'zh' ? 'en' : 'zh') + location.hash;
  toggle.textContent = lang === 'zh' ? 'English' : '中文';
  toggle.lang = lang === 'zh' ? 'en' : 'zh-CN';
  toggle.className = 'legal-language-toggle';
  document.querySelector('.legal-header').append(toggle);
})();
