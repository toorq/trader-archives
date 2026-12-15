/* 把截图转成 ASCII 结构图，用来看大块版面是否成立（而不是看颜色细节）。
   用法: node tools/ascii_shot.js <png> [cols]
*/
const fs = require('fs');
const path = require('path');
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);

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
  const file = path.resolve(process.argv[2]);
  const cols = Number(process.argv[3] || 100);
  const b64 = fs.readFileSync(file).toString('base64');

  const t = await httpJson('/json/new?about:blank', 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map();
  ws.on('message', m => { const o = JSON.parse(m); if (o.id && pend.has(o.id)) { pend.get(o.id)(o); pend.delete(o.id); } });
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  await send('Runtime.enable');

  const out = await (async () => {
    const r = await send('Runtime.evaluate', {
      expression: `new Promise(res => {
        const img = new Image();
        img.onload = () => {
          const c = document.createElement('canvas');
          c.width = img.width; c.height = img.height;
          const x = c.getContext('2d');
          x.drawImage(img, 0, 0);
          const dd = x.getImageData(0, 0, c.width, c.height).data;
          const COLS = ${cols};
          const rows = Math.round(COLS * c.height / c.width * 0.47);
          const ramp = ' .:-=+*#%@';
          let o = '';
          for (let ry = 0; ry < rows; ry++) {
            for (let rx = 0; rx < COLS; rx++) {
              const px = Math.floor((rx + .5) / COLS * c.width);
              const py = Math.floor((ry + .5) / rows * c.height);
              let sum = 0, n = 0;
              // 2x2 超采样，避免细线（1px 边框）在缩略时整条丢失
              for (let oy = 0; oy < 2; oy++) for (let ox = 0; ox < 2; ox++) {
                const sx = Math.min(c.width - 1, px + ox), sy = Math.min(c.height - 1, py + oy);
                const i = (sy * c.width + sx) * 4;
                sum += (dd[i] * 0.35 + dd[i+1] * 0.45 + dd[i+2] * 0.2) / 255; n++;
              }
              o += ramp[Math.min(ramp.length - 1, Math.floor(sum / n * ramp.length))];
            }
            o += '\\n';
          }
          res(o);
        };
        img.src = 'data:image/png;base64,${b64}';
      })`,
      returnByValue: true, awaitPromise: true,
    });
    return r.result.result.value;
  })();

  console.log(out);
  ws.close();
})();
