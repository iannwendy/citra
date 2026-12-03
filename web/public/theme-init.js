(function () {
  try {
    var t = localStorage.getItem('theme');
    var prefersDark =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-color-scheme: dark)').matches;
    if (t === 'dark' || ((!t || t === 'system') && prefersDark)) {
      document.documentElement.classList.remove('light');
      document.documentElement.classList.add('dark');
      var tm = document.querySelector('meta[name="theme-color"]:not([media])');
      if (tm) tm.setAttribute('content', '#141310');
    } else {
      document.documentElement.classList.remove('dark');
      document.documentElement.classList.add('light');
    }
    var rawLang =
      localStorage.getItem('language') || localStorage.getItem('i18nextLng');
    var resolvedLang = rawLang
      ? rawLang.toLowerCase().split('-')[0]
      : navigator.language &&
          navigator.language.toLowerCase().indexOf('vi') === 0
        ? 'vi'
        : 'en';
    document.documentElement.lang = resolvedLang === 'vi' ? 'vi' : 'en';
  } catch (_e) {
    // Ignore storage errors in restricted contexts
  }
})();
