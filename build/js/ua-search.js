/* Product search by article number, model or words. Static index: build/js/ua-search-index.json. */
(function () {
  var script = document.currentScript;
  var INDEX = script.getAttribute('data-index');
  var BASE = script.getAttribute('data-base');
  var PHONE = script.getAttribute('data-phone');
  var LIMIT = 40;
  var items = null, loading = null, box, input, list, status, opener, active = -1;

  // Model names are often typed with the Cyrillic keyboard on: "СА-2" must find "CA-2"
  var LOOKALIKE = { 'а': 'a', 'в': 'b', 'е': 'e', 'к': 'k', 'м': 'm', 'н': 'h', 'о': 'o', 'р': 'p', 'с': 'c', 'т': 't', 'х': 'x', 'у': 'y', 'і': 'i' };

  function code(s) {
    return s.toLowerCase().replace(/[авекмнорстхуі]/g, function (c) { return LOOKALIKE[c]; }).replace(/[^a-z0-9а-яєїґ]/g, '');
  }
  function words(s) {
    return s.toLowerCase().replace(/[ʼ’`´]/g, "'").split(/[^a-z0-9а-яєіїґ']+/).filter(Boolean);
  }
  // Drop the ending so that "насос" finds "насоси" and "вакуумний" finds "вакуумного"
  function stem(w) {
    if (!/[а-яєіїґ]/.test(w)) return w;
    return w.length > 7 ? w.slice(0, -3) : w.length > 5 ? w.slice(0, -2) : w.length > 4 ? w.slice(0, -1) : w;
  }

  function load() {
    if (!loading) {
      loading = fetch(INDEX).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.json();
      }).then(function (rows) {
        items = rows.map(function (r) {
          return { sku: r[0], name: r[1], text: r[2], file: r[3], sell: r[4],
            skuCode: code(r[0]), nameCode: code(r[1]), words: words(r[1] + ' ' + r[2]) };
        });
      }).catch(function (e) { loading = null; throw e; });
    }
    return loading;
  }

  function score(it, q, qWords) {
    var s = 0;
    if (q.length > 1) {
      if (it.skuCode === q) s = 100;
      else if (it.nameCode === q) s = 95;
      else if (it.skuCode.indexOf(q) === 0) s = 80;
      else if (it.nameCode.indexOf(q) === 0) s = 75;
      else if (it.nameCode.indexOf(q) > 0) s = 55;
      else if (q.length > 3 && it.skuCode.indexOf(q) > 0) s = 50;
    }
    if (!s && qWords.length && qWords.every(function (w) {
      var c = code(w.raw);
      return it.words.some(function (x) { return x.indexOf(w.stem) === 0; }) ||
        (c.length > 1 && (it.nameCode.indexOf(c) >= 0 || it.skuCode.indexOf(c) === 0));
    })) {
      // The product itself goes above oils, spares and kits that only mention it
      s = 30;
      if (qWords.every(function (w) { return it.words.slice(0, 8).indexOf(w.raw) >= 0; })) s += 10;
    }
    return s ? s + (it.sell ? 1 : 0) : 0;
  }

  function find(text) {
    var q = code(text);
    var qWords = words(text).map(function (w) { return { raw: w, stem: stem(w) }; });
    return items.map(function (it) { return { it: it, s: score(it, q, qWords) }; })
      .filter(function (x) { return x.s; })
      .sort(function (a, b) { return b.s - a.s || a.it.name.length - b.it.name.length; })
      .map(function (x) { return x.it; });
  }

  function plural(n) {
    var a = n % 10, b = n % 100;
    return a === 1 && b !== 11 ? 'товар' : a > 1 && a < 5 && (b < 12 || b > 14) ? 'товари' : 'товарів';
  }

  function render() {
    var text = input.value.trim();
    list.textContent = '';
    active = -1;
    if (!text) { status.textContent = 'Введіть артикул, модель або назву товару.'; return; }
    if (!items) { status.textContent = 'Завантажуємо каталог...'; return; }
    var found = find(text);
    if (!found.length) {
      status.textContent = 'Нічого не знайдено. Перевірте артикул або зателефонуйте: ' + PHONE + '.';
      return;
    }
    status.textContent = 'Знайдено ' + found.length + ' ' + plural(found.length) +
      (found.length > LIMIT ? ', показано перші ' + LIMIT + '. Уточніть запит.' : '.');
    found.slice(0, LIMIT).forEach(function (it) {
      var li = document.createElement('li'), a = document.createElement('a');
      var name = document.createElement('b'), info = document.createElement('small');
      a.href = BASE + it.file;
      name.textContent = it.name;
      info.textContent = 'Арт. ' + it.sku + (it.text ? ' · ' + it.text : '');
      a.appendChild(name);
      a.appendChild(info);
      li.appendChild(a);
      list.appendChild(li);
    });
    list.scrollTop = 0;
  }

  function refresh() {
    render();
    if (!items) {
      load().then(render, function () { status.textContent = 'Пошук тимчасово недоступний. Зателефонуйте: ' + PHONE + '.'; });
    }
  }

  function move(step) {
    var links = list.querySelectorAll('a');
    if (!links.length) return;
    if (links[active]) links[active].classList.remove('is-active');
    active = (active + step + links.length) % links.length;
    links[active].classList.add('is-active');
    links[active].scrollIntoView({ block: 'nearest' });
  }

  function build() {
    box = document.createElement('div');
    box.className = 'ua-search';
    box.hidden = true;
    box.setAttribute('role', 'dialog');
    box.setAttribute('aria-modal', 'true');
    box.setAttribute('aria-label', 'Пошук товарів');
    box.innerHTML = '<div class="ua-search__box"><div class="ua-search__top">' +
      '<input class="ua-search__input" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" enterkeyhint="search" ' +
      'aria-label="Артикул, модель або назва" placeholder="Артикул, модель або назва">' +
      '<button class="ua-search__close" type="button" aria-label="Закрити пошук">&times;</button></div>' +
      '<p class="ua-search__status" role="status"></p><ul class="ua-search__list"></ul></div>';
    document.body.appendChild(box);
    input = box.querySelector('input');
    list = box.querySelector('ul');
    status = box.querySelector('p');
    input.addEventListener('input', refresh);
    box.querySelector('button').addEventListener('click', close);
    box.addEventListener('mousedown', function (e) { if (e.target === box) close(); });
    box.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') { e.preventDefault(); close(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); move(1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1); }
      else if (e.key === 'Enter' && e.target === input) {
        e.preventDefault();
        var links = list.querySelectorAll('a');
        var target = links[active] || links[0];
        if (target) target.click();
      } else if (e.key === 'Tab') {
        var f = box.querySelectorAll('input,button,a');
        if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
        else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
      }
    });
  }

  function open(from) {
    if (!box) build();
    opener = from;
    box.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    input.focus();
    input.select();
    refresh();
  }
  function close() {
    box.hidden = true;
    document.documentElement.style.overflow = '';
    if (opener) opener.focus();
  }

  // Capture phase: the theme binds its own handlers to the header links
  document.addEventListener('click', function (e) {
    var t = e.target.closest && e.target.closest('[data-ua-search]');
    if (!t || e.metaKey || e.ctrlKey || e.shiftKey) return;
    e.preventDefault();
    e.stopPropagation();
    open(t);
  }, true);
})();
