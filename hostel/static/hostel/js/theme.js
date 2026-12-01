(function () {
  var KEY = 'hms-theme';
  var root = document.documentElement;
  var btn = document.getElementById('themeToggle');
  var icon = btn ? btn.querySelector('i') : null;

  function apply(theme) {
    root.setAttribute('data-bs-theme', theme);
    if (icon) {
      // light mode shows a moon (click -> dark); dark mode shows a sun (click -> light)
      icon.className = theme === 'dark' ? 'bi bi-sun-fill' : 'bi bi-moon-stars-fill';
    }
    if (btn) { btn.title = theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'; }
  }

  var saved = 'light';
  try { saved = localStorage.getItem(KEY) || 'light'; } catch (e) {}
  apply(saved);

  if (btn) {
    btn.addEventListener('click', function () {
      var next = root.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem(KEY, next); } catch (e) {}
      apply(next);
    });
  }
})();
