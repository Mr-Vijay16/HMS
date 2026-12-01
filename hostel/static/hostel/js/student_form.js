(function () {
  var radios = document.querySelectorAll('input[name=program_level]');
  var course = document.getElementById('id_course');
  var year = document.getElementById('id_year');
  if (!radios.length || !course || !year) { return; }

  var MAX_YEAR = { UG: 4, PG: 2 };
  var groups = { UG: [], PG: [], OTHER: [] };
  Array.prototype.forEach.call(course.querySelectorAll('optgroup'), function (g) {
    var key = (g.label === 'UG' || g.label === 'PG') ? g.label : 'OTHER';
    Array.prototype.forEach.call(g.querySelectorAll('option'), function (o) {
      groups[key].push({ v: o.value, t: o.text });
    });
  });

  function level() {
    var r = document.querySelector('input[name=program_level]:checked');
    return r ? r.value : 'UG';
  }

  function fill(select, items, placeholder) {
    var keep = select.value;
    select.innerHTML = '';
    select.add(new Option(placeholder, ''));
    items.forEach(function (i) { select.add(new Option(i.t, i.v)); });
    select.value = keep;
    if (select.value !== keep) { select.value = ''; }   // old choice not valid for this level
  }

  function refresh() {
    var l = level();
    fill(course, groups[l].concat(groups.OTHER), 'Select Branch');
    var years = [];
    for (var i = 1; i <= MAX_YEAR[l]; i++) { years.push({ v: String(i), t: 'Year ' + i }); }
    fill(year, years, 'Select Year');
  }

  Array.prototype.forEach.call(radios, function (r) { r.addEventListener('change', refresh); });
  refresh();
})();
