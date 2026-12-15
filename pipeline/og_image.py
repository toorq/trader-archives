"""生成 OG 分享卡片（1200×630）。

为什么必须自己做而不是省略：
  og:image 缺失时，X / 微信 / Telegram / 飞书 分享出去是一张只有文字的
  空白卡，点击率与有图卡片差一个量级。声明了 summary_large_image 却没给
  图，等于把自己的卡片降级成小缩略。

图用无头 Chrome 渲染 HTML 再截屏：静态站不引图片库，但要可控排版，
这种方式最省事且结果可重现。输出 templates/assets/og-cover.png，
构建时随 assets/ 一起发布。
"""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
from pathlib import Path

from .logo import TOOTH_PATH

W, H = 1200, 630

HTML = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{
    width:{W}px; height:{H}px; overflow:hidden; position:relative;
    background:#07080b;
    font-family:"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
    color:#f0efe9; display:grid; place-items:center;
  }}
  /* 斜切金光：与站点首屏同一套语言，卡片和落地页要看起来是同一个东西 */
  .beam {{
    position:absolute; right:-14%; top:-30%; width:70%; height:170%;
    background:linear-gradient(155deg, rgba(232,176,63,.20), transparent 56%);
    transform:skewX(-14deg);
  }}
  .glow {{
    position:absolute; inset:auto 0 -30% 0; height:60%;
    background:radial-gradient(60% 100% at 50% 100%, rgba(232,176,63,.10), transparent 70%);
  }}
  .box {{ position:relative; text-align:center; padding:0 70px; }}
  .mark {{ width:96px; height:96px; margin:0 auto 30px; display:block; }}
  h1 {{
    font-family:Georgia,"Songti SC","SimSun",serif;
    font-size:104px; line-height:1; font-weight:700; letter-spacing:-.01em;
    background:linear-gradient(178deg,#fff6dc 6%,#f7d27a 34%,#e8b03f 58%,#a3731b 96%);
    -webkit-background-clip:text; background-clip:text;
    -webkit-text-fill-color:transparent;
  }}
  .latin {{
    font-family:ui-monospace,Consolas,monospace; font-size:23px;
    letter-spacing:.42em; text-transform:uppercase; color:#8a8676;
    margin-top:20px; text-indent:.42em;
  }}
  .rule {{
    width:120px; height:2px; margin:34px auto 26px;
    background:linear-gradient(90deg, transparent, #e8b03f, transparent);
  }}
  .sub {{ font-size:25px; color:#a8a8a2; line-height:1.6; }}
  .foot {{
    position:absolute; left:0; right:0; bottom:40px;
    font-family:ui-monospace,Consolas,monospace; font-size:16px;
    color:#6e6f6c; letter-spacing:.16em;
  }}
</style></head><body>
  <div class="beam"></div><div class="glow"></div>
  <div class="box">
    <svg class="mark" viewBox="0 0 48 48"><path d="{TOOTH_PATH}" fill="#e8b03f"/></svg>
    <h1>鳄池</h1>
    <div class="latin">Crocpit</div>
    <div class="rule"></div>
    <div class="sub">顶级交易员的公开底牌 · 十二条鳄鱼，几万条推文</div>
  </div>
  <div class="foot">交易员推文归档 · 语义分区 · 分级精选 · 全文可检索</div>
</body></html>"""


def build(port: int = 9333, out: Path | None = None) -> Path:
    """用无头 Chrome 截取卡片。需要 Chrome 已在 --remote-debugging-port 启动。"""
    import urllib.request

    out = out or Path(__file__).resolve().parent.parent / "templates" / "assets" / "og-cover.png"
    out.parent.mkdir(parents=True, exist_ok=True)

    # 通过 CDP 渲染：新建标签 → 设视口 → 写入 data URL → 截屏
    def cdp(path: str, method: str = "GET", payload: dict | None = None) -> dict:
        url = f"http://127.0.0.1:{port}{path}"
        data = json.dumps(payload).encode() if payload else None
        req = urllib.request.Request(url, data=data, method=method)
        if data:
            req.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read() or b"{}")

    target = cdp(f"/json/new?about:blank", "PUT")
    ws_url = target["webSocketDebuggerUrl"]
    target_id = target["id"]

    # Python 标准库没有 WebSocket 客户端，用 node 那套太重。
    # 这里改走 Node 的一段内联脚本（项目已有 ws 依赖），保持零新增依赖。
    js = f"""
const WebSocket = require('ws');
const fs = require('fs');
(async () => {{
  const ws = new WebSocket({json.dumps(ws_url)}, {{ perMessageDeflate: false }});
  await new Promise((r, j) => {{ ws.on('open', r); ws.on('error', j); }});
  let id = 0; const pend = new Map();
  ws.on('message', m => {{ const o = JSON.parse(m); if (o.id && pend.has(o.id)) {{ pend.get(o.id)(o); pend.delete(o.id); }} }});
  const send = (method, params = {{}}) => new Promise(r => {{ const i = ++id; pend.set(i, r); ws.send(JSON.stringify({{ id: i, method, params }})); }});
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', {{ width: {W}, height: {H}, deviceScaleFactor: 1, mobile: false }});
  const html = fs.readFileSync({json.dumps(str(out.with_suffix('.tmp.html')))}, 'utf8');
  await send('Page.navigate', {{ url: 'data:text/html;charset=utf-8,' + encodeURIComponent(html) }});
  await new Promise(r => setTimeout(r, 700));
  const shot = await send('Page.captureScreenshot', {{ format: 'png' }});
  const b64 = shot.result ? shot.result.data : shot.data;
  fs.writeFileSync({json.dumps(str(out))}, Buffer.from(b64, 'base64'));
  ws.close();
  process.exit(0);
}})();
"""
    tmp_html = out.with_suffix(".tmp.html")
    tmp_js = out.with_suffix(".tmp.js")
    tmp_html.write_text(HTML, encoding="utf-8")
    tmp_js.write_text(js, encoding="utf-8")
    try:
        root = Path(__file__).resolve().parent.parent
        subprocess.run(
            ["node", str(tmp_js)], cwd=root, check=True,
            capture_output=True, timeout=90,
        )
    finally:
        tmp_html.unlink(missing_ok=True)
        tmp_js.unlink(missing_ok=True)
        try:
            cdp(f"/json/close/{target_id}", "PUT")
        except Exception:
            pass
    return out


if __name__ == "__main__":
    p = build()
    print(f"OG 卡片 → {p} ({p.stat().st_size / 1024:.1f} KB)")
