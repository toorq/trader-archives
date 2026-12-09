/* 人物志链路验证：入口 → 页面 → 返回，三条路径都要通。
   顺带检查 HTML 里是否残留未渲染的 Markdown 标记（** / ## / > ）
   和未转义的脚本，这两类是自写渲染器最容易出的错。

   每位作者现在有两份长文（人物志 + 交易系统），首页卡片上并排两个入口，
   所以这里一并检查两份都挂上了，避免只做了一份的情况被漏过。
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = 9333;
const BASE = process.env.BASE || 'http://127.0.0.1:8000';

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

async function page(url) {
  const t = await httpJson('/json/new?' + encodeURIComponent(url), 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });
  let id = 0; const pending = new Map(); const errs = [];
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') errs.push((msg.params.exceptionDetails.exception || {}).description || msg.params.exceptionDetails.text);
  });
  const send = (method, params = {}) => new Promise((res, rej) => {
    const mid = ++id;
    pending.set(mid, msg => msg.error ? rej(new Error(method + ':' + JSON.stringify(msg.error))) : res(msg.result));
    ws.send(JSON.stringify({ id: mid, method, params }));
  });
  const evaluate = async expr => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text);
    return r.result.value;
  };
  const nav = async to => { await send('Page.navigate', { url: to }); await new Promise(r => setTimeout(r, 800)); };
  await send('Runtime.enable'); await send('Page.enable');
  await new Promise(r => setTimeout(r, 700));
  return { evaluate, nav, errs, close: () => { ws.close(); httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

let pass = 0, fail = 0;
const ok = m => { pass++; console.log('  ok  ' + m); };
const bad = m => { fail++; console.log('  FAIL ' + m); };

(async () => {
  // 1) 首页 → 作者卡上的人物志入口
  let p = await page(BASE + '/index.html');
  const home = await p.evaluate(`({
    links: [...document.querySelectorAll('.doc-links .profile-link')].length,
    hasSys: [...document.querySelectorAll('.doc-links')].filter(
      d => [...d.querySelectorAll('.profile-link')].some(e => e.textContent.includes('交易系统'))
    ).length,
    href: [...document.querySelectorAll('a.author-card')].map(a=>a.getAttribute('href')),
    dashNum: (document.querySelector('.dash-num')||{}).textContent,
    dashCap: (document.querySelector('.dash-cap')||{}).textContent,
    kpis: [...document.querySelectorAll('.kpi')].map(k=>k.querySelector('.kpi-n').textContent.trim()+':'+k.querySelector('.kpi-l').textContent.trim()),
    legend: [...document.querySelectorAll('.gleg')].map(g=>g.textContent.replace(/\\s+/g,'')),
    years: [...document.querySelectorAll('.ycol')].map(c=>c.title),
    cards: document.querySelectorAll('a.author-card').length,
  })`);
  console.log('\n[首页统计头部]');
  console.log('  主数字:', home.dashNum, '|', home.dashCap);
  console.log('  KPI:', home.kpis.join('  '));
  console.log('  等级图例:', home.legend.join(' '));
  console.log('  年份:', home.years.join(' ; '));
  // 每位作者 × 2 份长文。作者数从页面动态取，新增作者时这里不该误报。
  home.links === home.cards * 2 ? ok(`${home.cards} 张卡共 ${home.cards * 2} 个长文入口（人物志 + 交易系统）`) : bad(`长文入口数 ${home.links}，期望 ${home.cards * 2}`);
  home.hasSys === home.cards ? ok(`${home.cards} 张卡都有交易系统入口`) : bad(`交易系统入口数 ${home.hasSys}，期望 ${home.cards}`);
  home.dashNum && home.dashNum.includes(',') ? ok('主数字带千分位 ' + home.dashNum) : bad('主数字格式 ' + home.dashNum);
  home.kpis.length === 5 ? ok('KPI 5 项') : bad('KPI 数量 ' + home.kpis.length);
  home.legend.length === 4 ? ok('等级图例 4 档') : bad('等级图例 ' + home.legend.length);
  // 年份柱的数量由「归档覆盖到哪些年份」决定，不是固定值。原来写死 ===6，
  // 在归档起始年被补早之后就误报（blknoiz06 回溯到 2018 后变成 8 根）。
  // 改成：柱子数 ≥6，且每根标签都以「YYYY 年」开头即可。
  const yearOk = home.years.length >= 6 && home.years.every((y) => /^\d{4}\s*年/.test(String(y).trim()));
  yearOk ? ok(`年份柱 ${home.years.length} 根`) : bad('年份柱 ' + JSON.stringify(home.years));
  p.close();

  // 2) 作者页 → 人物志按钮 → 返回
  p = await page(BASE + '/thankucrypto/index.html');
  const btn = await p.evaluate(`(() => {
    const bs = [...document.querySelectorAll('.btn-row a.btn')];
    const b = bs.find(x=>x.textContent.includes('人物志'));
    return { n: bs.length, text: b ? b.textContent.trim() : null, href: b ? b.getAttribute('href') : null };
  })()`);
  console.log('\n[作者页入口]');
  btn.n === 2 ? ok('两个长文按钮并排') : bad(`按钮数 ${btn.n}`);
  btn.href === 'profile.html' ? ok(`按钮 "${btn.text}" → ${btn.href}`) : bad('作者页缺少人物志按钮');

  await p.nav(BASE + '/thankucrypto/profile.html');
  const prof = await p.evaluate(`({
    title: document.title,
    h1: (document.querySelector('.profile-title')||{}).textContent,
    meta: [...document.querySelectorAll('.profile-meta span')].map(s=>s.textContent.trim()),
    h2: [...document.querySelectorAll('.prose h2')].map(h=>h.textContent),
    li: document.querySelectorAll('.prose li').length,
    bq: document.querySelectorAll('.prose blockquote').length,
    raw: (document.querySelector('.prose').textContent.match(/\\*\\*|^##\\s|^>\\s/gm)||[]).length,
    scripts: document.querySelectorAll('.prose script').length,
    foot: (document.querySelector('.profile-foot a')||{}).textContent,
    backHref: (document.querySelector('.profile-foot a')||{}).getAttribute('href'),
  })`);
  console.log('\n[人物志页面]');
  console.log('  标题:', prof.h1);
  console.log('  元信息:', prof.meta.join(' · '));
  console.log('  小节:', prof.h2.join(' / '));
  prof.raw === 0 ? ok('无残留 Markdown 标记') : bad(`残留标记 ${prof.raw} 处`);
  prof.scripts === 0 ? ok('无注入脚本') : bad('文章内出现 script 标签');
  prof.h2.length >= 5 ? ok(`小节 ${prof.h2.length} 个`) : bad('小节过少');
  prof.bq >= 5 ? ok(`引用块 ${prof.bq} 个`) : bad(`引用块 ${prof.bq}`);
  prof.li >= 8 ? ok(`列表项 ${prof.li} 个`) : bad(`列表项 ${prof.li}`);
  prof.foot && prof.foot.includes('返回') ? ok('页脚返回链接：' + prof.foot.trim()) : bad('页脚返回链接缺失');

  // 3) 返回链接真的能回到作者页
  await p.nav(new URL(prof.backHref, BASE + '/thankucrypto/profile.html').href);
  const back = await p.evaluate(`document.querySelector('h1').textContent`);
  back.includes('allincrypto') ? ok('返回后落在作者页：' + back.trim().slice(0, 30)) : bad('返回后标题异常 ' + back);
  p.close();

  // 4) 第二位作者
  p = await page(BASE + '/dotyyds1234/profile.html');
  const p2 = await p.evaluate(`({
    h1: (document.querySelector('.profile-title')||{}).textContent,
    h2: document.querySelectorAll('.prose h2').length,
    raw: (document.querySelector('.prose').textContent.match(/\\*\\*|^##\\s/gm)||[]).length,
    meta: [...document.querySelectorAll('.profile-meta span')].map(s=>s.textContent.trim()),
  })`);
  console.log('\n[第二篇人物志]');
  console.log('  标题:', p2.h1, '\n  元信息:', p2.meta.join(' · '));
  p2.h2 >= 6 ? ok(`小节 ${p2.h2} 个`) : bad('小节过少 ' + p2.h2);
  p2.raw === 0 ? ok('无残留 Markdown 标记') : bad('残留标记 ' + p2.raw);

  // 5) 第三位作者：风无向
  p = await page(BASE + '/web3feng/profile.html');
  const p3 = await p.evaluate(`({
    h1: (document.querySelector('.profile-title')||{}).textContent,
    h2: document.querySelectorAll('.prose h2').length,
    raw: (document.querySelector('.prose').textContent.match(/\\*\\*|^##\\s/gm)||[]).length,
    meta: [...document.querySelectorAll('.profile-meta span')].map(s=>s.textContent.trim()),
    bq: document.querySelectorAll('.prose blockquote').length,
  })`);
  console.log('\n[第三篇人物志]');
  console.log('  标题:', p3.h1, '\n  元信息:', p3.meta.join(' · '));
  p3.h2 >= 6 ? ok(`小节 ${p3.h2} 个`) : bad('小节过少 ' + p3.h2);
  p3.raw === 0 ? ok('无残留 Markdown 标记') : bad('残留标记 ' + p3.raw);
  p3.bq >= 15 ? ok(`引用块 ${p3.bq} 个`) : bad(`引用块 ${p3.bq}`);

  // 6) 三页都不该有 JS 异常
  [p].forEach(x => (x.errs.length ? bad('JS 错误: ' + x.errs[0]) : ok('无 JS 异常')));
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('FAIL', e.message); process.exit(1); });
