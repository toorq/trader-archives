/* 交易系统总结区块 + 观点模型溯源链接的专项验证。

   查的还是那几件容易翻车的事：
   1. 区块真的渲染出来了（字段数、链接数对得上数据文件）；
   2. 亮/暗两个主题下文字和背景没有糊在一起；
   3. 链接是 <a href> 而不是一段看着像链接的死文字；
   4. 390px 下不横向溢出、网格塌成单列。

   跑之前需要：本地服务在 8000，Chrome 调试端口在 9333。
       BASE=http://127.0.0.1:8000 node tools/verify_systems_ui.js
*/
const http = require('http');
const fs = require('fs');
const path = require('path');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const ROOT = path.resolve(__dirname, '..');

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok  ' + m); };
const bad = (m) => { fail++; console.log('  FAIL ' + m); };

function httpJson(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method }, r => {
      let b = '';
      r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 300))); } });
    });
    req.on('error', rej);
    req.end();
  });
}

async function open(url, width = 1265, height = 900) {
  const t = await httpJson('/json/new?' + encodeURIComponent(url), 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map(); const errs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pend.has(msg.id)) { pend.get(msg.id)(msg); pend.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') errs.push(msg.params.exceptionDetails.text);
  });
  const send = (method, params) => new Promise(r => {
    const i = ++id; pend.set(i, r);
    ws.send(JSON.stringify({ id: i, method, params }));
  });
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 500 });
  await send('Page.navigate', { url });
  await new Promise(r => setTimeout(r, 900));
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  return { ev, errs, close: () => { try { ws.close(); } catch (e) {} } };
}

const sleep = (ms) => new Promise(r => setTimeout(r, ms));

function rgb(s) {
  const m = /rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/.exec(s || '');
  return m ? { r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4] } : null;
}
function lum({ r, g, b }) {
  const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
}
function contrast(fg, bg) {
  const a = lum(fg), b2 = lum(bg);
  return (Math.max(a, b2) + 0.05) / (Math.min(a, b2) + 0.05);
}

(async () => {
  const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, 'config.json'), 'utf8'));
  const systems = JSON.parse(fs.readFileSync(path.join(ROOT, 'content', 'systems.json'), 'utf8'));

  for (const author of cfg.authors) {
    const slug = author.slug;
    const spec = systems[slug];
    if (!spec) { bad(`${slug} 在 systems.json 里没有数据`); continue; }
    console.log(`\n[${slug}]`);

    for (const theme of ['dark', 'light']) {
      const p = await open(`${BASE}/${slug}/index.html`);
      await p.ev(`localStorage.setItem('theme','${theme}');
        if (window.__applyTheme) window.__applyTheme('${theme}');
        else document.documentElement.setAttribute('data-theme','${theme}');`);
      await sleep(450);

      const info = await p.ev(`(() => {
        const sec = document.querySelector('#system');
        if (!sec) return { missing: true };
        const rows = [...sec.querySelectorAll('.sys-row')];
        const links = [...sec.querySelectorAll('a.sys-src')];
        const k = rows[0] && rows[0].querySelector('.sys-k');
        const v = rows[0] && rows[0].querySelector('.sys-v');
        const cs = k ? getComputedStyle(k) : null;
        const vs = v ? getComputedStyle(v) : null;
        const bgOf = (el) => {
          let n = el;
          while (n && n !== document.documentElement) {
            const c = getComputedStyle(n).backgroundColor;
            if (c && c !== 'rgba(0, 0, 0, 0)' && c !== 'transparent') return c;
            n = n.parentElement;
          }
          return getComputedStyle(document.body).backgroundColor;
        };
        const hrefs = links.map(a => a.getAttribute('href'));
        return {
          rows: rows.length,
          links: links.length,
          hrefs,
          blank: links.every(a => a.target === '_blank'),
          kColor: cs && cs.color, kBg: k && bgOf(k),
          vColor: vs && vs.color, vBg: v && bgOf(v),
          overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
          cols: rows[0] ? getComputedStyle(rows[0]).gridTemplateColumns.split(' ').length : 0,
        };
      })()`);

      if (info.missing) { bad(`[${theme}] 页面没有交易系统区块`); p.close(); continue; }

      const expectRows = spec.items.length;
      info.rows === expectRows ? ok(`[${theme}] 字段 ${info.rows} 行`) : bad(`[${theme}] 字段 ${info.rows} 行，应为 ${expectRows}`);

      const expectLinks = spec.items.reduce((n, it) => n + (it.src || []).length, 0);
      info.links === expectLinks ? ok(`[${theme}] 溯源链接 ${info.links} 个`) : bad(`[${theme}] 链接 ${info.links} 个，应为 ${expectLinks}`);

      // 每条链接都必须指向本人，且形如 status/<id>
      const handle = author.handle.replace('@', '');
      const wrong = info.hrefs.filter(h => !h || !h.startsWith(`https://x.com/${handle}/status/`));
      wrong.length === 0 ? ok(`[${theme}] 链接全部指向 @${handle}`) : bad(`[${theme}] ${wrong.length} 条链接归属错误: ${wrong[0]}`);
      info.blank ? ok(`[${theme}] 外链新窗口打开`) : bad(`[${theme}] 部分外链缺少 target=_blank`);

      if (info.overflow) bad(`[${theme}] 页面横向溢出`);
      else ok(`[${theme}] 无横向溢出`);

      const fg = rgb(info.kColor), bg = rgb(info.kBg);
      if (fg && bg) {
        const c = contrast(fg, bg);
        c >= 3 ? ok(`[${theme}] 字段名对比度 ${c.toFixed(1)}:1`) : bad(`[${theme}] 字段名对比度仅 ${c.toFixed(1)}:1`);
      } else bad(`[${theme}] 取不到字段名颜色`);
      const vf = rgb(info.vColor), vb = rgb(info.vBg);
      if (vf && vb) {
        const c = contrast(vf, vb);
        c >= 4.5 ? ok(`[${theme}] 正文对比度 ${c.toFixed(1)}:1`) : bad(`[${theme}] 正文对比度仅 ${c.toFixed(1)}:1`);
      } else bad(`[${theme}] 取不到正文颜色`);

      p.close();
    }

    // 移动端：网格必须塌成单列
    const m = await open(`${BASE}/${slug}/index.html`, 390, 844);
    const mob = await m.ev(`(() => {
      const r = document.querySelector('.sys-row');
      if (!r) return { missing: true };
      return {
        cols: getComputedStyle(r).gridTemplateColumns.split(' ').length,
        overflow: document.documentElement.scrollWidth > window.innerWidth + 1,
      };
    })()`);
    if (mob.missing) bad('[mobile] 没有交易系统区块');
    else {
      mob.cols === 1 ? ok('[mobile] 网格塌成单列') : bad(`[mobile] 仍是 ${mob.cols} 列`);
      mob.overflow ? bad('[mobile] 横向溢出') : ok('[mobile] 无横向溢出');
    }
    m.close();
  }

  // 观点模型的溯源链接：必须可点，且指向本人
  console.log('\n[观点模型溯源]');
  for (const author of cfg.authors) {
    const p = await open(`${BASE}/${author.slug}/index.html`);
    const res = await p.ev(`(() => {
      const links = [...document.querySelectorAll('.model a.src')];
      return {
        n: links.length,
        hrefs: links.map(a => a.getAttribute('href')),
        blank: links.every(a => a.target === '_blank' && /noopener/.test(a.rel)),
      };
    })()`);
    const handle = author.handle.replace('@', '');
    res.n > 0 ? ok(`${author.slug} 观点卡外链 ${res.n} 个`) : bad(`${author.slug} 观点卡没有外链`);
    const wrong = res.hrefs.filter(h => !h || !h.startsWith(`https://x.com/${handle}/status/`));
    wrong.length === 0 ? ok(`${author.slug} 全部指向 @${handle}`) : bad(`${author.slug} ${wrong.length} 条归属错误`);
    res.blank ? ok(`${author.slug} rel=noopener 齐全`) : bad(`${author.slug} 部分链接缺 rel`);
    p.close();
  }

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
