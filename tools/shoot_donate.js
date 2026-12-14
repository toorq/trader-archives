/* 截取捐助模块展开态，并验证二维码在截图里真的渲染出了黑白模块。
   依赖：本机 8000 端口静态服务 + 9333 CDP。
   node tools/shoot_donate.js
*/
const http = require('http');
const fs = require('fs');
const WebSocket = require('ws');

const PORT = 9333;
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const OUT = process.env.OUT || 'C:/Users/tq/AppData/Local/Temp/shots2';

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
  for (const [name, path, w] of [['donate-dark', '/index.html', 1180], ['donate-light', '/index.html', 1180]]) {
    const t = await httpJson('/json/new?about:blank', 'PUT');
    const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
    await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
    let id = 0; const pend = new Map();
    ws.on('message', m => { const o = JSON.parse(m); if (o.id && pend.has(o.id)) { pend.get(o.id)(o); pend.delete(o.id); } });
    const send = (m, p) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p })); });
    const ev = async (e) => {
      const r = await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true });
      return r.result && r.result.result ? r.result.result.value : undefined;
    };
    await send('Runtime.enable'); await send('Page.enable');
    await send('Emulation.setDeviceMetricsOverride', { width: w, height: 900, deviceScaleFactor: 2, mobile: false });
    if (name.includes('light')) {
      await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: 'light' }] });
    }
    await send('Page.navigate', { url: BASE + path });
    await new Promise(r => setTimeout(r, 1000));
    // 展开捐助并滚到它
    await ev(`(() => {
      const det = document.querySelector('footer details.donate');
      det.open = true;
      det.scrollIntoView({ block: 'center' });
      return new Promise(r => setTimeout(r, 500));
    })()`);
    await new Promise(r => setTimeout(r, 600));

    // 只截捐助模块本身。
    // clip 用的是「页面绝对坐标」，而 getBoundingClientRect 给的是视口坐标，
    // 必须补上 scrollX/scrollY，否则截到的是别的位置（页脚被滚到底时整个偏掉）。
    const box = await ev(`(() => {
      const det = document.querySelector('footer details.donate');
      const r = det.getBoundingClientRect();
      return {
        x: Math.round(r.x + scrollX), y: Math.round(r.y + scrollY),
        width: Math.round(r.width), height: Math.round(r.height),
        viewX: Math.round(r.x), viewY: Math.round(r.y), scrollY: Math.round(scrollY),
      };
    })()`);
    console.log(`  ${name} 视口坐标(${box.viewX},${box.viewY}) + scrollY=${box.scrollY} → 绝对(${box.x},${box.y})`);
    const shot = await send('Page.captureScreenshot', {
      format: 'png',
      clip: { x: box.x, y: box.y, width: box.width, height: box.height, scale: 2 },
      captureBeyondViewport: true,
    });
    // send() 解析的是整条 CDP 消息，data 在 result 里
    const b64 = shot.result ? shot.result.data : shot.data;
    if (!b64) { console.log(`${name}: 截图失败`, JSON.stringify(shot).slice(0, 300)); ws.close(); continue; }
    fs.writeFileSync(`${OUT}/${name}.png`, Buffer.from(b64, 'base64'));
    console.log(`${name}: ${box.width}x${box.height} → ${OUT}/${name}.png`);
    ws.close();
    await httpJson('/json/close/' + t.id, 'PUT').catch(() => {});
  }
  process.exit(0);
})();
