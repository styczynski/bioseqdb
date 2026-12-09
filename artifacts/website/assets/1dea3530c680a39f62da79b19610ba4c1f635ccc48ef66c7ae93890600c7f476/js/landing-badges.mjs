const group = document.querySelector('[data-project-badges]');
if (group) {
  const wide = window.matchMedia('(min-width: 1600px)');
  const images = [...group.querySelectorAll('img')];
  for (const img of images) {
    const link = img.closest('[data-project-badge]');
    img.addEventListener('error', () => { link.dataset.unavailable = ''; });
    img.addEventListener('load', () => { delete link.dataset.unavailable; });
    if (img.complete && !img.naturalWidth) link.dataset.unavailable = '';
  }
  const update = () => {
    for (const img of images) {
      const url = new URL(img.src);
      url.searchParams.set('style', wide.matches ? 'for-the-badge' : 'flat-square');
      // The logo lives on the label background, not on the colored value.
      url.searchParams.set('logoColor', '202020');
      if (img.src !== url.href) img.src = url.href;
    }
  };
  wide.addEventListener('change', update);
  update();
}
