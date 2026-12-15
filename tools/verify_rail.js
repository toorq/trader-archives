/* 侧栏巨鳄名册校验。

   核心不是「有没有 12 个链接」，而是：
     1. 名册真的在「全部巨鳄」下面（DOM 顺序与视觉位置）
     2. 当前页面对应的那位高亮，且只有一个高亮（多个高亮 = 不知道自己在哪）
     3. 限高滚动没有把捐助卡挤出首屏（改版的核心目的之一）
     4. 长文页也能正确高亮（profile/system 的 slug 传递最容易漏）
     5. 名字超长被截断而不是换行（换行会让 12 行变 16 行，滚动位置跳）

   用法: BASE=http://127.0.0.1:8000 node tools/verify_rail.js
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok   ' + m); };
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

async function open(url, w = 1440, h = 900) {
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
  await send('Runtime.enable'); await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: w < 500 });
  await send('Page.navigate', { url });
  const ev = async (e) => {
    const r = await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true });
    if (r.result && r.result.exceptionDetails) return undefined;
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  for (let i = 0; i < 40; i++) {
    const n = await ev(`document.querySelectorAll('.railauth a').length`);
    if (n > 0) break;
    await new Promise(r => setTimeout(r, 200));
  }
  return { send, ev, errs, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

const PROBE = `(() => {
  const rail = document.querySelector('.rail');
  const allLink = [...document.querySelectorAll('.raillink > a')].find(a => a.textContent.includes('全部巨鳄'))
                  || document.querySelector('.raillink > a');
  const box = document.querySelector('.railauth');
  const rows = [...document.querySelectorAll('.railauth a')];
  const cur = [...document.querySelectorAll('.railauth a.cur')];
  const qr = document.querySelector('.rail-donate img');
  const donate = document.querySelector('.rail-donate');
  const g = (el) => { const b = el.getBoundingClientRect();
    return { top: Math.round(b.top), bottom: Math.round(b.bottom), h: Math.round(b.height), w: Math.round(b.width) }; };
  return {
    total: rows.length,
    allText: allLink ? allLink.textContent.replace(/\\s+/g,' ').trim() : null,
    allBox: allLink ? g(allLink) : null,
    boxBox: box ? g(box) : null,
    boxH: box ? Math.round(box.getBoundingClientRect().height) : 0,
    scrollH: box ? box.scrollHeight : 0,
    overflowY: box ? getComputedStyle(box).overflowY : null,
    curCount: cur.length,
    curName: cur.length ? cur[0].textContent.replace(/\\s+/g,' ').trim() : null,
    curHref: cur.length ? cur[0].getAttribute('href') : null,
    qrTop: qr ? Math.round(qr.getBoundingClientRect().top) : null,
    qrBottom: qr ? Math.round(qr.getBoundingClientRect().bottom) : null,
    qrVisible: qr ? qr.getBoundingClientRect().bottom <= innerHeight + 1 && qr.getBoundingClientRect().width > 0 : false,
    donateBottom: donate ? Math.round(donate.getBoundingClientRect().bottom) : null,
    vh: innerHeight,
    // 名字是否截断（scrollWidth > clientWidth 说明被 ellipsis 截了，没有换行）
    wrapped: rows.filter(a => { const nm = a.querySelector('.ra-nm');
      return nm && nm.getBoundingClientRect().height > 26; }).length,
    railScrollable: rail ? rail.scrollHeight > rail.clientHeight + 2 : false,
  };
})()`;

(async () => {
  // ---------- 作者页：高亮应落在本页作者 ----------
  console.log('[作者页 · 高亮当前巨鳄]');
  let p = await open(BASE + '/thankucrypto/index.html');
  let d = await p.ev(PROBE);
  d.total === 12 ? ok(`名册 ${d.total} 位巨鳄`) : bad(`名册只有 ${d.total} 位`);
  d.allText && d.allText.includes('全部巨鳄') ? ok(`顶级入口文案已改：${d.allText}`) : bad(`顶级入口仍是「${d.allText}」`);
  d.allText && d.allText.includes('12') ? ok('入口右侧显示总数 12') : bad('入口缺总数');
  // 名册必须在「全部巨鳄」下方：DOM 顺序 + 视觉 top 更大
  d.boxBox && d.allBox && d.boxBox.top >= d.allBox.bottom - 2
    ? ok(`名册位于「全部巨鳄」下方（入口 bottom=${d.allBox.bottom}, 名册 top=${d.boxBox.top}）`)
    : bad(`名册位置不对：入口 bottom=${d.allBox && d.allBox.bottom}, 名册 top=${d.boxBox && d.boxBox.top}`);
  d.curCount === 1 ? ok(`仅一个高亮：${d.curName}`) : bad(`高亮 ${d.curCount} 个（应恰好 1 个）`);
  d.curName && d.curName.includes('熬鹰') ? ok('高亮的是当前页作者') : bad(`高亮错了：${d.curName}`);
  d.overflowY === 'auto' ? ok('名册限高滚动') : bad(`名册 overflow-y=${d.overflowY}`);
  d.qrVisible ? ok(`二维码仍在首屏内（bottom=${d.qrBottom} ≤ ${d.vh}）`) : bad(`二维码被名册挤出首屏（bottom=${d.qrBottom} > ${d.vh}）`);
  d.wrapped === 0 ? ok('长名字全部单行截断，无换行') : bad(`${d.wrapped} 个名字换行了`);
  p.errs.length ? bad('JS 异常: ' + p.errs[0]) : ok('无 JS 异常');
  p.close();

  // ---------- 长文页：slug 传递最容易在这里漏 ----------
  console.log('\n[人物志 / 系统文 · 高亮继承]');
  for (const [label, path, expect] of [
    ['人物志', '/thankucrypto/profile.html', '熬鹰'],
    ['系统文', '/thankucrypto/system.html', '熬鹰'],
    ['另一位作者', '/jason60704294/system.html', '杰森'],
  ]) {
    const q = await open(BASE + path);
    const r = await q.ev(PROBE);
    r.curCount === 1 && r.curName && r.curName.includes(expect)
      ? ok(`${label} 高亮 ${r.curName}`)
      : bad(`${label} 高亮错误：${r.curCount} 个，${r.curName}（应含「${expect}」）`);
    q.close();
  }

  // ---------- 首页 / 检索页：不应有高亮（不在任何一位名下） ----------
  console.log('\n[首页 / 检索页 · 无高亮]');
  for (const [label, path] of [['首页', '/index.html'], ['检索页', '/search.html']]) {
    const q = await open(BASE + path);
    const r = await q.ev(PROBE);
    r.curCount === 0 ? ok(`${label} 无高亮（正确，不属于某位巨鳄）`) : bad(`${label} 却高亮了 ${r.curName}`);
    q.close();
  }

  // ---------- 点击名册能真的换人 ----------
  console.log('\n[交互 · 点名字跳转]');
  p = await open(BASE + '/thankucrypto/index.html');
  const target = await p.ev(`(() => {
    const a = [...document.querySelectorAll('.railauth a')].find(x => !x.classList.contains('cur'));
    return { href: a.getAttribute('href'), name: a.querySelector('.ra-nm').textContent };
  })()`);
  // 点击会在同一标签内跳走，Runtime 上下文会失效，所以点完重新探测
  await p.ev(`(() => {
    const a = [...document.querySelectorAll('.railauth a')].find(x => !x.classList.contains('cur'));
    a.click(); return true;
  })()`);
  await new Promise(r => setTimeout(r, 1200));
  const landed = await p.ev(`(() => ({
    path: location.pathname,
    h1: (document.querySelector('h1') || {}).textContent || '',
    cur: [...document.querySelectorAll('.railauth a.cur')].map(x => x.querySelector('.ra-nm').textContent),
  }))()`);
  const wantSlug = (target.href || '').replace(/^\.\.\//, '').split('/')[0];
  landed && landed.path.includes(wantSlug)
    ? ok(`点击「${target.name}」后跳到 ${landed.path}`)
    : bad(`点击后应到 ${wantSlug}，实际 ${landed && landed.path}`);
  landed && landed.cur.length === 1 && landed.cur[0] === target.name
    ? ok(`新页面高亮已切到「${landed.cur[0]}」`)
    : bad(`新页面高亮异常：${landed && landed.cur.join('|')}`);
  landed && landed.h1.trim().length > 0
    ? ok(`落地页标题：${landed.h1.trim().slice(0, 24)}`)
    : bad('落地页没有 h1');
  p.close();

  // ---------- 窄屏：侧栏收起，不应有名册残留 ----
  console.log('\n[窄屏 390 · 侧栏收起]');
  p = await open(BASE + '/thankucrypto/index.html', 390, 844);
  const n = await p.ev(`(() => ({
    railShown: (() => { const r = document.querySelector('.rail');
      return r ? getComputedStyle(r).display !== 'none' : false; })(),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  }))()`);
  !n.railShown ? ok('窄屏侧栏收起，名册随之隐藏') : bad('窄屏侧栏仍在');
  n.overflow <= 0 ? ok('390px 无横向溢出') : bad(`390px 溢出 ${n.overflow}px`);
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('异常:', e.message); process.exit(1); });
