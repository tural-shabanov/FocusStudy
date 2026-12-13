/* Мелкие действия в кабинете */
(function () {
  'use strict';
  // Кнопка «Скопировать» рядом с кодом группы
  document.querySelectorAll('[data-copy]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var text = btn.dataset.copy, label = btn.textContent;
      var done = function () { btn.textContent = 'Скопировано'; setTimeout(function () { btn.textContent = label; }, 1600); };
      if (navigator.clipboard) navigator.clipboard.writeText(text).then(done, function () {});
      else { window.prompt('Код группы', text); }
    });
  });
})();

/* Выпадающие списки в стиле FocusStudy вместо системных.
   Настоящий <select> остаётся в форме (его значение и отправляется), мы только рисуем поверх кнопку и список. */
(function () {
  'use strict';
  var uid = 0;
  var chevron = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m6 9 6 6 6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';

  function enhance(select) {
    if (select.multiple || select.size > 1 || select.dataset.native !== undefined) return;
    var id = 'sel' + (++uid);
    var wrap = document.createElement('div');
    wrap.className = 'sel' + (select.closest('.filters') ? ' sel-inline' : '');
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    select.classList.add('sel-native');
    select.tabIndex = -1;
    select.setAttribute('aria-hidden', 'true');

    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sel-btn';
    btn.setAttribute('aria-haspopup', 'listbox');
    btn.setAttribute('aria-expanded', 'false');
    btn.setAttribute('aria-controls', id);
    var label = select.getAttribute('aria-label') || (select.labels && select.labels[0] && select.labels[0].textContent.trim());
    if (label) btn.setAttribute('aria-label', label);
    if (select.id) {
      // клик по подписи поля открывает наш список
      document.querySelectorAll('label[for="' + select.id + '"]').forEach(function (l) {
        l.addEventListener('click', function (e) { e.preventDefault(); btn.focus(); });
      });
    }
    var text = document.createElement('span');
    text.className = 'sel-text';
    btn.appendChild(text);
    btn.insertAdjacentHTML('beforeend', chevron);
    wrap.appendChild(btn);

    var list = document.createElement('ul');
    list.className = 'sel-list';
    list.id = id;
    list.setAttribute('role', 'listbox');
    list.tabIndex = -1;
    list.hidden = true;
    wrap.appendChild(list);

    var items = [], active = -1;
    Array.prototype.forEach.call(select.options, function (opt, i) {
      var li = document.createElement('li');
      li.setAttribute('role', 'option');
      li.id = id + '-' + i;
      li.textContent = opt.textContent;
      if (opt.disabled) li.setAttribute('aria-disabled', 'true');
      li.addEventListener('mousedown', function (e) { e.preventDefault(); });
      li.addEventListener('click', function () { if (!opt.disabled) choose(i); });
      li.addEventListener('mousemove', function () { setActive(i); });
      list.appendChild(li);
      items.push(li);
    });

    function render() {
      var opt = select.options[select.selectedIndex];
      text.textContent = opt ? opt.textContent : '';
      wrap.classList.toggle('sel-empty', !opt || opt.value === '');
      items.forEach(function (li, i) { li.setAttribute('aria-selected', String(i === select.selectedIndex)); });
    }
    function setActive(i) {
      if (active >= 0 && items[active]) items[active].classList.remove('active');
      active = i;
      if (items[i]) {
        items[i].classList.add('active');
        list.setAttribute('aria-activedescendant', items[i].id);
        var top = items[i].offsetTop, bottom = top + items[i].offsetHeight;
        if (top < list.scrollTop) list.scrollTop = top;
        else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
      }
    }
    function open() {
      if (!list.hidden) return;
      document.querySelectorAll('.sel.open').forEach(function (w) { if (w !== wrap) w.dispatchEvent(new Event('sel:close')); });
      list.hidden = false;
      wrap.classList.add('open');
      btn.setAttribute('aria-expanded', 'true');
      // если внизу не хватает места, открываем вверх
      var r = btn.getBoundingClientRect();
      wrap.classList.toggle('up', window.innerHeight - r.bottom < Math.min(list.scrollHeight, 280) + 16 && r.top > 300);
      setActive(Math.max(0, select.selectedIndex));
      list.focus();
    }
    function close(focusBtn) {
      if (list.hidden) return;
      list.hidden = true;
      wrap.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
      if (focusBtn) btn.focus();
    }
    function choose(i) {
      if (select.selectedIndex !== i) {
        select.selectedIndex = i;
        select.dispatchEvent(new Event('change', { bubbles: true }));
      }
      render();
      close(true);
    }
    function step(from, dir) {
      for (var i = from + dir; i >= 0 && i < items.length; i += dir) {
        if (!select.options[i].disabled) return i;
      }
      return from;
    }

    btn.addEventListener('click', function () { list.hidden ? open() : close(true); });
    btn.addEventListener('keydown', function (e) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].indexOf(e.key) >= 0) { e.preventDefault(); open(); }
    });
    list.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') { e.preventDefault(); setActive(step(active, 1)); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(step(active, -1)); }
      else if (e.key === 'Home') { e.preventDefault(); setActive(step(-1, 1)); }
      else if (e.key === 'End') { e.preventDefault(); setActive(step(items.length, -1)); }
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); if (active >= 0) choose(active); }
      else if (e.key === 'Escape') { e.preventDefault(); close(true); }
      else if (e.key === 'Tab') { close(false); }
      else if (e.key.length === 1) {
        // поиск по первой букве
        var ch = e.key.toLowerCase();
        for (var k = 1; k <= items.length; k++) {
          var j = (active + k) % items.length;
          if (items[j].textContent.trim().toLowerCase().indexOf(ch) === 0) { setActive(j); break; }
        }
      }
    });
    list.addEventListener('blur', function () { setTimeout(function () { if (!wrap.contains(document.activeElement)) close(false); }, 0); });
    wrap.addEventListener('sel:close', function () { close(false); });
    select.addEventListener('change', render);
    if (select.form) select.form.addEventListener('reset', function () { setTimeout(render, 0); });
    render();
  }

  document.querySelectorAll('select').forEach(enhance);
  document.addEventListener('click', function (e) {
    document.querySelectorAll('.sel.open').forEach(function (w) { if (!w.contains(e.target)) w.dispatchEvent(new Event('sel:close')); });
  });
})();

/* Фильтры применяются сразу после выбора в списке */
document.querySelectorAll('.filters select').forEach(function (s) {
  s.addEventListener('change', function () { s.form.submit(); });
});
