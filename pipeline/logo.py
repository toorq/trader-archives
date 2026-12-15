"""站点标识。

鳄鱼颌的侧影做成一个「C」：外缘是背脊，内缘是牙。之所以收敛到这种极简
结构，是因为 favicon 只有 16px —— 16px 下每颗牙不到 2px，任何细节都会糊成
一团。这里只保留「粗弧 + 内缘锯齿」两个元素：小尺寸读出的是字母 C（Croc
的首字母，也是 Curve/Capital），大尺寸才看出是张开的嘴。

路径用脚本算而不是手写坐标：外缘圆弧、内缘锯齿的角度必须严格对齐，
手写一定歪。生成逻辑见下方 _tooth_path()。
"""

from __future__ import annotations

import math
from urllib.parse import quote

CX = CY = 24.0
R_OUT = 21.0    # 外缘半径
R_IN = 14.0     # 内缘谷底
R_TOOTH = 6.4   # 牙尖（越小牙越长）
MOUTH = 46.0    # 开口半角，右侧张嘴
TEETH = 6       # 牙数


def _pt(r: float, deg: float) -> tuple[float, float]:
    a = math.radians(deg)
    return CX + r * math.cos(a), CY + r * math.sin(a)


def _tooth_path() -> str:
    a0, a1 = MOUTH, 360 - MOUTH
    x, y = _pt(R_OUT, a0)
    parts = [f"M{x:.2f} {y:.2f}", f"A{R_OUT} {R_OUT} 0 1 1 {_pt(R_OUT, a1)[0]:.2f} {_pt(R_OUT, a1)[1]:.2f}"]
    # 内缘从终点顺时针回到起点，交替落在谷底与牙尖
    x, y = _pt(R_IN, a1)
    parts.append(f"L{x:.2f} {y:.2f}")
    step = (a1 - a0) / (TEETH * 2)
    for k in range(1, TEETH * 2):
        r = R_TOOTH if k % 2 else R_IN
        x, y = _pt(r, a1 - step * k)
        parts.append(f"L{x:.2f} {y:.2f}")
    x, y = _pt(R_IN, a0)
    parts.append(f"L{x:.2f} {y:.2f}Z")
    return " ".join(parts)


TOOTH_PATH = _tooth_path()


def mark(cls: str = "croc-mark", color: str = "currentColor") -> str:
    """站内品牌标。用 currentColor，跟随主题与悬停状态变色。"""
    return (
        f'<svg class="{cls}" viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
        f'<path d="{TOOTH_PATH}" fill="{color}"/></svg>'
    )


def favicon_uri() -> str:
    """favicon 用 data URI，省一次请求。深底上金色标，浅色主题也够对比。"""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
        '<rect width="48" height="48" rx="10" fill="#0a0b0f"/>'
        f'<path d="{TOOTH_PATH}" fill="#e8b03f"/>'
        "</svg>"
    )
    return "data:image/svg+xml," + quote(svg, safe="")
