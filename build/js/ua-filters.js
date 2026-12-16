/* Client-side product filters for category pages (static site, no server). */
(function () {
  function init() {
    var form = document.querySelector('form[data-ua-filter]');
    var grid = document.getElementById('products');
    if (!form || !grid) return;
    var inputs = [].slice.call(form.querySelectorAll('input[data-flt]'));
    var cards = [].slice.call(grid.querySelectorAll('article[data-flt]'));
    if (!document.getElementById('ua-filters-css')) {
      var css = document.createElement('style');
      css.id = 'ua-filters-css';
      css.textContent = '.ua-flt-hidden{display:none!important}';
      document.head.appendChild(css);
    }
    var empty = document.createElement('p');
    empty.className = 'uk-text-center uk-margin-large-top';
    empty.textContent = 'За вибраними параметрами товарів не знайдено. Зніміть частину позначок у фільтрі.';
    empty.hidden = true;
    grid.parentNode.insertBefore(empty, grid.nextSibling);

    function apply(updateUrl) {
      var groups = {};
      var query = [];
      inputs.forEach(function (i) {
        if (!i.checked) return;
        (groups[i.name] = groups[i.name] || []).push(i.getAttribute('data-flt'));
        query.push(encodeURIComponent(i.name) + '=' + encodeURIComponent(i.value));
      });
      var names = Object.keys(groups);
      var shown = 0;
      cards.forEach(function (c) {
        var keys = ' ' + c.getAttribute('data-flt') + ' ';
        var ok = names.every(function (n) {
          return groups[n].some(function (k) { return keys.indexOf(' ' + k + ' ') >= 0; });
        });
        var cell = c.parentNode;
        cell.classList.toggle('ua-flt-hidden', !ok);
        if (ok) shown++;
      });
      empty.hidden = shown > 0;
      if (updateUrl && window.history && history.replaceState) {
        history.replaceState(null, '', location.pathname + (query.length ? '?' + query.join('&') : '') + location.hash);
      }
      if (window.UIkit && UIkit.update) UIkit.update(grid);
    }

    form.addEventListener('change', function () { apply(true); });
    form.addEventListener('submit', function (e) { e.preventDefault(); });
    if (location.search) {
      var params = new URLSearchParams(location.search);
      inputs.forEach(function (i) {
        if (params.getAll(i.name).indexOf(i.value) >= 0) i.checked = true;
      });
      apply(false);
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
