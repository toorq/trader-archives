/* 总站跨作者检索：索引从外部 JSON 懒加载，不再内联进 HTML */

(function () {
  var state = { q: '', author: 'all', grade: 'all', page: 1 };
  var PER_PAGE = 20;
  var listEl = document.getElementById('list');
  var emptyEl = document.getElementById('empty');
  var moreEl = document.getElementById('more');
  var qEl = document.getElementById('q');
  var statEl = document.getElementById('result-stat');
  var records = [];
  var ready = false;

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }

  function fm(n) {
    if (n >= 1000000) return (n / 1000000).toFixed(1) + 'M';
    if (n >= 1000) return (n / 1000).toFixed(1) + 'K';
    return String(n);
  }

  function match(r) {
    if (state.author !== 'all' && r.a !== state.author) return false;
    if (state.grade !== 'all' && r.g !== state.grade) return false;
    if (state.q && r.h.indexOf(state.q) === -1) return false;
    return true;
  }

  function fmtDate(d) {
    if (d && d.length === 8) return d.slice(0, 4) + '.' + d.slice(4, 6) + '.' + d.slice(6);
    return (d || '').slice(0, 10).replace(/-/g, '.');
  }

  function card(r) {
    return (
      '<article class="tweet g-' + r.g + '">' +
        '<div class="tweet-top">' +
          '<a class="author-tag" href="' + r.a + '/index.html">' + esc(r.n) + '</a>' +
          '<span class="grade ' + r.g + '">' + r.g + '</span>' +
          '<span class="sec-label">' + esc(r.l) + '</span>' +
          (r.t ? '<span class="topic-tag">' + esc(r.t) + '</span>' : '') +
          '<span>' + fmtDate(r.d) + '</span>' +
        '</div>' +
        '<div class="tweet-body clamped">' + esc(r.x) + '</div>' +
        '<div class="tweet-foot">' +
          '<span class="metrics"><span>' + fm(r.m[0]) + ' 赞</span>' +
          (r.m[1] ? '<span>' + fm(r.m[1]) + ' 阅</span>' : '') + '</span>' +
          '<span class="spacer"></span>' +
          '<a href="' + r.a + '/index.html">进入该站 →</a>' +
          (r.u ? '<a href="' + r.u + '" target="_blank" rel="noopener noreferrer">原文 ↗</a>' : '') +
        '</div>' +
      '</article>'
    );
  }

  function render() {
    if (!ready) return;
    var rows = records.filter(match);
    var show = rows.slice(0, state.page * PER_PAGE);
    listEl.innerHTML = show.map(card).join('');
    emptyEl.style.display = rows.length ? 'none' : 'block';
    moreEl.style.display = rows.length > show.length ? 'inline-block' : 'none';
    moreEl.textContent = '加载更多（剩余 ' + (rows.length - show.length) + '）';
    statEl.textContent = (state.q || state.grade !== 'all' || state.author !== 'all')
      ? '命中 ' + rows.length + ' 条'
      : '共 ' + rows.length + ' 条';
  }

  function bindChips(id, key) {
    var box = document.getElementById(id);
    if (!box) return;
    box.addEventListener('click', function (e) {
      var chip = e.target.closest('.chip');
      if (!chip) return;
      box.querySelectorAll('.chip').forEach(function (c) { c.classList.remove('on'); });
      chip.classList.add('on');
      state[key] = chip.dataset[key];
      state.page = 1;
      render();
    });
  }
  bindChips('author-chips', 'author');
  bindChips('grade-chips', 'grade');

  qEl.addEventListener('input', function () {
    state.q = qEl.value.trim().toLowerCase();
    state.page = 1;
    render();
  });

  moreEl.addEventListener('click', function () {
    state.page += 1;
    render();
  });

  var init = new URLSearchParams(location.search).get('q');
  if (init) {
    qEl.value = init;
    state.q = init.toLowerCase();
  }

  listEl.innerHTML = '<div class="empty">正在加载索引…</div>';
  fetch('search-index.json')
    .then(function (r) { return r.json(); })
    .then(function (d) {
      records = d.records || [];
      ready = true;
      render();
    })
    .catch(function () {
      listEl.innerHTML = '<div class="empty">索引加载失败</div>';
    });

  qEl.focus();
})();

