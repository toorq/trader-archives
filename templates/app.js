/* 作者站交互：筛选 / 检索 / 分页 / 展开全文（三层懒加载） */
(function () {
  var A = window.ARCHIVE;
  if (!A) return;

  var state = { sec: 'all', grade: 'all', q: '', page: 1 };
  var listEl = document.getElementById('list');
  var emptyEl = document.getElementById('empty');
  var moreEl = document.getElementById('more');
  var qEl = document.getElementById('q');
  var statEl = document.getElementById('result-stat');
  var secLabels = A.labels || [];       // 板块显示名，下标与记录里的 s 对应
  var secKeys = A.secs || [];           // 板块原始 key，分片文件名要用它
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

  // ---- 检索正文：用户第一次输入才下载，普通浏览完全不碰 ----
  var searchText = null;
  var searchLoading = null;

  function loadSearchText() {
    if (searchText) return Promise.resolve(searchText);
    if (searchLoading) return searchLoading;
    searchLoading = fetch('search-text.json')
      .then(function (r) { return r.json(); })
      .then(function (d) { searchText = d || {}; return searchText; })
      .catch(function () { searchText = {}; return searchText; });
    return searchLoading;
  }

  function haystack(r) {
    var sec = secLabels[r.s] || '';
    if (searchText) {
      var full = searchText[r.i];
      if (full) return full + ' ' + sec + ' ' + (r.t || '');
    }
    // 索引未就绪时先用首屏摘要兜底，避免搜不到就白屏
    return (r.x + ' ' + sec + ' ' + (r.t || '')).toLowerCase();
  }

  function match(r) {
    if (state.sec !== 'all' && r.s !== Number(state.sec)) return false;
    if (state.grade !== 'all' && r.g !== state.grade) return false;
    if (state.q && haystack(r).indexOf(state.q) === -1) return false;
    return true;
  }

  function fmtDate(d) {
    // 索引里存的是 20240115 这种紧凑格式
    if (d && d.length === 8) return d.slice(0, 4) + '.' + d.slice(4, 6) + '.' + d.slice(6);
    return (d || '').replace(/-/g, '.');
  }

  function card(r) {
    var sec = secLabels[r.s] || '';
    var metrics = [];
    if (r.m[0]) metrics.push(fm(r.m[0]) + ' 赞');
    if (r.m[1]) metrics.push(fm(r.m[1]) + ' 阅');
    var topic = r.t ? '<span class="topic-tag">' + esc(r.t) + '</span>' : '';
    var needMore = r.c > 64;
    return (
      '<article class="tweet g-' + r.g + '" data-id="' + r.i + '" data-sec="' + r.s + '">' +
        '<div class="tweet-top">' +
          '<span class="grade ' + r.g + '">' + r.g + '</span>' +
          '<span class="sec-label">' + esc(sec) + '</span>' +
          topic +
          '<span>' + fmtDate(r.d) + '</span>' +
          '<span>' + r.c + ' 字</span>' +
        '</div>' +
        '<div class="tweet-body clamped">' + esc(r.x) + '</div>' +
        '<div class="tweet-foot">' +
          '<span class="metrics">' + metrics.map(function (m) { return '<span>' + m + '</span>'; }).join('') + '</span>' +
          '<span class="spacer"></span>' +
          (needMore ? '<button class="toggle" data-act="expand">展开全文</button>' : '') +
        '</div>' +
      '</article>'
    );
  }

  function paint() {
    if (!ready) return;
    var rows = records.filter(match);
    var show = rows.slice(0, state.page * A.perPage);
    listEl.innerHTML = show.map(card).join('');
    emptyEl.style.display = rows.length ? 'none' : 'block';
    moreEl.style.display = rows.length > show.length ? 'inline-block' : 'none';
    moreEl.textContent = '加载更多（剩余 ' + (rows.length - show.length) + '）';
    if (statEl) {
      statEl.textContent = (state.q || state.grade !== 'all' || state.sec !== 'all')
        ? '命中 ' + rows.length + ' / ' + records.length + ' 条'
        : '共 ' + records.length + ' 条';
    }
  }

  function render() {
    if (state.q && !searchText) {
      // 有查询词但检索正文还没到，先等它，再渲染
      listEl.innerHTML = '<div class="empty">正在载入检索索引…</div>';
      loadSearchText().then(paint);
      return;
    }
    paint();
  }

  // ---- 全文分片：只拉当前板块的分片，命中即缓存 ----
  var shardIndex = null;
  var shardCache = {};

  function loadShardIndex() {
    if (shardIndex) return Promise.resolve(shardIndex);
    return fetch('shard-index.json')
      .then(function (r) { return r.json(); })
      .then(function (d) { shardIndex = d; return d; })
      .catch(function () { return null; });
  }

  function findText(section, id) {
    return loadShardIndex().then(function (idx) {
      if (!idx) return null;
      var names = idx[section] || [];
      for (var n = 0; n < names.length; n++) {
        if (shardCache[names[n]] && shardCache[names[n]][id] !== undefined) {
          return shardCache[names[n]][id];
        }
      }
      var i = 0;
      function step() {
        if (i >= names.length) return null;
        var name = names[i++];
        if (shardCache[name]) return step();
        return fetch('data/' + name)
          .then(function (r) { return r.json(); })
          .then(function (d) {
            shardCache[name] = d;
            return d[id] !== undefined ? d[id] : step();
          })
          .catch(function () { return null; });
      }
      return step();
    });
  }

  listEl.addEventListener('click', function (e) {
    var btn = e.target.closest('[data-act="expand"]');
    if (!btn) return;
    var article = btn.closest('.tweet');
    var body = article.querySelector('.tweet-body');
    if (body.dataset.full === '1') {
      body.classList.add('clamped');
      body.textContent = body.dataset.excerpt;
      body.dataset.full = '0';
      btn.textContent = '展开全文';
      return;
    }
    body.dataset.excerpt = body.textContent;
    btn.textContent = '加载中…';
    var key = secKeys[Number(article.dataset.sec)] || article.dataset.sec;
    findText(key, article.dataset.id).then(function (text) {
      if (text) {
        body.textContent = text;
        body.classList.remove('clamped');
        body.dataset.full = '1';
        btn.textContent = '收起';
      } else {
        btn.textContent = '展开全文';
      }
    });
  });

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
  bindChips('sec-chips', 'sec');
  bindChips('grade-chips', 'grade');

  if (qEl) {
    qEl.addEventListener('input', function () {
      state.q = qEl.value.trim().toLowerCase();
      state.page = 1;
      render();
    });
    // 聚焦时预取，等真正敲字时索引已就位
    qEl.addEventListener('focus', function () { loadSearchText(); }, { once: true });
  }

  moreEl.addEventListener('click', function () {
    state.page += 1;
    paint();
  });

  // ---- 启动：首屏只拉一份轻量摘要索引 ----
  if (listEl) listEl.innerHTML = '<div class="empty">正在加载索引…</div>';
  fetch('list-index.json')
    .then(function (r) { return r.json(); })
    .then(function (d) {
      records = d.records || [];
      if (d.labels) secLabels = d.labels;
      // shard-index 的键是板块原始 key，摘要里只有下标，这里补回映射
      window.ARCHIVE.secKeys = d.secs || [];
      ready = true;
      paint();
    })
    .catch(function () {
      if (listEl) listEl.innerHTML = '<div class="empty">索引加载失败，请刷新重试</div>';
    });

  qEl && qEl.focus && 0; // 不自动聚焦，避免移动端键盘弹出
})();
