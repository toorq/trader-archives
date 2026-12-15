/* 改版截图：桌面 + 宽屏 + 窄屏，看整体氛围与侧栏。
   用法: node tools/shoot_look.js [输出目录]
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
  let id = 0; const pend = new Map(); const errs = [];
  ws.on('message', m => {
    const o = JSON.parse(m);
    if (o.id && pend.has(o.id)) { pend.get(o.id)(o); pend.delete(o.id); }
    if (o.method === 'Runtime.exceptionThrown') errs.push(o.params.exceptionDetails.text);
  });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  await send('Runtime.enable'); await send('Page.enable');

  const cases = [
    ['home-1440-dark', '/index.html', 1440, 980, 'dark'],
    ['home-1440-light', '/index.html', 1440, 980, 'light'],
    ['author-1440', '/thankucrypto/index.html', 1440, 980, 'dark'],
    ['profile-1440', '/thankucrypto/profile.html', 1440, 980, 'dark'],
    ['search-1440', '/search.html', 1440, 980, 'dark'],
    ['home-390', '/index.html', 390, 844, 'dark'],
    ['home-820', '/index.html', 820, 1180, 'dark'],
  ];

  for (const [name, p, w, h, scheme] of cases) {
    await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: w < 500 });
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: scheme }] });
    await send('Page.navigate', { url: BASE + p });
    await new Promise(r => setTimeout(r, 1400));
    // 等真正的卡片出现，别截到空壳
    for (let i = 0; i < 20; i++) {
      const n = await ev(`document.querySelectorAll('.author-card,.tweet,.prose h2').length`);
      if (n > 0) break;
      await new Promise(r => setTimeout(r, 250));
    }
    const shot = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
    const b64 = shot.result ? shot.result.data : shot.data;
    fs.writeFileSync(path.join(OUT, name + '.png'), Buffer.from(b64, 'base64'));
    const m = await ev(`(() => {
      const d = document.documentElement;
      return { ovf: d.scrollWidth - d.clientWidth, rail: (document.querySelector('.rail')||{}).offsetWidth || 0,
               h1: (document.querySelector('h1')||{}).textContent || '' };
    })()`);
    console.log(`${name.padEnd(18)} ${w}px 溢出=${m.ovf} 侧栏=${m.rail} h1="${(m.h1||'').trim().slice(0,20)}"`);
  }

  errs.length ? console.log('JS 异常: ' + errs.slice(0, 3).join(' | ')) : console.log('无 JS 异常');
  ws.close();
})();
