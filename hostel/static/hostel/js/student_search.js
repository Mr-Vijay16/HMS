(function () {
  document.querySelectorAll('.student-search').forEach(function (box) {
    var hidden = box.querySelector('input[type=hidden]');
    var input = box.querySelector('input[type=text]');
    var list = box.querySelector('.student-results');
    var url = box.getAttribute('data-url');
    var current = box.getAttribute('data-current') || '';
    var onlyAvail = box.getAttribute('data-available') === '1';
    var timer = null, items = [];

    function clear() { list.innerHTML = ''; items = []; }

    function choose(item) {
      hidden.value = item.id;
      input.value = item.label;
      input.classList.add('is-valid');
      clear();
    }

    function show(results) {
      clear();
      items = results;
      if (!results.length) {
        var none = document.createElement('div');
        none.className = 'list-group-item small text-secondary';
        none.textContent = 'No matching students found';
        list.appendChild(none);
        return;
      }
      results.forEach(function (item) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'list-group-item list-group-item-action py-1 small';
        b.textContent = item.label;
        b.addEventListener('click', function () { choose(item); });
        list.appendChild(b);
      });
    }

    function search() {
      var q = input.value.trim();
      var u = url + '?' + (onlyAvail ? 'available=1&' : '') + 'current=' + encodeURIComponent(current) + '&q=' + encodeURIComponent(q);
      fetch(u, { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
        .then(function (r) { return r.json(); })
        .then(function (d) { show(d.results); })
        .catch(function () { clear(); });
    }

    input.addEventListener('input', function () {
      hidden.value = '';                       // typing again un-selects
      input.classList.remove('is-valid');
      clearTimeout(timer);
      timer = setTimeout(search, 200);
    });
    input.addEventListener('focus', function () { if (!hidden.value) { search(); } });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {                 // never submit the form from the search box
        e.preventDefault();
        if (items.length) { choose(items[0]); }
      }
    });
    document.addEventListener('click', function (e) { if (!box.contains(e.target)) { clear(); } });
  });
})();
