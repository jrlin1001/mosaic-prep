'use strict';
(() => {
  const tour = document.querySelector('#prep-tour');
  const buttons = Array.from(document.querySelectorAll('.tour-links button'));
  for (const button of buttons) {
    button.addEventListener('click', () => {
      tour.currentTime = Number(button.dataset.at);
      tour.play().catch(() => tour.focus());
      if (tour.getBoundingClientRect().top < 0) tour.scrollIntoView({block:'center'});
    });
  }
  tour.addEventListener('timeupdate', () => {
    const active = buttons.filter(b => Number(b.dataset.at) <= tour.currentTime).pop();
    for (const b of buttons) {
      if (b === active) b.setAttribute('aria-current','true');
      else b.removeAttribute('aria-current');
    }
  });
})();
