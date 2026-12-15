/* 布局检查：6 个视口 × 亮/暗主题，检测横向溢出与文本裁剪 */
const http = require('http');
const WebSocket = require('ws');

const PORT = 9333;
const BASE = process.env.BASE || 'http://127.0.0.1:8000';
const sleep = ms => new Promise(r => setTimeout(r, ms));

function httpJson(path, method = 'GET') {
  return new Promise((res, rej) => {
    const req = http.request({ host: '127.0.0.1', port: PORT, path, method }, r => {
      let b = '';
      r.on('data', c => (b += c));
      r.on('end', () => { try { res(JSON.parse(b)); } catch (e) { rej(new Error(b.slice(0, 160))); } });
    });
    req.on('error', rej);
    req.end();
  });
}

(async () => {
  const t = await httpJson('/json/new?' + encodeURIComponent('about:blank'), 'PUT');
  const ws = new WebSocket(t.webSocketDebuggerUrl, { perMessageDeflate: false });
  await new Promise((r, j) => { ws.on('open', r); ws.on('error', j); });

  let id = 0;
  const pending = new Map();
  ws.on('message', raw => {
    const m = JSON.parse(raw);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  });
  const send = (method, params = {}) => new Promise((res, rej) => {
    const i = ++id;
    pending.set(i, m => m.error ? rej(new Error(method + ': ' + JSON.stringify(m.error))) : res(m.result));
    ws.send(JSON.stringify({ id: i, method, params }));
  });
  const ev = async (expr) => {
    const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.text);
    return r.result.value;
  };
  await send('Runtime.enable');
  await send('Page.enable');

  const cases = [
    ['home-desktop', '/', 1280, 1800, false],
    ['home-mobile', '/', 390, 2000, true],
    ['author-desktop', '/thankucrypto/index.html', 1280, 2600, false],
    ['author-mobile', '/thankucrypto/index.html', 390, 2400, true],
    ['search-desktop', '/search.html', 1280, 1800, false],
    ['search-mobile', '/search.html', 390, 1800, true],
  ];

  const fails = [];
  for (const [name, path, w, h, mobile] of cases) {
    await send('Emulation.setDeviceMetricsOverride', {
      width: w, height: h, deviceScaleFactor: 1, mobile,
    });
    await send('Page.navigate', { url: BASE + path });
    // 等首屏卡片真正渲染出来再断言。固定 sleep 在数据量大的作者页不够用：
    // web3feng 有 1869 条，1.8 秒时卡片还是 0，会误报「无内容渲染」。
    await sleep(1800);
    for (let i = 0; i < 25; i++) {
      const n = await ev(`document.querySelectorAll('.author-card, .tweet, .model').length`);
      if (n > 0) break;
      await sleep(400);
    }

    const r = await ev(`(() => {
      const doc = document.documentElement;
      const vw = doc.clientWidth;
      const overflowX = doc.scrollWidth > vw + 1;
      // 被祖先的 overflow:hidden/clip 裁掉的元素不算溢出 —— 跑马灯的内容
      // 天生比视口宽，靠父级裁切做无缝滚动，页面本身并不横向滚动。
      // 只看「真正会撑出视口」的元素，否则每次都会误报。
      const clipped = (el) => {
        for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
          const o = getComputedStyle(p);
          if (/hidden|clip|auto|scroll/.test(o.overflowX)) return true;
        }
        return false;
      };
      const wide = [...document.querySelectorAll('body *')]
        .filter(el => {
          const b = el.getBoundingClientRect();
          return b.width > 0 && b.right > vw + 2 && !clipped(el);
        })
        .slice(0, 4)
        .map(el => (el.className || el.tagName) + ' → right=' + Math.round(el.getBoundingClientRect().right));
      const cards = [...document.querySelectorAll('.author-card, .tweet, .model')];
      const zeroH = cards.filter(c => c.getBoundingClientRect().height < 20).length;
      const cut = [...document.querySelectorAll('.stat .n, .author-name, .sec-name, .tweet-top')]
        .filter(el => el.scrollWidth > el.clientWidth + 2).length;
      return { vw, scrollWidth: doc.scrollWidth, overflowX, wide, cards: cards.length, zeroH, clipped: cut };
    })()`);

    const label = name.padEnd(16);
    if (r.overflowX || r.wide.length) {
      console.log(`  ✗ ${label} 溢出 ${r.scrollWidth} 宽 / 视口 ${r.vw}  ${JSON.stringify(r.wide)}`);
      fails.push(name + ' 横向溢出');
    } else if (r.zeroH) {
      console.log(`  ✗ ${label} 有 ${r.zeroH} 张卡片高度塌陷`);
      fails.push(name + ' 卡片塌陷');
    } else {
      console.log(`  ✓ ${label} ${r.vw}px 宽  卡片 ${r.cards}  无溢出  裁剪 ${r.clipped}`);
    }
    if (r.clipped) fails.push(name + ' 文本裁剪 ' + r.clipped);
  }

  // 主题可读性：亮色下正文与背景的对比
  console.log('\n[主题]');
  for (const scheme of ['dark', 'light']) {
    await send('Emulation.setDeviceMetricsOverride', { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
    await send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: scheme }] });
    await send('Page.navigate', { url: BASE + '/thankucrypto/index.html' });
    await sleep(1600);
    for (let i = 0; i < 25; i++) {
      const n = await ev(`document.querySelectorAll('#list .tweet').length`);
      if (n > 0) break;
      await sleep(400);
    }
    const th = await ev(`(() => {
      const body = getComputedStyle(document.body);
      const card = document.querySelector('.tweet');
      const bodyEl = document.querySelector('.tweet-body');
      return {
        bg: body.backgroundColor,
        text: body.color,
        cardBg: card ? getComputedStyle(card).backgroundColor : null,
        bodyText: bodyEl ? getComputedStyle(bodyEl).color : null,
        tweets: document.querySelectorAll('#list .tweet').length,
      };
    })()`);
    th.tweets > 0
      ? console.log(`  ✓ ${scheme.padEnd(6)} bg=${th.bg} text=${th.text} 正文=${th.bodyText} (${th.tweets} 条)`)
      : (console.log(`  ✗ ${scheme} 无内容渲染`), fails.push(scheme + ' 无内容'));
  }

  console.log('\n' + '='.repeat(46));
  if (fails.length) {
    console.log('失败 ' + fails.length + ' 项: ' + fails.join(' / '));
    process.exit(1);
  }
  console.log('布局全部通过');
  ws.close();
})().catch(e => { console.error('异常:', e.message); process.exit(1); });
