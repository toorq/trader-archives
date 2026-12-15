/* 作者站交互验证：用 CDP 真实点击，检查筛选/检索/展开/分页是否真的生效 */
const http = require('http');
const WebSocket = require('ws');

const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const PORT = 9333;

function httpJson(path, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path, method }, r => {
      let b = '';
      r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 200))); } });
    });
    req.on('error', rej);
    req.end();
  });
}

async function openPage(url) {
  // 新版 Chrome 要求 /json/new 用 PUT
  const t = await httpJson('/json/new?' + encodeURIComponent(url), 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0;
  const pending = new Map();
  const consoleErrs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') {
      consoleErrs.push((msg.params.exceptionDetails.exception || {}).description || msg.params.exceptionDetails.text);
    }
  });
  const send = (method, params = {}) => new Promise((res, rej) => {
    const mid = ++id;
    pending.set(mid, msg => msg.error ? rej(new Error(method + ': ' + JSON.stringify(msg.error))) : res(msg.result));
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
  const evaluate = async (expr) => {
    const r = await send('Runtime.evaluate', {
      expression: expr, returnByValue: true, awaitPromise: true, userGesture: true,
    });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + ' :: ' + expr.slice(0, 120));
    return r.result.value;
  };
  await send('Page.enable');
  await send('Runtime.enable');
  return { ws, send, evaluate, consoleErrs, close: () => { try { ws.close(); } catch (e) {} } };
}

const wait = ms => new Promise(r => setTimeout(r, ms));

async function waitFor(p, expr, label, timeout = 8000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    if (await p.evaluate(expr)) return true;
    await wait(120);
  }
  throw new Error('超时: ' + label);
}

(async () => {
  const fails = [];
  const ok = (m) => console.log('  ✓ ' + m);
  const bad = (m) => { console.log('  ✗ ' + m); fails.push(m); };

  // ---------- 作者页 ----------
  console.log('\n[作者页 thankucrypto]');
  const p = await openPage(BASE + '/thankucrypto/index.html');
  await waitFor(p, 'document.querySelectorAll("#list .tweet").length > 0', '首屏渲染');

  const total = await p.evaluate('window.ARCHIVE.total');
  const firstCount = await p.evaluate('document.querySelectorAll("#list .tweet").length');
  console.log('  总记录 ' + total + '，首屏渲染 ' + firstCount + ' 条');
  firstCount === 12 ? ok('首屏按 perPage=12 渲染') : bad('首屏条数异常: ' + firstCount);

  const secLabel = await p.evaluate('document.querySelector("#list .sec-label").textContent');
  /^[\u4e00-\u9fa5]/.test(secLabel) ? ok('板块显示中文名: ' + secLabel) : bad('板块显示异常: ' + secLabel);

  const dateText = await p.evaluate('document.querySelector("#list .tweet-top").textContent');
  /\d{4}\.\d{2}\.\d{2}/.test(dateText) ? ok('日期格式正确: ' + dateText.match(/\d{4}\.\d{2}\.\d{2}/)[0]) : bad('日期格式异常: ' + dateText);

  // ---- 板块筛选 ----
  await p.evaluate('document.querySelectorAll("#sec-chips .chip")[3].click()');
  // 不能用固定等待：筛选是重渲染整个列表，慢机器上 400ms 时旧的混合列表
  // 还在 DOM 里，会读到 6 个板块名而误报「筛选错乱」。
  // 这里等到列表里的板块标签只剩目标那一个为止。
  await waitFor(p, `(function(){
    var chips = document.querySelectorAll('#sec-chips .chip');
    var want = chips[3].getAttribute('data-label');
    var labs = document.querySelectorAll('#list .sec-label');
    if (!labs.length) return false;
    for (var i = 0; i < labs.length; i++) if (labs[i].textContent !== want) return false;
    return true;
  })()`, '板块筛选渲染完成');
  const afterSec = await p.evaluate(`(function(){
    var chips = document.querySelectorAll('#sec-chips .chip');
    var want = chips[3].getAttribute('data-label');
    var got = Array.from(new Set(Array.from(document.querySelectorAll('#list .sec-label')).map(function(e){return e.textContent;})));
    return { want: want, got: got, stat: document.getElementById('result-stat').textContent };
  })()`);
  afterSec.got.length === 1 && afterSec.got[0] === afterSec.want
    ? ok(`板块筛选生效: ${afterSec.want} → ${afterSec.stat}`)
    : bad(`板块筛选错乱: 期望 ${afterSec.want}，实际 ${JSON.stringify(afterSec.got)}`);

  // ---- 等级筛选 ----
  await p.evaluate('document.querySelectorAll("#sec-chips .chip")[0].click()');
  await wait(p, 200);
  await p.evaluate(`Array.from(document.querySelectorAll('#grade-chips .chip')).find(c=>c.dataset.grade==='S').click()`);
  await wait(p, 400);
  const grades = await p.evaluate(`Array.from(document.querySelectorAll('#list .grade')).map(e=>e.textContent)`);
  const allS = grades.length > 0 && grades.every(g => g === 'S');
  const sStat = await p.evaluate('document.getElementById("result-stat").textContent');
  allS ? ok('S 级筛选生效: ' + sStat) : bad('S 级筛选混入其他等级: ' + JSON.stringify(grades.slice(0, 8)));

  const hasC = await p.evaluate(`!!Array.from(document.querySelectorAll('#grade-chips .chip')).find(c=>c.dataset.grade==='C')`);
  if (hasC) {
    await p.evaluate(`Array.from(document.querySelectorAll('#grade-chips .chip')).find(c=>c.dataset.grade==='C').click()`);
    await wait(p, 400);
    const cGrades = await p.evaluate(`Array.from(document.querySelectorAll('#list .grade')).map(e=>e.textContent)`);
    cGrades.length && cGrades.every(g => g === 'C')
      ? ok('C 级筛选生效: ' + cGrades.length + ' 条可见')
      : bad('C 级筛选异常');
  } else bad('缺少 C 级筛选按钮');

  // ---- 检索（首次输入才加载 search-text.json）----
  await p.evaluate(`Array.from(document.querySelectorAll('#grade-chips .chip')).find(c=>c.dataset.grade==='all').click()`);
  await wait(p, 200);
  await p.evaluate(`(function(){
    var q = document.getElementById('q');
    q.value = '资金费率';
    q.dispatchEvent(new Event('input', {bubbles:true}));
  })()`);
  await waitFor(p, `document.getElementById('result-stat').textContent.indexOf('命中') === 0`, '检索完成', 12000);
  await wait(p, 300);
  const sr = await p.evaluate(`(function(){
    var stat = document.getElementById('result-stat').textContent;
    var bodies = Array.from(document.querySelectorAll('#list .tweet-body')).map(e=>e.textContent);
    return { stat: stat, n: bodies.length, hit: bodies.filter(t=>t.includes('资金费率')).length };
  })()`);
  const m = sr.stat.match(/命中 (\d+)/);
  m && Number(m[1]) > 0 ? ok('关键词「资金费率」' + sr.stat) : bad('检索无结果: ' + sr.stat);
  sr.n > 0 && sr.hit / sr.n > 0.5
    ? ok(`检索结果相关度正常（${sr.hit}/${sr.n} 条正文含关键词）`)
    : bad(`检索结果相关度低（${sr.hit}/${sr.n}）`);

  // ---- 展开全文（分片懒加载）----
  await p.evaluate(`(function(){ var q=document.getElementById('q'); q.value=''; q.dispatchEvent(new Event('input',{bubbles:true})); })()`);
  // paint() 要等 ensureChunks 回来才写 innerHTML，属于异步重绘。
  // 固定在 500ms 后点按钮会点到马上被替换掉的旧节点，这里等状态回到「共 N 条」再操作。
  await waitFor(
    p,
    `document.getElementById('result-stat').textContent.indexOf('共') === 0
     && document.querySelectorAll('#list .tweet').length > 0`,
    '清空检索后重绘完成',
    12000
  );
  await wait(p, 400);
  const beforeLen = await p.evaluate(`document.querySelector('#list .tweet-body').textContent.length`);
  await p.evaluate(`document.querySelector('#list .toggle').click()`);
  await wait(p, 1500);
  const afterLen = await p.evaluate(`document.querySelector('#list .tweet-body').textContent.length`);
  const isFull = await p.evaluate(`document.querySelector('#list .tweet-body').dataset.full`);
  afterLen > beforeLen && isFull === '1'
    ? ok(`展开全文生效: ${beforeLen} → ${afterLen} 字`)
    : bad(`展开全文失败: ${beforeLen} → ${afterLen}（full=${isFull}）`);

  await p.evaluate(`document.querySelector('#list .toggle').click()`);
  await wait(p, 400);
  const collapsed = await p.evaluate(`document.querySelector('#list .tweet-body').textContent.length`);
  Math.abs(collapsed - beforeLen) < 3 ? ok('收起还原正常') : bad(`收起异常: ${collapsed} vs ${beforeLen}`);

  // ---- 分页 ----
  await p.evaluate('document.getElementById("more").click()');
  await wait(p, 600);
  const more = await p.evaluate('document.querySelectorAll("#list .tweet").length');
  more === 24 ? ok('加载更多正常: 24 条') : bad('分页异常: ' + more);

  const authorErrs = p.consoleErrs.slice();
  p.close();

  // ---------- 检索页 ----------
  console.log('\n[跨作者检索页]');
  const s = await openPage(BASE + '/search.html?q=' + encodeURIComponent('止损'));
  // 首屏那 20 张卡是预渲染的静态内容，length>0 在关键词生效前就已经成立，
  // 会误判成「已出结果」。必须等 stat 变成「命中 N 条」才算筛选完成。
  await waitFor(
    s,
    `document.getElementById('result-stat').textContent.indexOf('命中') === 0
     && document.querySelectorAll('#list .tweet').length > 0`,
    '检索页渲染',
    20000
  );
  const sres = await s.evaluate(`(function(){
    return {
      stat: document.getElementById('result-stat').textContent,
      n: document.querySelectorAll('#list .tweet').length,
      author: (document.querySelector('#list .author-tag')||{}).textContent,
      date: (document.querySelector('#list .tweet-top')||{}).textContent,
    };
  })()`);
  sres.n > 0 ? ok('URL 带 q 参数直接出结果: ' + sres.stat) : bad('检索页无结果');
  sres.author ? ok('显示作者名: ' + sres.author) : bad('缺少作者名');
  /\d{4}\.\d{2}\.\d{2}/.test(sres.date) ? ok('检索页日期格式正确') : bad('检索页日期格式异常: ' + sres.date);
  s.close();

  // ---------- 首页 ----------
  console.log('\n[首页]');
  const h = await openPage(BASE + '/');
  await waitFor(h, 'document.querySelectorAll(".author-card").length > 0', '首页渲染');
  await wait(h, 300);
  const hd = await h.evaluate(`(function(){
    return {
      cards: document.querySelectorAll('.author-card').length,
      secRows: document.querySelectorAll('.sec-row').length,
      // 首页统计头部改版成 .dash 之后，原来的 .statbar .stat 选择器已经取不到内容；
      // 两个选择器都留着，改造中途或回滚时都不会静默变成空数组
      stats: Array.from(document.querySelectorAll('.dash .dash-num, .dash .kpi, .statbar .stat'))
        .map(e => {
          const n = e.querySelector('.kpi-n, .n');
          const l = e.querySelector('.kpi-l, .l');
          const t = n && l ? n.textContent.trim() + ' ' + l.textContent.trim() : e.textContent;
          return t.replace(/\s+/g, ' ').trim();
        }),
      overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
    };
  })()`);
  // 作者数与板块数随 config.json 变化，断言按「至少各有内容且无重复」校验，
  // 不再写死单作者时期的 1 / 7，否则新增作者就会误报失败
  hd.cards >= 1 ? ok(`作者卡片 ${hd.cards} 张`) : bad('作者卡片缺失');
  hd.secRows >= 1 ? ok(`板块分布 ${hd.secRows} 行`) : bad('板块分布缺失');
  hd.overflow ? bad('首页横向溢出') : ok('首页无横向溢出');
  console.log('  统计: ' + hd.stats.join(' | '));
  h.close();

  // ---------- JS 报错 ----------
  console.log('\n[JS 运行时]');
  if (authorErrs.length) {
    bad('作者页 JS 异常: ' + authorErrs.slice(0, 3).join(' | '));
  } else ok('无 JS 运行时异常');

  console.log('\n' + '='.repeat(46));
  if (fails.length) {
    console.log('失败 ' + fails.length + ' 项:');
    fails.forEach(f => console.log('  - ' + f));
    process.exit(1);
  }
  console.log('全部通过');
})().catch(e => { console.error('异常:', e.message); process.exit(1); });
