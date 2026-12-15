/* 氛围量化：改版后不能只靠「看起来还行」。
   把首屏切成若干区域，统计每块的平均亮度与金色像素占比，
   以此判断：
     - 首屏是否有足够的明暗对比（全灰 = 没气氛）
     - 金色是否集中在标题/侧栏/主数字上，而不是满屏乱溅
     - 主体内容区是否仍保持可读的暗底
   用法: node tools/audit_mood.js
*/
const http = require('http');
const fs = require('fs');
const path = require('path');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const OUT = process.env.OUT || path.join(process.cwd(), '_shots');

function httpJson(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method }, r => {
      let b = ''; r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 200))); } });
    });
    req.on('error', rej); req.end();
  });
}

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const t = await httpJson('/json/new?about:blank', 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map();
  ws.on('message', m => { const o = JSON.parse(m); if (o.id && pend.has(o.id)) { pend.get(o.id)(o); pend.delete(o.id); } });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  await send('Runtime.enable'); await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 980, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: BASE + '/index.html' });
  await new Promise(r => setTimeout(r, 1600));
  for (let i = 0; i < 20; i++) {
    const n = await ev(`document.querySelectorAll('.author-card').length`);
    if (n > 0) break;
    await new Promise(r => setTimeout(r, 250));
  }

  const box = await ev(`(() => {
    const q = (s) => { const e = document.querySelector(s); if (!e) return null;
      const b = e.getBoundingClientRect(); return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) }; };
    return {
      rail: q('.rail'), hero: q('.hero'), h1: q('h1'), dash: q('.dash'),
      ticker: q('.ticker'), grid: q('.author-grid'), qr: q('.rail-donate img'),
    };
  })()`);

  const clamp = (b) => b && b.w > 0 && b.h > 0 ? { ...b, h: Math.min(b.h, 980 - b.y) } : null;

  const regions = [
    ['左侧栏', clamp(box.rail)],
    ['首屏头版', clamp(box.hero)],
    ['头版大标', clamp(box.h1)],
    ['统计面板', clamp(box.dash)],
    ['跑马灯', clamp(box.ticker)],
    ['侧栏二维码', clamp(box.qr)],
    ['作者卡片区', clamp(box.grid)],
  ];

  console.log('区域            平均亮度  金色占比  暗部占比  说明');
  for (const [name, r] of regions) {
    if (!r) { console.log(`${name.padEnd(14)}  —  (元素不存在)`); continue; }
    const shot = await send('Page.captureScreenshot', {
      format: 'png', clip: { x: r.x, y: r.y, width: r.w, height: r.h, scale: 1 },
    });
    const b64 = shot.result ? shot.result.data : shot.data;
    const st = await ev(`(() => new Promise(res => {
      const img = new Image();
      img.onload = () => {
        const c = document.createElement('canvas');
        c.width = img.width; c.height = img.height;
        const x = c.getContext('2d'); x.drawImage(img, 0, 0);
        const dd = x.getImageData(0, 0, c.width, c.height).data;
        let sum = 0, n = 0, gold = 0, dark = 0;
        for (let i = 0; i < dd.length; i += 4) {
          const R = dd[i], G = dd[i+1], B = dd[i+2];
          const lum = (R * .299 + G * .587 + B * .114);
          sum += lum; n++;
          if (lum < 40) dark++;
          if (R > 110 && G > 70 && B < R * 0.72 && R - B > 40) gold++;
        }
        res({ lum: +(sum / n).toFixed(1), gold: +(gold / n * 100).toFixed(1), dark: +(dark / n * 100).toFixed(1) });
      };
      img.src = 'data:image/png;base64,${b64}';
    }))()`);
    console.log(`${name.padEnd(14)} ${String(st.lum).padStart(7)}  ${String(st.gold).padStart(7)}%  ${String(st.dark).padStart(7)}%`);
  }

  console.log('\n判读标准：头版大标金色 >8% 且平均亮度 >90 才算「有金属感」；');
  console.log('          作者卡片区暗部 >60% 说明正文底仍是深色（没被金色污染）。');
  ws.close();
})();
