/* 观感量测：不靠肉眼看图，把「看起来糙」的成因量化出来。
   检查的是排版工程指标：字号阶梯、行高、间距节奏、对比度、圆角一致、阴影层级、
   首屏信息密度、点击目标尺寸。
   BASE=http://127.0.0.1:8000 node tools/audit_visual.js
*/
const http = require('http');
const WebSocket = require('ws');

const PORT = Number(process.env.CDP_PORT || 9333);
const BASE = process.env.BASE || 'http://127.0.0.1:8000';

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
  let id = 0; const pend = new Map();
  ws.on('message', m => {
    const msg = JSON.parse(m);
    if (msg.id && pend.has(msg.id)) { pend.get(msg.id)(msg); pend.delete(msg.id); }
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
  return { ev, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

// WCAG 相对亮度与对比度
const lum = ([r, g, b]) => {
  const f = (c) => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
};
const contrast = (a, b) => {
  const l1 = lum(a), l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};
const parse = (s) => (String(s).match(/[\d.]+/g) || []).slice(0, 3).map(Number);

(async () => {
  for (const [label, path] of [['首页', '/index.html'], ['人物志', '/jason60704294/profile.html']]) {
    console.log(`\n===== ${label} ${path} =====`);
    const p = await open(BASE + path);
    const d = await p.ev(`(() => {
      const cs = (el, prop) => getComputedStyle(el)[prop];
      const pick = (sel) => { const e = document.querySelector(sel); return e ? {
        fs: cs(e,'fontSize'), lh: cs(e,'lineHeight'), fw: cs(e,'fontWeight'),
        col: cs(e,'color'), ls: cs(e,'letterSpacing'), ff: cs(e,'fontFamily').split(',')[0],
        mt: cs(e,'marginTop'), mb: cs(e,'marginBottom'),
      } : null; };
      const body = getComputedStyle(document.body);
      // 收集所有圆角值，看是否统一
      const radii = {};
      document.querySelectorAll('*').forEach(e => {
        const r = cs(e,'borderRadius');
        if (r && r !== '0px') radii[r] = (radii[r]||0)+1;
      });
      // 收集所有阴影
      const shadows = {};
      document.querySelectorAll('*').forEach(e => {
        const s = cs(e,'boxShadow');
        if (s && s !== 'none') shadows[s.slice(0,60)] = (shadows[s.slice(0,60)]||0)+1;
      });
      // 可见字号阶梯
      const sizes = {};
      document.querySelectorAll('h1,h2,h3,p,span,div,a,button,li,td,th,summary').forEach(e => {
        if (!e.textContent.trim()) return;
        const r = e.getBoundingClientRect();
        if (r.width < 2 || r.height < 2) return;
        const f = cs(e,'fontSize');
        sizes[f] = (sizes[f]||0)+1;
      });
      return {
        body: { fs: body.fontSize, lh: body.lineHeight, col: body.color, bg: body.backgroundColor, ff: body.fontFamily.split(',')[0] },
        wrapW: Math.round(document.querySelector('.wrap').getBoundingClientRect().width),
        h1: pick('h1'), h2: pick('h2'), lede: pick('.lede'), kicker: pick('.kicker'),
        card: pick('.author-card'), tweet: pick('.tweet'), prose: pick('.prose'),
        radii, shadows, sizes,
        // 首屏能看到的卡片数
        firstScreenCards: [...document.querySelectorAll('.author-card')].filter(c => c.getBoundingClientRect().top < innerHeight).length,
        // 最小可点区域
        smallTargets: [...document.querySelectorAll('a,button,summary')].filter(e => {
          const r = e.getBoundingClientRect();
          return r.width > 0 && r.height > 0 && r.height < 24;
        }).length,
        docH: document.documentElement.scrollHeight,
        cardGap: cs(document.querySelector('.author-grid')||document.body,'gap'),
        cardPad: pick('.author-card') ? cs(document.querySelector('.author-card'),'padding') : null,
      };
    })()`);

    console.log('正文字体:', d.body.ff, d.body.fs, '/ 行高', d.body.lh);
    console.log('内容宽:', d.wrapW, 'px · 页面高', d.docH, 'px');
    console.log('h1:', d.h1 && `${d.h1.fs} ${d.h1.fw} lh=${d.h1.lh} ls=${d.h1.ls}`);
    console.log('h2:', d.h2 && `${d.h2.fs} ${d.h2.fw} lh=${d.h2.lh}`);
    if (d.lede) console.log('lede:', `${d.lede.fs} lh=${d.lede.lh} 色=${d.lede.col}`);
    if (d.kicker) console.log('kicker:', `${d.kicker.fs} ls=${d.kicker.ls} 色=${d.kicker.col}`);
    if (d.card) console.log('卡片:', `内距=${d.cardPad} 圆角=${d.radii ? '' : ''}`);
    if (d.prose) console.log('正文:', `${d.prose.fs} lh=${d.prose.lh} 色=${d.prose.col}`);
    console.log('圆角取值:', JSON.stringify(d.radii));
    console.log('阴影:', Object.keys(d.shadows).length ? JSON.stringify(d.shadows) : '全站无阴影');
    console.log('字号阶梯:', Object.entries(d.sizes).sort((a,b)=>parseFloat(a[0])-parseFloat(b[0])).map(([k,v])=>`${k}×${v}`).join('  '));
    console.log('首屏卡片:', d.firstScreenCards, '· 小点击目标(<24px):', d.smallTargets);

    // 对比度
    const bg = parse(d.body.bg);
    const checks = [
      ['正文', d.body.col], ['h1', d.h1 && d.h1.col], ['h2', d.h2 && d.h2.col],
      ['lede', d.lede && d.lede.col], ['kicker', d.kicker && d.kicker.col],
      ['prose', d.prose && d.prose.col],
    ].filter(([, c]) => c);
    console.log('对比度（对 body 底色）:');
    for (const [name, col] of checks) {
      const r = contrast(parse(col), bg);
      const tag = r >= 7 ? 'AAA' : r >= 4.5 ? 'AA' : r >= 3 ? 'AA-large' : '不足';
      console.log(`  ${name.padEnd(7)} ${r.toFixed(2)}:1  ${tag}`);
    }
    p.close();
  }
})();
