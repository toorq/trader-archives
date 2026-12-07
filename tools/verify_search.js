// 验证总站跨作者检索页
const http = require('http');
const WebSocket = require('ws');

const PORT = 9333;
// 站点地址改成可配置：之前写死 8788，而 run.py --serve 实际监听 8000，
// 脚本永远连不上目标页，四项检查全都报 Uncaught 却被当成了脚本自身的问题。
const SITE = process.env.SITE || 'http://127.0.0.1:8000';
const get = (p) => new Promise((res, rej) => {
  http.get({ host: '127.0.0.1', port: PORT, path: p }, (r) => {
    let b = ''; r.on('data', d => b += d); r.on('end', () => res(JSON.parse(b)));
  }).on('error', rej);
});
const sleep = ms => new Promise(r => setTimeout(r, ms));

(async () => {
  const targets = await get('/json/list');
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl, { perMessageDeflate: false });
  let id = 0; const pending = new Map(); const errors = [];
  const send = (m, p) => new Promise(res => { const i = ++id; pending.set(i, res); ws.send(JSON.stringify({ id: i, method: m, params: p })); });
  ws.on('message', raw => {
    const m = JSON.parse(raw);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); }
    if (m.method === 'Runtime.exceptionThrown') errors.push(m.params.exceptionDetails.text);
    if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') errors.push(m.params.entry.text);
  });
  await new Promise(r => ws.on('open', r));
  await send('Runtime.enable'); await send('Log.enable'); await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 1600, deviceScaleFactor: 1, mobile: false });

  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) return { error: r.exceptionDetails.text };
    return r.result.value;
  };

  const out = {};

  // 1) 首页板块矩阵与检索框
  await send('Page.navigate', { url: SITE + '/' });
  await sleep(1200);
  out.home = await ev(`(() => ({
    sectionRows: document.querySelectorAll('.sec-row').length,
    hasSearchForm: !!document.querySelector('.hero-search'),
    firstSec: (document.querySelector('.sec-name')||{}).textContent,
    barsWidth: [...document.querySelectorAll('.sec-bar span')].slice(0,3).map(s => s.style.width)
  }))()`);

  // 2) 检索页初始状态
  await send('Page.navigate', { url: SITE + '/search.html' });
  await sleep(1300);
  out.searchInitial = await ev(`(() => ({
    cards: document.querySelectorAll('.tweet').length,
    stat: (document.getElementById('result-stat')||{}).textContent,
    authorChips: document.querySelectorAll('#author-chips .chip').length
  }))()`);

  // 3) 跨作者搜索"止损" —— 应命中多位作者
  out.crossAuthor = await ev(`(() => {
    var q = document.getElementById('q');
    q.value = '止损';
    q.dispatchEvent(new Event('input', {bubbles:true}));
    return new Promise(res => setTimeout(() => res({
      cards: document.querySelectorAll('.tweet').length,
      stat: document.getElementById('result-stat').textContent,
      authors: [...new Set([...document.querySelectorAll('.author-tag')].map(a=>a.textContent))]
    }), 200));
  })()`);

  // 4) 叠加等级筛选
  out.gradeFilter = await ev(`(() => {
    var c = [...document.querySelectorAll('#grade-chips .chip')].find(x=>x.textContent.includes('S'));
    c.click();
    return new Promise(res => setTimeout(() => res({
      cards: document.querySelectorAll('.tweet').length,
      grades: [...new Set([...document.querySelectorAll('.tweet .grade')].map(g=>g.textContent.trim()))]
    }), 200));
  })()`);

  // 5) 叠加作者筛选
  out.authorFilter = await ev(`(() => {
    [...document.querySelectorAll('#grade-chips .chip')].find(x=>x.textContent.includes('全部')).click();
    // 取第二个作者 chip（第一个是「全部作者」）。原先写死了演示作者名「阿岩」，
    // 换成真实作者后找不到节点，点 null 直接抛 Uncaught。
    var chips = [...document.querySelectorAll('#author-chips .chip')].filter(x=>x.dataset.author!=='all');
    // out 是脚本侧的变量，页面上下文里取不到，不能在 ev 的闭包里赋值
    if (!chips.length) throw new Error('没有作者筛选 chip');
    chips[0].click();
    return new Promise(res => setTimeout(() => res({
      cards: document.querySelectorAll('.tweet').length,
      authors: [...new Set([...document.querySelectorAll('.author-tag')].map(a=>a.textContent))],
      target: chips[0] ? chips[0].textContent.replace(/\s+/g,' ').trim() : ''
    }), 200));
  })()`);

  // 6) URL 带参进入
  await send('Page.navigate', { url: SITE + '/search.html?q=' + encodeURIComponent('资金费率') });
  await sleep(1300);
  out.urlParam = await ev(`(() => ({
    inputValue: document.getElementById('q').value,
    cards: document.querySelectorAll('.tweet').length,
    stat: document.getElementById('result-stat').textContent
  }))()`);

  // 7) 无结果
  out.noResult = await ev(`(() => {
    var q = document.getElementById('q');
    q.value = 'zzz不可能存在的词zzz';
    q.dispatchEvent(new Event('input', {bubbles:true}));
    return new Promise(res => setTimeout(() => res({
      cards: document.querySelectorAll('.tweet').length,
      emptyShown: getComputedStyle(document.getElementById('empty')).display !== 'none'
    }), 200));
  })()`);

  out.errors = errors;
  console.log(JSON.stringify(out, null, 2));
  ws.close(); process.exit(0);
})().catch(e => { console.error('FAILED', e.message); process.exit(1); });
