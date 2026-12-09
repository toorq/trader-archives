/* 交易系统长文链路验证：入口 → 页面 → 与人物志互跳。

   重点查这几件容易翻车的事：
   1. 两份长文的入口真的并排出现了（首页卡片 + 作者页按钮），而不是只剩一个；
   2. system.html 真的产出了、标题/元信息/小节/引用块都在；
   3. Markdown 表格渲染成 <table>，而不是把 `| a | b |` 原样吐到页面上
      （这是自写渲染器最典型的漏项，人物志里的经历表就吃过这个亏）；
   4. 页脚能跳到另一份长文，且跳过去真能打开；
   5. 390px 下不横向溢出、表格容器可滚动。

   BASE=http://127.0.0.1:8000 node tools/verify_system_page.js
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const SLUGS = ['thankucrypto', 'dotyyds1234', 'web3feng', 'aleabitoreddit', 'blknoiz06', 'jason60704294'];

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

(async () => {
  console.log('\n[首页：两份长文入口并排]');
  let p = await open(BASE + '/index.html');
  const home = await p.ev(`(() => {
    const cards = [...document.querySelectorAll('a.author-card')];
    return {
      cards: cards.length,
      links: [...document.querySelectorAll('.doc-links .profile-link')].map(e => e.textContent.trim()),
      perCard: cards.map(c => c.querySelectorAll('.doc-links .profile-link').length),
      // 入口必须在卡片底部：文字区最后一项，且不能压在 stats 上
      overlap: (() => {
        const out = [];
        for (const c of cards) {
          const dl = c.querySelector('.doc-links');
          const meta = c.querySelector('.author-meta');
          if (!dl || !meta) continue;
          const a = dl.getBoundingClientRect(), b = meta.getBoundingClientRect();
          if (a.top < b.bottom - 1) out.push(c.querySelector('.author-name').textContent);
        }
        return out;
      })(),
      heights: cards.map(c => Math.round(c.getBoundingClientRect().height)),
    };
  })()`);
  console.log('  入口:', home.links.join(' | '));
  console.log('  每卡入口数:', home.perCard.join(','), '| 卡高:', home.heights.join(','));
  // 作者数不再是固定 3，按页面实际卡片数校验每卡 2 个入口
  home.perCard.length >= 1 && home.perCard.every(n => n === 2)
    ? ok(`${home.perCard.length} 张卡都有 2 个长文入口`) : bad('入口数 ' + home.perCard.join(','));
  home.links.some(t => t.includes('人物志')) && home.links.some(t => t.includes('交易系统'))
    ? ok('人物志 / 交易系统 两类入口都在') : bad('入口文案缺失');
  home.overlap.length === 0 ? ok('入口未与统计区重叠') : bad('重叠: ' + home.overlap.join(','));
  const hs = home.heights;
  // 跨行也要等高：作者数为奇数时最后一行若不拉伸会明显更高
  Math.max(...hs) - Math.min(...hs) <= 2
    ? ok(`${hs.length} 张卡等高 ${hs[0]}px`) : bad(`卡高不一致 ${hs.join(',')}`);
  p.errs.length ? bad('JS 错误: ' + p.errs[0]) : ok('无 JS 异常');
  p.close();

  console.log('\n[作者页：两个按钮并排]');
  p = await open(BASE + '/thankucrypto/index.html');
  const ab = await p.ev(`(() => {
    const row = document.querySelector('.btn-row');
    if (!row) return null;
    const bs = [...row.querySelectorAll('a.btn')];
    const rects = bs.map(b => b.getBoundingClientRect());
    return {
      n: bs.length,
      items: bs.map(b => ({ t: b.textContent.trim(), h: b.getAttribute('href') })),
      sameRow: rects.length === 2 ? Math.abs(rects[0].top - rects[1].top) < 4 : false,
      gap: rects.length === 2 ? Math.round(rects[1].left - rects[0].right) : -1,
    };
  })()`);
  console.log('  按钮:', ab ? ab.items.map(i => `${i.t}→${i.h}`).join('  ') : '无');
  ab && ab.n === 2 ? ok('两个长文按钮') : bad('按钮数 ' + (ab && ab.n));
  ab && ab.items.some(i => i.h === 'profile.html') && ab && ab.items.some(i => i.h === 'system.html')
    ? ok('分别指向 profile.html / system.html') : bad('按钮 href 不对');
  ab && ab.sameRow ? ok(`两个按钮同一行（间距 ${ab.gap}px）`) : bad('按钮未并排');
  p.close();

  console.log('\n[system.html 正文]');
  for (const slug of SLUGS) {
    p = await open(`${BASE}/${slug}/system.html`);
    const d = await p.ev(`({
      title: document.title,
      h1: (document.querySelector('.profile-title')||{}).textContent,
      meta: [...document.querySelectorAll('.profile-meta span')].map(s => s.textContent.trim()),
      h2: [...document.querySelectorAll('.prose h2')].map(h => h.textContent.trim()),
      bq: document.querySelectorAll('.prose blockquote').length,
      tbl: document.querySelectorAll('.prose .tbl table').length,
      tblRows: document.querySelectorAll('.prose .tbl tbody tr').length,
      // 表格没被渲染的典型症状：正文里出现成串的管道符
      rawPipe: (document.querySelector('.prose').textContent.match(/\\|\\s*-{2,}/g) || []).length,
      rawMd: (document.querySelector('.prose').textContent.match(/\\*\\*|^##\\s|^>\\s/gm) || []).length,
      toc: document.querySelectorAll('.toc li').length,
      sib: (() => { const a = document.querySelector('.sib-link'); return a ? { t: a.textContent.trim(), h: a.getAttribute('href') } : null; })(),
      foot: document.querySelectorAll('.profile-foot a').length,
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    })`);
    console.log(`  ${slug}: ${d.h1}`);
    console.log(`    小节 ${d.h2.length} · 引用 ${d.bq} · 表格 ${d.tbl}/${d.tblRows} 行 · 目录 ${d.toc} · 溢出 ${d.overflow}px`);
    d.h2.length >= 8 ? ok(`${slug} 小节 ${d.h2.length} 个`) : bad(`${slug} 小节过少 ${d.h2.length}`);
    d.bq >= 25 ? ok(`${slug} 引用块 ${d.bq} 个`) : bad(`${slug} 引用块 ${d.bq}`);
    d.rawPipe === 0 ? ok(`${slug} 表格已渲染，无原始管道符`) : bad(`${slug} 残留管道文本 ${d.rawPipe} 处`);
    d.rawMd === 0 ? ok(`${slug} 无残留 Markdown 标记`) : bad(`${slug} 残留标记 ${d.rawMd}`);
    d.tbl >= 1 ? ok(`${slug} 表格 ${d.tbl} 个 / ${d.tblRows} 行`) : bad(`${slug} 没有表格`);
    d.toc >= 8 ? ok(`${slug} 目录 ${d.toc} 项`) : bad(`${slug} 目录 ${d.toc}`);
    d.sib && d.sib.h === 'profile.html' ? ok(`${slug} 互跳链接：${d.sib.t}`) : bad(`${slug} 缺人物志互跳`);
    d.overflow <= 0 ? ok(`${slug} 1280px 无横向溢出`) : bad(`${slug} 溢出 ${d.overflow}px`);
    if (d.errs) bad(d.errs);
    p.errs.length ? bad(`${slug} JS 错误: ` + p.errs[0]) : ok(`${slug} 无 JS 异常`);
    p.close();
  }

  console.log('\n[窄屏 390px]');
  for (const slug of ['thankucrypto', 'web3feng']) {
    p = await open(`${BASE}/${slug}/system.html`, 390, 900);
    const m = await p.ev(`(() => {
      const doc = document.documentElement;
      const tbl = document.querySelector('.prose .tbl');
      const btnRow = document.querySelector('.btn-row');
      return {
        overflow: doc.scrollWidth - doc.clientWidth,
        tblScrollable: tbl ? tbl.scrollWidth >= tbl.clientWidth : null,
        // 表格容器自己可以滚，但页面本身不该被它撑宽
        tblWidth: tbl ? Math.round(tbl.getBoundingClientRect().width) : 0,
        proseWidth: Math.round(document.querySelector('.prose').getBoundingClientRect().width),
        // 元信息换行后不能压到 h1
        metaGap: (() => {
          const h = document.querySelector('.profile-title');
          const mt = document.querySelector('.profile-meta');
          if (!h || !mt) return -1;
          return Math.round(mt.getBoundingClientRect().top - h.getBoundingClientRect().bottom);
        })(),
      };
    })()`);
    console.log(`  ${slug}: 页宽溢出 ${m.overflow}px · 表格 ${m.tblWidth}px / 正文 ${m.proseWidth}px · 标题→元信息 ${m.metaGap}px`);
    m.overflow <= 0 ? ok(`${slug} 390px 无横向溢出`) : bad(`${slug} 390px 溢出 ${m.overflow}px`);
    m.tblWidth <= m.proseWidth + 1 ? ok(`${slug} 表格被容器约束`) : bad(`${slug} 表格撑宽 ${m.tblWidth}>${m.proseWidth}`);
    m.metaGap >= 0 ? ok(`${slug} 标题与元信息不重叠`) : bad(`${slug} 元信息压到标题`);
    p.close();
  }

  console.log('\n[页脚互跳真的能打开]');
  p = await open(BASE + '/dotyyds1234/system.html');
  const sibHref = await p.ev(`(document.querySelector('.sib-link')||{}).getAttribute && document.querySelector('.sib-link').getAttribute('href')`);
  await p.ev(`document.querySelector('.sib-link').click()`);
  await new Promise(r => setTimeout(r, 900));
  const after = await p.ev(`({ url: location.pathname, h1: (document.querySelector('.profile-title')||{}).textContent })`);
  console.log('  点击后:', after.url, '→', after.h1);
  after.url.endsWith('/profile.html') ? ok('跳到人物志 ' + after.url) : bad('跳转异常 ' + after.url);
  after.h1 && after.h1.length > 4 ? ok('落地页有标题') : bad('落地页标题异常');
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
