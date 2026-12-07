/* 截图 + 溢出检测：改版后不靠肉眼猜排版。
   检查项：
   1) 首页统计头部各块是否溢出容器、数字是否被裁切
   2) 人物志正文是否超宽、目录是否生成
   3) 三个页面有无 JS 异常
   用法：node tools/shoot.js
*/
const http = require('http');
const fs = require('fs');
const WebSocket = require('ws');

const PORT = 9333;
const BASE = process.env.BASE || 'http://127.0.0.1:8000/build';
const OUT = process.env.OUT || '/tmp/shots';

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
  let id = 0;
  const pending = new Map();
  const errs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') {
      errs.push((msg.params.exceptionDetails.exception || {}).description || msg.params.exceptionDetails.text);
    }
    if (msg.method === 'Log.entryAdded' && msg.params.entry.level === 'error') {
      errs.push('log: ' + msg.params.entry.text);
    }
  });
  const send = (method, params = {}) => new Promise((res, rej) => {
    const mid = ++id;
    pending.set(mid, msg => msg.error ? rej(new Error(method + ': ' + JSON.stringify(msg.error))) : res(msg.result));
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
  const evaluate = async expr => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text + ' ' + (r.exceptionDetails.exception || {}).description);
    return r.result.value;
  };
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {
    width, height, deviceScaleFactor: 2, mobile: width < 500,
  });
  await new Promise(r => setTimeout(r, 900));
  return { send, evaluate, errs, close: () => { ws.close(); httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

async function shot(p, name, full) {
  const params = { format: 'png', captureBeyondViewport: !!full };
  const r = await p.send('Page.captureScreenshot', params);
  fs.writeFileSync(`${OUT}/${name}.png`, Buffer.from(r.data, 'base64'));
  return `${OUT}/${name}.png`;
}

const OVERFLOW_PROBE = `(() => {
  const bad = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.position === 'fixed') continue;
    if (el.scrollWidth > el.clientWidth + 2 && cs.overflowX === 'visible') {
      bad.push((el.className || el.tagName) + ' sw=' + el.scrollWidth + ' cw=' + el.clientWidth);
    }
  }
  const de = document.documentElement;
  return {
    hOverflow: de.scrollWidth > de.clientWidth + 1 ? de.scrollWidth + '>' + de.clientWidth : '',
    nodes: bad.slice(0, 8),
  };
})()`;

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const targets = [
    ['home', `${BASE}/index.html`, 1280, 1400],
    ['home-m', `${BASE}/index.html`, 390, 1500],
    ['author', `${BASE}/thankucrypto/index.html`, 1280, 1100],
    ['profile', `${BASE}/thankucrypto/profile.html`, 1280, 3000],
    ['profile-m', `${BASE}/thankucrypto/profile.html`, 390, 2200],
    ['profile2', `${BASE}/dotyyds1234/profile.html`, 1280, 2400],
  ];
  for (const [name, url, w, h] of targets) {
    const p = await page(url, w, h);
    const probe = await p.evaluate(OVERFLOW_PROBE);
    const info = await p.evaluate(`({
      title: document.title,
      toc: document.querySelectorAll('.toc li').length,
      h2: document.querySelectorAll('.prose h2').length,
      paras: document.querySelectorAll('.prose p').length,
      bq: document.querySelectorAll('.prose blockquote').length,
      words: document.querySelectorAll('.prose li').length,
      dash: !!document.querySelector('.dash'),
      profileLink: (document.querySelector('.profile-link')||{}).textContent||'',
      btn: [...document.querySelectorAll('.btn')].map(b=>b.textContent.trim()).join('|'),
    })`);
    const file = await shot(p, name, false);
    console.log(`[${name}] ${info.title} 溢出=${probe.hOverflow || '无'} 坏节点=${probe.nodes.length ? probe.nodes.join(' ; ') : '无'}`);
    console.log(`   目录${info.toc} 小节${info.h2} 段落${info.paras} 引用${info.bq} 列表${info.words} dash=${info.dash} link="${info.profileLink.trim()}" btn="${info.btn}"`);
    if (p.errs.length) console.log('   JS错误:', p.errs.slice(0, 4).join(' || '));
    console.log('   →', file);
    p.close();
  }
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
