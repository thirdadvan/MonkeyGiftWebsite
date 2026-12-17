(() => {
  function init() {
    const source = document.getElementById('faq-translations');
    if (!source) return;
    const items = JSON.parse(source.textContent);
    function render() {
      const zh = document.documentElement.lang.startsWith('zh');
      document.querySelectorAll('[data-faq-group]').forEach(el => { el.textContent = zh ? el.dataset.zh : el.dataset.en; });
      document.querySelectorAll('[data-faq]').forEach(el => {
        const item = items[Number(el.dataset.faq)];
        el.querySelector('summary').textContent = item[zh ? 1 : 0];
        el.querySelector('.faq-answer').innerHTML = '<p>' + item[zh ? 3 : 2] + '</p>';
      });
    }
    render();
    new MutationObserver(render).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
