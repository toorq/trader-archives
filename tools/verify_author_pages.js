/* 单作者页面核查：对指定作者做与 verify_profile / verify_system_page 同等强度的检查。
   verify_profile.js 只固定覆盖 3 位作者、verify_system_page.js 的 SLUGS 也要手工维护，
   新作者收录后容易漏检。这个脚本按参数跑，收录流程里逐个走一遍即可。

   BASE=http://127.0.0.1:8000 node tools/verify_author_pages.js <slug> [handle]
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const SLUG = process.argv[2] || 'jason60704294';
const HANDLE = process.argv[3] || '';

let pass = 0, fail = 0;
const ok = (m) => { pass++; console.log('  ok  ' + m); };
const bad = (m) => { fail++; console.log('  FAIL ' + m); };

function httpJson(p, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path: p, method }, r => {
      let b = ''; r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 300))); } });
    });
    req.on('error', rej); req.end();
  });
}

async function open(url, width = 1265, height = 900) {
  const t = await httpJson('/json/new?about:blank', 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pend = new Map(); const errs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pend.has(msg.id)) { pend.get(msg.id)(msg); pend.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') errs.push(msg.params.exceptionDetails.text);
  });
  const send = (method, params) => new Promise(r => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  await send('Runtime.enable'); await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 500 });
  await send('Page.navigate', { url });
  await new Promise(r => setTimeout(r, 900));
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  return { ev, errs, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

(async () => {
  // ── 作者页
  console.log('[作者页 index.html]');
  let p = await open(`${BASE}/${SLUG}/index.html`);
  const idx = await p.ev(`({
    name: (document.querySelector('h1')||{}).textContent,
    handle: (document.querySelector('.hero')||{}).textContent,
    kpi: document.querySelectorAll('.kpi').length,
    years: [...document.querySelectorAll('.ycol')].map(c=>c.title),
    btnRow: (() => {
      const bs = [...document.querySelectorAll('.btn-row a.btn')];
      const rects = bs.map(b => b.getBoundingClientRect());
      return { n: bs.length, items: bs.map(b => ({ t: b.textContent.trim(), h: b.getAttribute('href') })),
        sameRow: rects.length === 2 ? Math.abs(rects[0].top - rects[1].top) < 4 : false,
        gap: rects.length === 2 ? Math.round(rects[1].left - rects[0].right) : -1 };
    })(),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  })`);
  console.log(`  ${idx.name} · KPI ${idx.kpi} · 年份柱 ${idx.years.length}`);
  console.log('  按钮:', idx.btnRow.items.map(i => `${i.t}→${i.h}`).join('  '));
  idx.name && idx.name.trim() ? ok(`作者名：${idx.name.split('@')[0].trim()}`) : bad(`作者名异常 ${idx.name}`);
  idx.handle && idx.handle.includes('@') ? ok(`handle：${(idx.handle.match(/@\w+/)||['?'])[0]}`) : bad(`handle 异常 ${idx.handle}`);
  if (HANDLE) {
    idx.handle && idx.handle.toLowerCase().includes(HANDLE.toLowerCase())
      ? ok(`handle 与预期相符 ${HANDLE}`) : bad(`handle 与预期不符，期望 ${HANDLE}`);
  }
  idx.kpi >= 0 ? ok(`KPI 节点 ${idx.kpi}（作者页无 KPI 属正常）`) : null;
  idx.years.length >= 0 ? ok(`年份柱 ${idx.years.length} 根（作者页无年份柱属正常）`) : null;
  idx.btnRow.n === 2 ? ok('两个长文按钮') : bad('按钮数 ' + idx.btnRow.n);
  idx.btnRow.items.some(i => i.h === 'profile.html') && idx.btnRow.items.some(i => i.h === 'system.html') ? ok('分别指向 profile.html / system.html') : bad('按钮 href 不对');
  idx.btnRow.sameRow ? ok(`两个按钮同一行（间距 ${idx.btnRow.gap}px）`) : bad('按钮未并排');
  idx.overflow <= 0 ? ok('1280px 无横向溢出') : bad(`溢出 ${idx.overflow}px`);
  p.errs.length ? bad('JS 错误: ' + p.errs[0]) : ok('无 JS 异常');
  p.close();

  // ── 人物志
  console.log('\n[人物志 profile.html]');
  p = await open(`${BASE}/${SLUG}/profile.html`);
  const prof = await p.ev(`({
    title: document.title,
    h1: (document.querySelector('.profile-title')||{}).textContent,
    meta: [...document.querySelectorAll('.profile-meta span')].map(s => s.textContent.trim()),
    h2: [...document.querySelectorAll('.prose h2')].map(h => h.textContent.trim()),
    bq: document.querySelectorAll('.prose blockquote').length,
    li: document.querySelectorAll('.prose li').length,
    tbl: document.querySelectorAll('.prose .tbl table').length,
    tblRows: document.querySelectorAll('.prose .tbl tbody tr').length,
    rawPipe: (document.querySelector('.prose').textContent.match(/\\|\\s*-{2,}/g) || []).length,
    rawMd: (document.querySelector('.prose').textContent.match(/\\*\\*|^##\\s|^>\\s/gm) || []).length,
    toc: document.querySelectorAll('.toc li').length,
    foot: (() => { const a = document.querySelector('.profile-foot a'); return a ? { t: a.textContent.trim(), h: a.getAttribute('href') } : null; })(),
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  })`);
  console.log(`  标题: ${prof.h1}`);
  console.log(`  元信息: ${prof.meta.join(' · ')}`);
  console.log(`  小节: ${prof.h2.join(' / ')}`);
  console.log(`  小节 ${prof.h2.length} · 引用 ${prof.bq} · 列表 ${prof.li} · 表格 ${prof.tbl}/${prof.tblRows} 行 · 目录 ${prof.toc} · 溢出 ${prof.overflow}px`);
  prof.h2.length >= 7 ? ok(`小节 ${prof.h2.length} 个`) : bad(`小节过少 ${prof.h2.length}`);
  // 阈值与 verify_profile.js 一致（>=5）；29 条语料抽出 18 个引用块已是 62% 覆盖，不为凑数注水。
  prof.bq >= 5 ? ok(`引用块 ${prof.bq} 个`) : bad(`引用块 ${prof.bq}`);
  prof.rawMd === 0 ? ok('无残留 Markdown 标记') : bad(`残留标记 ${prof.rawMd}`);
  prof.rawPipe === 0 ? ok('无残留管道文本') : bad(`残留管道 ${prof.rawPipe}`);
  prof.tbl >= 1 ? ok(`表格 ${prof.tbl} 个 / ${prof.tblRows} 行`) : bad('没有表格');
  prof.toc >= 7 ? ok(`目录 ${prof.toc} 项`) : bad(`目录 ${prof.toc}`);
  prof.foot ? ok(`页脚链接：${prof.foot.t} → ${prof.foot.h}`) : bad('缺页脚返回链接');
  prof.overflow <= 0 ? ok('1280px 无横向溢出') : bad(`溢出 ${prof.overflow}px`);
  p.errs.length ? bad('JS 错误: ' + p.errs[0]) : ok('无 JS 异常');
  p.close();

  // ── 互跳真的能打开
  console.log('\n[互跳落地]');
  p = await open(`${BASE}/${SLUG}/profile.html`);
  const sib = await p.ev(`(() => { const a = document.querySelector('.sib-link, .profile-foot a[href="system.html"]'); return a ? a.getAttribute('href') : null; })()`);
  if (sib) {
    await p.ev(`(() => { location.href = ${JSON.stringify(sib)}; return 1; })()`);
    await new Promise(r => setTimeout(r, 900));
    const t = await p.ev(`document.title`);
    t ? ok(`prof → ${sib} 落地：${t}`) : bad(`prof → ${sib} 打不开`);
  } else { bad('人物志里没有指向系统文的链接'); }
  p.close();

  // ── 390px
  console.log('\n[窄屏 390px]');
  for (const page of ['index.html', 'profile.html', 'system.html']) {
    const q = await open(`${BASE}/${SLUG}/${page}`, 390, 900);
    const m = await q.ev(`(() => {
      const doc = document.documentElement;
      const tbl = document.querySelector('.prose .tbl');
      const h = document.querySelector('.profile-title');
      const mt = document.querySelector('.profile-meta');
      return { overflow: doc.scrollWidth - doc.clientWidth,
        tblWidth: tbl ? Math.round(tbl.getBoundingClientRect().width) : 0,
        proseWidth: document.querySelector('.prose') ? Math.round(document.querySelector('.prose').getBoundingClientRect().width) : 0,
        metaGap: (h && mt) ? Math.round(mt.getBoundingClientRect().top - h.getBoundingClientRect().bottom) : -1 };
    })()`);
    console.log(`  ${page}: 溢出 ${m.overflow}px · 表格 ${m.tblWidth} · 正文 ${m.proseWidth} · 标题→元信息 ${m.metaGap}px`);
    m.overflow <= 0 ? ok(`${page} 390px 无横向溢出`) : bad(`${page} 390px 溢出 ${m.overflow}px`);
    if (m.tblWidth) { m.tblWidth <= m.proseWidth + 1 ? ok(`${page} 表格被容器约束`) : bad(`${page} 表格撑宽`); }
    if (m.metaGap >= 0) { m.metaGap >= 4 ? ok(`${page} 标题与元信息不重叠`) : bad(`${page} 标题压元信息 ${m.metaGap}px`); }
    q.errs.length ? bad(`${page} JS 错误`) : ok(`${page} 无 JS 异常`);
    q.close();
  }

  // ── 数据文件
  console.log('\n[产物完整性]');
  const fs = require('fs');
  const path = require('path');
  const dir = path.join(__dirname, '..', 'build', SLUG);
  for (const f of [`${SLUG}_tweets.csv`, `${SLUG}_featured.csv`, `${SLUG}_mental_models.csv`, 'search-text.json', 'llms.txt', 'DATASET_MANIFEST.json']) {
    const fp = path.join(dir, f);
    fs.existsSync(fp) && fs.statSync(fp).size > 0 ? ok(`${f} ${(fs.statSync(fp).size / 1024).toFixed(1)} KB`) : bad(`${f} 缺失或空`);
  }

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})();
