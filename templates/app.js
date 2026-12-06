/* 作者站交互：筛选 / 检索 / 分页 / 展开全文
 *
 * 数据分四层，按需加载：
 *   window.ARCHIVE.rows + .boot  首屏内联（index.html 一次请求就够），
 *                                .rows 是元数据列式数组，.boot 是第一块摘要
 *   ex/<n>.json       摘要分块，每块 200 条 ~14KB，翻页才取后续块
 *   data/*.json       全文分片，点展开才拉
 *   search-text.json  检索正文，首次输入关键词才拉
 *
 * 为什么首屏要内联：实测同一条 GitHub Pages 连接在这台机器上耗时
 * 在 1.1s–40s 之间抖动，接管握手的是代理，抖动来自链路本身。
 * 首屏原本要串行 4 次往返（HTML → CSS/JS → list-index → ex/0），
 * 合并成 1 次后 gzip 总量不变（约 87 KB），但撞上慢连接的机会少了 4 倍。
 * list-index.json / ex/0.json 仍然生成，作为内联失败时的兜底。
 */
(function () {
  var A = window.ARCHIVE;
  if (!A) return;

  var state = { sec: 'all', grade: 'all', q: '', page: 1 };
  var listEl = document.getElementById('list');
  var emptyEl = document.getElementById('empty');
  var moreEl = document.getElementById('more');
  var qEl = document.getElementById('q');
  var statEl = document.getElementById('result-stat');

  var secLabels = A.labels || [];
  var recs = [];            // 元数据行，列顺序见 COLS
  var exData = {};          // 摘要块缓存：块号 -> [ [摘要, 话题], ... ]
  var exPending = {};       // 正在拉取的块
  var ready = false;

  // 与 pipeline/shards.py 的 META_COLS 保持一致
  var C_ID = 0, C_GRADE = 1, C_SEC = 2, C_DATE = 3, C_CHARS = 4, C_LIKES = 5, C_VIEWS = 6;
  var CHUNK = A.chunkSize || 200;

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

  function fmtDate(d) {
    return d && d.length === 8 ? d.slice(0, 4) + '.' + d.slice(4, 6) + '.' + d.slice(6) : (d || '');
  }

  // ---- 摘要分块：按需加载，块号 = 下标 / CHUNK ----
  function loadChunk(n) {
    if (exData[n]) return Promise.resolve(exData[n]);
    if (exPending[n]) return exPending[n];
    exPending[n] = fetch('ex/' + n + '.json')
      .then(function (r) { return r.json(); })
      .then(function (d) { exData[n] = d.items || []; return exData[n]; })
      .catch(function () { exData[n] = []; return exData[n]; });
    return exPending[n];
  }

  // 保证这批记录对应的摘要块都已加载。
  // 注意：不能只加载前 N 块——检索命中会散落在各个块里，
  // 必须按实际下标所在块号去取，否则命中行的摘要会是空的。
  function ensureChunks(pairs) {
    var need = {};
    for (var i = 0; i < pairs.length; i++) {
      need[Math.floor(pairs[i][1] / CHUNK)] = true;
    }
    var jobs = [];
    for (var k in need) if (need.hasOwnProperty(k)) jobs.push(loadChunk(Number(k)));
    return Promise.all(jobs);
  }

  function exOf(idx) {
    var chunk = exData[Math.floor(idx / CHUNK)];
    if (!chunk) return null;
    return chunk[idx % CHUNK] || null;
  }

  // ---- 检索正文：用户第一次输入才下载 ----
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

  function haystack(row, idx) {
    var id = row[C_ID];
    var sec = secLabels[row[C_SEC]] || '';
    if (searchText && searchText[id]) return searchText[id] + ' ' + sec.toLowerCase();
    // 检索正文未就绪时用摘要兜底，避免完全搜不到
    var ex = exOf(idx);
    return ((ex ? ex[0] : '') + ' ' + sec).toLowerCase();
  }

  function match(row, idx) {
    if (state.sec !== 'all' && row[C_SEC] !== Number(state.sec)) return false;
    if (state.grade !== 'all' && row[C_GRADE] !== state.grade) return false;
    if (state.q && haystack(row, idx).indexOf(state.q) === -1) return false;
    return true;
  }

  function card(row, idx) {
    var ex = exOf(idx) || ['', ''];
    var text = ex[0] || '';
    var topic = ex[1] || '';
    var metrics = [];
    if (row[C_LIKES]) metrics.push(fm(row[C_LIKES]) + ' 赞');
    if (row[C_VIEWS]) metrics.push(fm(row[C_VIEWS]) + ' 阅');
    var needMore = row[C_CHARS] > 64;
    return (
      '<article class="tweet g-' + row[C_GRADE] + '" data-id="' + row[C_ID] + '" data-sec="' + row[C_SEC] + '">' +
        '<div class="tweet-top">' +
          '<span class="grade ' + row[C_GRADE] + '">' + row[C_GRADE] + '</span>' +
          '<span class="sec-label">' + esc(secLabels[row[C_SEC]] || '') + '</span>' +
          (topic ? '<span class="topic-tag">' + esc(topic) + '</span>' : '') +
          '<span>' + fmtDate(row[C_DATE]) + '</span>' +
          '<span>' + row[C_CHARS] + ' 字</span>' +
        '</div>' +
        '<div class="tweet-body clamped">' + esc(text) + '</div>' +
        '<div class="tweet-foot">' +
          '<span class="metrics">' + metrics.map(function (m) { return '<span>' + m + '</span>'; }).join('') + '</span>' +
          '<span class="spacer"></span>' +
          (needMore ? '<button class="toggle" data-act="expand">展开全文</button>' : '') +
        '</div>' +
      '</article>'
    );
  }

  // 当前筛选结果（存 [row, 原始下标]，原始下标用于定位摘要块）
  var filtered = [];

  function paint() {
    if (!ready) return;
    var show = filtered.slice(0, state.page * A.perPage);
    // 统计数字必须和卡片一起更新。之前 statEl 是同步写的、innerHTML 在
    // Promise 里异步写，中间会有一帧「数字已变、卡片还是上一轮」的状态：
    // 用户看到条数跳了但列表没动，快速点击还会点到马上被替换掉的旧节点。
    ensureChunks(show).then(function () {
      listEl.innerHTML = show.map(function (pair) { return card(pair[0], pair[1]); }).join('');
      emptyEl.style.display = filtered.length ? 'none' : 'block';
      moreEl.style.display = filtered.length > show.length ? 'inline-block' : 'none';
      moreEl.textContent = '加载更多（剩余 ' + (filtered.length - show.length) + '）';
      if (statEl) {
        statEl.textContent = (state.q || state.grade !== 'all' || state.sec !== 'all')
          ? '命中 ' + filtered.length + ' / ' + recs.length + ' 条'
          : '共 ' + recs.length + ' 条';
      }
    });
  }

  function render() {
    if (!ready) return;
    if (state.q && !searchText) {
      listEl.innerHTML = '<div class="empty">正在载入检索索引…</div>';
      loadSearchText().then(function () {
        filtered = [];
        for (var i = 0; i < recs.length; i++) if (match(recs[i], i)) filtered.push([recs[i], i]);
        paint();
      });
      return;
    }
    filtered = [];
    for (var i = 0; i < recs.length; i++) if (match(recs[i], i)) filtered.push([recs[i], i]);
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
    var key = A.secs[Number(article.dataset.sec)] || '';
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
    qEl.addEventListener('focus', function () { loadSearchText(); }, { once: true });
  }

  moreEl.addEventListener('click', function () {
    state.page += 1;
    paint();
  });

  // ---- 启动 ----
  // 首屏数据已内联在 window.ARCHIVE 里：rows 是全量元数据，boot 是第 0 块摘要。
  // 只有在内联缺失时才回落到 list-index.json / ex/0.json（老产物或异常情况）。
  function boot() {
    if (A.rows && A.rows.length) {
      recs = A.rows;
      if (A.boot && A.boot.items && A.boot.items.length) {
        exData[0] = A.boot.items;
      }
      ready = true;
      render();
      return;
    }
    if (listEl) listEl.innerHTML = '<div class="empty">正在加载索引…</div>';
    fetch('list-index.json')
      .then(function (r) { return r.json(); })
      .then(function (d) {
        recs = d.rows || [];
        if (d.labels) secLabels = d.labels;
        if (d.chunkSize) CHUNK = d.chunkSize;
        ready = true;
        render();
      })
      .catch(function () {
        if (listEl) listEl.innerHTML = '<div class="empty">索引加载失败，请刷新重试</div>';
      });
  }

  boot();
})();
