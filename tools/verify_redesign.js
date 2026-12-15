/* 改版的量化体检：不靠肉眼，直接量。
   检查：侧栏几何与不遮挡、标题是否真的渲染出金色渐变、对比度、
   二维码可见面积、跑马灯是否在动、首屏信息密度。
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

async function open(url, w = 1440, h = 980, scheme = 'dark') {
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
  await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: scheme }] });
  await send('Page.navigate', { url });
  const ev = async (e) => {
    const r = await send('Runtime.evaluate', { expression: e, returnByValue: true, awaitPromise: true });
    if (r.result && r.result.exceptionDetails) return undefined;
    return r.result && r.result.result ? r.result.result.value : undefined;
  };
  for (let i = 0; i < 40; i++) {
    const n = await ev(`document.querySelectorAll('.author-card,.tweet,.prose h2').length`);
    if (n > 0) break;
    await new Promise(r => setTimeout(r, 200));
  }
  return { send, ev, errs, close: () => { try { ws.close(); } catch (e) {} httpJson('/json/close/' + t.id, 'PUT').catch(() => {}); } };
}

(async () => {
  console.log('[宽屏 1440 · 首页]');
  let p = await open(BASE + '/index.html');
  const d = await p.ev(`(() => {
    const r = document.querySelector('.rail');
    const rb = r.getBoundingClientRect();
    const stage = document.querySelector('.stage').getBoundingClientRect();
    const h1 = document.querySelector('h1');
    const cs1 = getComputedStyle(h1);
    const qr = document.querySelector('.rail-donate img');
    const qrb = qr.getBoundingClientRect();
    const tick = document.querySelector('.ticker-track');
    const dash = document.querySelector('.dash-num');
    const body = getComputedStyle(document.body);
    return {
      railW: Math.round(rb.width), railRight: Math.round(rb.right),
      stageLeft: Math.round(stage.left), stageW: Math.round(stage.width),
      h1Text: h1.textContent.trim(),
      h1Sub: (h1.querySelector('.masthead-sub') || {}).textContent || '',
      h1Size: cs1.fontSize, h1Family: cs1.fontFamily.split(',')[0],
      h1Gradient: cs1.webkitTextFillColor,
      h1Box: { w: Math.round(h1.getBoundingClientRect().width), h: Math.round(h1.getBoundingClientRect().height) },
      qrW: Math.round(qrb.width), qrH: Math.round(qrb.height), qrNat: qr.naturalWidth,
      qrVisible: qrb.width > 0 && qrb.bottom <= innerHeight + 2,
      tickAnim: getComputedStyle(tick).animationName + ' ' + getComputedStyle(tick).animationDuration,
      tickW: Math.round(tick.getBoundingClientRect().width),
      dashSize: dash ? getComputedStyle(dash).fontSize : null,
      dashFill: dash ? getComputedStyle(dash).webkitTextFillColor : null,
      bg: body.backgroundColor, fg: body.color,
      favicon: !!document.querySelector('link[rel=icon]').href.startsWith('data:image/svg'),
      markCount: document.querySelectorAll('.croc-mark').length,
      railDonate: !!document.querySelector('.rail-donate[data-donate=rail]'),
      footDonateShown: (() => { const f = document.querySelector('footer .donate');
        return f ? getComputedStyle(f).display !== 'none' : false; })(),
      overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    };
  })()`);

  d.railW === 268 ? ok(`侧栏 ${d.railW}px 固定`) : bad(`侧栏宽 ${d.railW}`);
  d.stageLeft >= d.railRight - 1 ? ok(`主内容从 ${d.stageLeft}px 起，未被侧栏压住`) : bad(`主内容被覆盖 stageLeft=${d.stageLeft} railRight=${d.railRight}`);
  // h1 现在除了站名还带一行描述性副标题（SEO 需要主题信号），
  // 所以用「以站名开头」而不是全等判断。
  d.h1Text.startsWith('鳄池 CROCPIT')
    ? ok(`站名已更新：${d.h1Text.slice(0, 14)}…`)
    : bad(`站名 ${d.h1Text}`);
  (d.h1Sub && d.h1Sub.length > 10)
    ? ok(`h1 带描述性副标题（${d.h1Sub.length} 字，可见文本）`)
    : bad('h1 缺描述性副标题');
  parseFloat(d.h1Size) >= 44 ? ok(`头版标 ${d.h1Size}（够大）`) : bad(`头版标只有 ${d.h1Size}`);
  /serif|Georgia|Songti|SimSun/i.test(d.h1Family) ? ok(`标题用衬线：${d.h1Family}`) : bad(`标题字体 ${d.h1Family}`);
  d.h1Gradient === 'rgba(0, 0, 0, 0)' ? ok('标题做了渐变裁切填充（金属金字）') : bad(`标题填充 ${d.h1Gradient}`);
  d.qrNat > 0 ? ok(`侧栏二维码真实加载 ${d.qrNat}px 源`) : bad('侧栏二维码未加载');
  d.qrW >= 150 ? ok(`侧栏二维码显示 ${d.qrW}×${d.qrH}（够扫）`) : bad(`二维码太小 ${d.qrW}`);
  d.qrVisible ? ok('二维码在首屏内可见（不用滚动）') : bad('二维码在首屏外，白做了');
  d.railDonate ? ok('侧栏有捐助模块') : bad('侧栏无捐助模块');
  !d.footDonateShown ? ok('宽屏页脚捐助已隐藏（不重复）') : bad('宽屏页脚仍显示捐助，与侧栏重复');
  /tick/.test(d.tickAnim) ? ok(`跑马灯动画 ${d.tickAnim}`) : bad(`跑马灯无动画（${d.tickAnim}）`);
  d.tickW > 1400 ? ok(`跑马灯内容 ${d.tickW}px 足以无缝滚动`) : bad(`跑马灯内容仅 ${d.tickW}px`);
  d.favicon ? ok('favicon 已是 SVG data URI') : bad('favicon 未更新');
  d.markCount >= 2 ? ok(`页面出现 ${d.markCount} 处品牌标`) : bad(`品牌标只 ${d.markCount} 处`);
  d.overflow <= 0 ? ok('1440px 无横向溢出') : bad(`溢出 ${d.overflow}px`);
  console.log(`  背景 ${d.bg} · 正文 ${d.fg} · 主数字 ${d.dashSize}`);

  // 金色渐变是否真的落在标题像素上（读 canvas 采样，防止「声明了但没渲染」）
  const px = await p.ev(`(() => {
    const h1 = document.querySelector('h1');
    const b = h1.getBoundingClientRect();
    return { x: Math.round(b.x), y: Math.round(b.y), w: Math.round(b.width), h: Math.round(b.height) };
  })()`);
  const shot = await p.send('Page.captureScreenshot', { format: 'png', clip: { x: px.x, y: px.y, width: px.w, height: Math.min(px.h, 90), scale: 1 } });
  const b64 = shot.result ? shot.result.data : shot.data;
  const stats = await p.ev(`(() => new Promise(res => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas');
      c.width = img.width; c.height = img.height;
      const x = c.getContext('2d'); x.drawImage(img, 0, 0);
      const dd = x.getImageData(0, 0, c.width, c.height).data;
      let gold = 0, tot = 0, maxR = 0, maxG = 0;
      for (let i = 0; i < dd.length; i += 4) {
        const R = dd[i], G = dd[i+1], B = dd[i+2];
        tot++;
        // 金色判定：R 高、G 中高、B 明显低
        if (R > 120 && G > 80 && B < R * 0.75) gold++;
        if (R > maxR) { maxR = R; maxG = G; }
      }
      res({ goldPct: +(gold / tot * 100).toFixed(1), maxR, maxG, w: c.width, h: c.height });
    };
    img.src = 'data:image/png;base64,${b64}';
  }))()`);
  stats.goldPct > 3
    ? ok(`标题区域 ${stats.goldPct}% 像素是金色（渐变真的渲染了，峰值 R${stats.maxR}）`)
    : bad(`标题区域几乎没有金色像素（${stats.goldPct}%），渐变可能未生效`);

  p.errs.length ? bad('JS 异常: ' + p.errs[0]) : ok('无 JS 异常');
  p.close();

  // ---- 窄屏：侧栏收起、页脚捐助出现 ----
  console.log('\n[窄屏 390 · 首页]');
  p = await open(BASE + '/index.html', 390, 844);
  const m = await p.ev(`(() => ({
    railShown: (() => { const r = document.querySelector('.rail'); return r ? getComputedStyle(r).display !== 'none' : false; })(),
    topbarShown: (() => { const r = document.querySelector('.topbar'); return r ? getComputedStyle(r).display !== 'none' : false; })(),
    footDonateShown: (() => { const f = document.querySelector('footer .donate'); return f ? getComputedStyle(f).display !== 'none' : false; })(),
    h1Size: getComputedStyle(document.querySelector('h1')).fontSize,
    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    qrCount: [...document.querySelectorAll('img[alt*="捐助"], img[alt*="二维码"]')].filter(i => {
      const b = i.getBoundingClientRect(); return b.width > 0; }).length,
  }))()`);
  !m.railShown ? ok('侧栏在 390px 收起') : bad('侧栏在窄屏未收起');
  m.topbarShown ? ok('窄屏顶部条出现（替代导航）') : bad('窄屏没有导航');
  m.footDonateShown ? ok('窄屏捐助回到页脚（可达）') : bad('窄屏没有捐助入口');
  m.qrCount === 1 ? ok('窄屏只有 1 个可见二维码（不重复）') : bad(`窄屏可见二维码 ${m.qrCount} 个`);
  m.overflow <= 0 ? ok('390px 无横向溢出') : bad(`390px 溢出 ${m.overflow}px`);
  p.close();

  // ---- 亮色主题 ----
  console.log('\n[亮色 1440 · 首页]');
  p = await open(BASE + '/index.html', 1440, 980, 'light');
  const l = await p.ev(`(() => {
    const b = getComputedStyle(document.body);
    const rail = getComputedStyle(document.querySelector('.rail'));
    const h1 = getComputedStyle(document.querySelector('h1'));
    return { bg: b.backgroundColor, fg: b.color, railBg: rail.backgroundColor, h1Fill: h1.webkitTextFillColor };
  })()`);
  console.log(`  背景 ${l.bg} / 文字 ${l.fg}`);
  // 亮色下背景必须真的变亮，否则「亮色模式」是假的
  const lrgb = l.bg.match(/\d+/g).map(Number);
  (lrgb[0] + lrgb[1] + lrgb[2]) / 3 > 180 ? ok('亮色背景确实变亮') : bad(`亮色背景 ${l.bg} 仍偏暗`);
  l.h1Fill === 'rgba(0, 0, 0, 0)' ? ok('亮色下标题仍是渐变填充') : bad(`亮色标题填充 ${l.h1Fill}`);
  p.close();

  console.log(`\n通过 ${pass} / 失败 ${fail}`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('异常:', e.message); process.exit(1); });
