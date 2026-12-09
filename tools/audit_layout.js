/* 布局几何审计：不靠看图，直接量盒模型。
   关注四类问题：
   1) 文本被裁切（scrollHeight > clientHeight 且有 overflow hidden）
   2) 元素越界（right 超出容器右边界）
   3) 高度塌陷（预期有内容的块高度接近 0）
   4) 字号/行高不合法（中文正文行高 < 1.6 会显挤）
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = 9333;
const BASE = process.env.BASE || 'http://127.0.0.1:8000/build';

function httpJson(path, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path, method }, r => {
      let b = '';
      r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 300))); } });
    });
    req.on('error', rej);
    req.end();
  });
}

async function page(url, width, height) {
  const t = await httpJson('/json/new?' + encodeURIComponent(url), 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pending = new Map();
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
  });
  const send = (method, params = {}) => new Promise((res, rej) => {
    const mid = ++id;
    pending.set(mid, msg => msg.error ? rej(new Error(method + ':' + JSON.stringify(msg.error))) : res(msg.result));
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
  const evaluate = async expr => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text);
    return r.result.value;
  };
  await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 500 });
  await new Promise(r => setTimeout(r, 700));
  return { evaluate, close: () => { ws.close(); httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

const AUDIT = `(() => {
  const out = { issues: [], metrics: {} };
  const rect = el => { const r = el.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), r: Math.round(r.right), b: Math.round(r.bottom) }; };

  // 1) 文本裁切
  for (const el of document.querySelectorAll('.dash *, .prose *, .author-card *')) {
    const cs = getComputedStyle(el);
    if (cs.overflow === 'hidden' || cs.overflowY === 'hidden') {
      if (el.scrollHeight > el.clientHeight + 1 && el.textContent.trim()) {
        out.issues.push('裁切 ' + (el.className || el.tagName) + ' ' + el.scrollHeight + '>' + el.clientHeight);
      }
    }
  }

  // 2) 统计头部几何
  const dash = document.querySelector('.dash');
  if (dash) {
    const dr = rect(dash);
    out.metrics.dash = dr;
    for (const sel of ['.dash-main', '.dash-kpis', '.dash-charts']) {
      const el = dash.querySelector(sel);
      if (!el) { out.issues.push('缺块 ' + sel); continue; }
      const r = rect(el);
      out.metrics[sel] = r;
      if (r.r > dr.r + 1) out.issues.push(sel + ' 右侧越界 ' + r.r + '>' + dr.r);
      if (r.h < 10) out.issues.push(sel + ' 高度塌陷 ' + r.h);
    }
    // KPI 数量与换行
    const kpis = [...dash.querySelectorAll('.kpi')].map(k => ({ t: k.querySelector('.kpi-n').textContent.trim(), ...rect(k) }));
    out.metrics.kpis = kpis;
    const rows = new Set(kpis.map(k => k.y)).size;
    out.metrics.kpiRows = rows;
    // KPI 文字是否溢出自身盒子
    for (const k of kpis) {
      const n = dash.querySelectorAll('.kpi')[kpis.indexOf(k)].querySelector('.kpi-n');
      if (n.scrollWidth > n.clientWidth + 1) out.issues.push('KPI数字溢出 "' + k.t + '"');
    }
    // 年份柱：高度与标签是否重叠
    const cols = [...dash.querySelectorAll('.ycol')].map(c => ({ t: c.title, y: rect(c), bar: rect(c.querySelector('.ytrack span')), label: rect(c.querySelector('i')) }));
    out.metrics.years = cols.map(c => c.bar.h);
    for (const c of cols) {
      if (c.bar.b > c.label.y + 1) out.issues.push('年份柱与标签重叠 ' + c.t);
      if (c.bar.h < 2) out.issues.push('年份柱高度过小 ' + c.t + ' = ' + c.bar.h);
    }
    // 分级条总宽是否等于容器
    const gb = dash.querySelector('.gbar');
    if (gb) {
      const segs = [...gb.querySelectorAll('span')];
      const sum = segs.reduce((s, x) => s + x.getBoundingClientRect().width, 0);
      out.metrics.gbarSum = Math.round(sum); out.metrics.gbarW = Math.round(gb.getBoundingClientRect().width);
      if (Math.abs(sum - gb.getBoundingClientRect().width) > segs.length * 2) {
        out.issues.push('分级条宽度不闭合 ' + Math.round(sum) + ' vs ' + Math.round(gb.getBoundingClientRect().width));
      }
    }
  }

  // 3) 正文排版
  const prose = document.querySelector('.prose');
  if (prose) {
    const pr = rect(prose);
    out.metrics.prose = pr;
    const p = prose.querySelector('p');
    if (p) {
      const cs = getComputedStyle(p);
      const lh = parseFloat(cs.lineHeight) / parseFloat(cs.fontSize);
      out.metrics.pFont = cs.fontSize; out.metrics.pLine = lh.toFixed(2);
      if (lh < 1.6) out.issues.push('正文行高偏小 ' + lh.toFixed(2));
      // 行长：中文一行 36-48 字较舒适
      const cpl = Math.round(pr.w / parseFloat(cs.fontSize));
      out.metrics.charsPerLine = cpl;
      if (cpl > 52) out.issues.push('每行字数过多 ' + cpl);
    }
    // 各级标题与上一段的间距
    const h2 = prose.querySelector('h2');
    if (h2) out.metrics.h2 = rect(h2);
    // 引用块左右排列
    const bqs = [...prose.querySelectorAll('blockquote')].map(b => rect(b).w);
    out.metrics.bqW = bqs.slice(0, 3);
    if (bqs.some(w => w > pr.w)) out.issues.push('引用块超宽');
  }

  // 4) 页面对称性：主内容是否水平居中
  //    注意用 clientWidth 而不是 innerWidth——窗口 1280 时滚动条占 15px，
  //    用 innerWidth 比会把「本来就居中」误判成左偏。
  const wrap = document.querySelector('.wrap');
  if (wrap) {
    const wr = rect(wrap);
    const vw = document.documentElement.clientWidth;
    const left = wr.x, right = vw - wr.r;
    out.metrics.gutter = [left, right];
    if (Math.abs(left - right) > 2) out.issues.push('主容器不居中 L' + left + ' R' + right);
  }

  out.metrics.docW = document.documentElement.scrollWidth;
  out.metrics.winW = window.innerWidth;
  if (document.documentElement.scrollWidth > window.innerWidth + 1) out.issues.push('横向滚动条');
  return out;
})()`;

(async () => {
  const targets = [
    ['home 1280', `${BASE}/index.html`, 1280, 1200],
    ['home 390', `${BASE}/index.html`, 390, 1200],
    ['home 768', `${BASE}/index.html`, 768, 1200],
    ['profile 1280', `${BASE}/thankucrypto/profile.html`, 1280, 1200],
    ['profile 390', `${BASE}/thankucrypto/profile.html`, 390, 1200],
    ['system 1280', `${BASE}/thankucrypto/system.html`, 1280, 1200],
    ['system 390', `${BASE}/thankucrypto/system.html`, 390, 1200],
    ['system2 1280', `${BASE}/web3feng/system.html`, 1280, 1200],
    ['aleabito-profile 1280', `${BASE}/aleabitoreddit/profile.html`, 1280, 1200],
    ['aleabito-profile 390', `${BASE}/aleabitoreddit/profile.html`, 390, 1200],
    ['aleabito-system 1280', `${BASE}/aleabitoreddit/system.html`, 1280, 1200],
  ];
  for (const [name, url, w, h] of targets) {
    const p = await page(url, w, h);
    const r = await p.evaluate(AUDIT);
    console.log(`\n=== ${name} ===  ${r.issues.length ? '' : 'OK'}`);
    if (r.issues.length) r.issues.forEach(i => console.log('  ! ' + i));
    const m = r.metrics;
    if (m.dash) console.log(`  dash ${m.dash.w}×${m.dash.h}  kpi行数=${m.kpiRows || '-'}  分级条 ${m.gbarSum}/${m.gbarW}`);
    if (m.kpis) console.log('  KPI:', m.kpis.map(k => `${k.t}(${k.w}×${k.h})`).join(' '));
    if (m.years) console.log('  年份柱高:', m.years.join(','));
    if (m.prose) console.log(`  正文宽${m.prose.w} 字号${m.pFont} 行高${m.pLine} 每行约${m.charsPerLine}字 引用宽${m.bqW.join('/')}`);
    if (m.gutter) console.log(`  左右留白 ${m.gutter[0]} / ${m.gutter[1]}   文档宽 ${m.docW} / 窗口 ${m.winW}`);
    p.close();
  }
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
