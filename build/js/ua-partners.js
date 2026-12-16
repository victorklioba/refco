/* Partners page: Leaflet map (OpenStreetMap tiles), filters by type and region. Data comes from the cards. */
(function () {
  function ready(fn) { if (document.readyState !== 'loading') fn(); else document.addEventListener('DOMContentLoaded', fn); }
  ready(function () {
    var items = [].slice.call(document.querySelectorAll('.cms-partner-item'));
    var empty = document.querySelector('.cms-partner-empty');
    var mapEl = document.getElementById('cms-partner-map');
    var map = null, markers = {}, layer = null;

    function esc(s) { var d = document.createElement('div'); d.textContent = s || ''; return d.innerHTML; }

    if (mapEl && window.L) {
      map = L.map(mapEl, { scrollWheelZoom: false }).setView([48.6, 31.2], 6);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 18,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>'
      }).addTo(map);
      layer = L.featureGroup().addTo(map);
      items.forEach(function (it) {
        if (!it.dataset.lat) return;
        var card = it.querySelector('.cms-partner');
        var title = card.querySelector('h3').textContent;
        var kind = card.querySelector('.uk-text-primary').textContent;
        var place = card.querySelector('.uk-text-muted').textContent;
        var tels = [].slice.call(card.querySelectorAll('a[href^="tel:"]')).map(function (a) {
          return '<a href="' + a.getAttribute('href') + '">' + esc(a.textContent) + '</a>';
        }).join('<br>');
        var icon = L.divIcon({ className: '', html: '<div class="cms-pin cms-pin--' + it.dataset.kind + '"></div>', iconSize: [26, 26], iconAnchor: [13, 26], zIndexOffset: 0, popupAnchor: [0, -26] });
        var m = L.marker([+it.dataset.lat, +it.dataset.lng], { icon: icon, title: title })
          .bindPopup('<b>' + esc(title) + '</b><br>' + esc(kind) + '<br>' + esc(place) + (tels ? '<br>' + tels : '') +
            '<br><a href="#p-' + it.dataset.id + '" class="cms-to-card">Детальніше</a>');
        m.on('click', function () { highlight(it); });
        markers[it.dataset.id] = m;
      });
      fit();
      mapEl.addEventListener('click', function (e) {
        var a = e.target.closest && e.target.closest('.cms-to-card');
        if (!a) return;
        e.preventDefault();
        var it = document.querySelector('.cms-partner-item[data-id="' + a.getAttribute('href').slice(3) + '"]');
        if (it) { it.scrollIntoView({ behavior: 'smooth', block: 'center' }); highlight(it); }
      });
    }

    function highlight(it) {
      items.forEach(function (x) { x.querySelector('.cms-partner').classList.remove('cms-active'); });
      if (it) it.querySelector('.cms-partner').classList.add('cms-active');
    }

    function fit() {
      if (!map) return;
      var b = layer.getLayers().length ? layer.getBounds() : null;
      if (b && b.isValid()) map.fitBounds(b.pad(0.3), { maxZoom: 11 });
      else map.setView([48.6, 31.2], 6);
    }

    var kind = '', region = '';
    function apply() {
      var shown = 0;
      if (layer) layer.clearLayers();
      items.forEach(function (it) {
        var ok = (!kind || it.dataset.kind === kind) && (!region || it.dataset.region === region);
        it.hidden = !ok;
        if (ok) { shown++; if (markers[it.dataset.id]) layer.addLayer(markers[it.dataset.id]); }
      });
      if (empty) empty.hidden = shown > 0;
      fit();
      if (window.UIkit && UIkit.update) UIkit.update();
    }
    apply();

    [].forEach.call(document.querySelectorAll('.cms-kind'), function (b) {
      b.addEventListener('click', function () {
        kind = b.dataset.kind;
        [].forEach.call(document.querySelectorAll('.cms-kind'), function (x) {
          x.classList.toggle('uk-button-primary', x === b); x.classList.toggle('uk-button-default', x !== b);
        });
        apply();
      });
    });
    var sel = document.querySelector('.cms-region');
    if (sel) sel.addEventListener('change', function () { region = sel.value; apply(); });

    [].forEach.call(document.querySelectorAll('.cms-show-on-map'), function (b) {
      b.addEventListener('click', function () {
        var it = b.closest('.cms-partner-item'), m = markers[it.dataset.id];
        if (!m || !map) return;
        highlight(it);
        mapEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        map.setView(m.getLatLng(), 14);
        m.openPopup();
      });
    });
  });
})();
