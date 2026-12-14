/* 目录锚点校验：可点、跳得准、不被固定顶栏遮挡。
   BASE=http://127.0.0.1:8000 node tools/verify_toc.js [slug]
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const SLUG = process.argv[2] || 'jason60704294';

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok  ' + m); };
const bad = (m) => { fail++; console.log('  FAIL ' + m); };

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
  const t = await httpJson('/json/new?about:blank', 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map(); const errs = [];
  ws.on('message', m => {
    const o = JSON.parse(m);
    if (o.id && pend.has(o.id)) { pend.get(o.id)(o); pend.delete(o.id); }
    if (o.method === 'Runtime.exceptionThrown') errs.push(o.params.exceptionDetails.text);
  });
  const send = (m, p) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method: m, params: p })); });
  const ev = async (e) => {
    const r = await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true });
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  await send('Runtime.enable'); await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: 1265, height: 900, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: `${BASE}/${SLUG}/profile.html` });
  await new Promise(r => setTimeout(r, 1200));

  const info = await ev(`(() => {
    const links = [...document.querySelectorAll('.toc a')];
    const h2s = [...document.querySelectorAll('.prose h2[id]')];
    return {
      n: links.length,
      h2n: h2s.length,
      textOnly: [...document.querySelectorAll('.toc li')].filter(li => !li.querySelector('a')).length,
      hrefs: links.map(a => a.getAttribute('href')),
      first: links[0] ? links[0].textContent.trim().slice(0, 22) : null,
      // 每个链接都要有对应目标，不能有死链
      dangling: links.filter(a => !document.getElementById(a.getAttribute('href').slice(1))).length,
    };
  })()`);
  console.log(`  目录 ${info.n} 项（纯文本 ${info.textOnly} 项）· h2 锚点 ${info.h2n} 个`);
  console.log(`  首项: ${info.first}`);
  info.n > 0 ? ok(`目录条目 ${info.n} 个`) : bad('目录没有条目');
  info.textOnly === 0 ? ok('目录全部可点击') : bad(`${info.textOnly} 项仍是纯文本`);
  info.dangling === 0 ? ok('无死链，全部锚点都能命中') : bad(`${info.dangling} 个锚点找不到目标`);
  info.n === info.h2n ? ok(`目录与 h2 数量一致（${info.n}）`) : bad(`目录 ${info.n} ≠ h2 ${info.h2n}`);

  // 点最后一项：验证滚动到目标、且不被固定顶栏压住
  const res = await ev(`(() => {
    const links = [...document.querySelectorAll('.toc a')];
    const last = links[links.length - 1];
    const hid = last.getAttribute('href').slice(1);
    last.click();
    return new Promise(r => setTimeout(() => {
      const h = document.getElementById(hid);
      const bar = document.querySelector('.topbar');
      r({
        hid,
        headingTop: h ? Math.round(h.getBoundingClientRect().top) : null,
        barH: Math.round(bar.getBoundingClientRect().height),
        hash: location.hash,
        scrolled: Math.round(scrollY),
      });
    }, 800));
  })()`);
  console.log(`  点击末项 → #${res.hid} · 滚动 ${res.scrolled}px · 标题距顶 ${res.headingTop}px · 顶栏 ${res.barH}px`);
  res.hash === '#' + res.hid ? ok('URL hash 已更新') : bad(`hash 未更新（${res.hash}）`);
  res.scrolled > 100 ? ok(`页面确实滚动了 ${res.scrolled}px`) : bad('点击后没有滚动');
  res.headingTop >= res.barH ? ok(`标题未被顶栏遮挡（${res.headingTop} ≥ ${res.barH}）`) : bad(`标题被压住：${res.headingTop} < 顶栏 ${res.barH}`);
  res.headingTop < res.barH + 120 ? ok('标题停在靠近顶部的位置，不是甩到屏幕中间') : bad(`滚动位置过远 ${res.headingTop}px`);

  errs.length ? bad('JS 异常: ' + errs[0]) : ok('无 JS 异常');
  ws.close();
  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})();
