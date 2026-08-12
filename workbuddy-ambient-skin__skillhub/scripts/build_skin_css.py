#!/usr/bin/env python3
"""
workbuddy-ambient-skin: 从配色方案生成皮肤 CSS
================================================
输入: color_scheme.json + 模糊背景图
输出: 完整的皮肤 CSS 文件 (可注入 app.asar)

依赖: pink-crystal-workbuddy-skill 的 CSS 模板
用法:
  python3 build_skin_css.py --scheme <color_scheme.json> --output <skin.css> [--template <template.css>]
"""

import os
import sys
import json
import base64
import argparse
import re


def hex_to_rgb(hex_str):
    """#8096ce -> (128, 150, 206)"""
    h = hex_str.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lighten(rgb, amount=0.9):
    """Mix color with white. amount=0.9 means 90% white."""
    return tuple(int(c * (1 - amount) + 255 * amount) for c in rgb)


def find_template(mode):
    """根据模式自动查找 pink-crystal-workbuddy-skin 的 CSS 模板"""
    if mode == "LIGHT":
        candidates = [
            os.path.expanduser("~/.workbuddy/skills/pink-crystal-workbuddy-skin/assets/dynamic-light/skin.template.css"),
            os.path.expanduser("~/.workbuddy/skills/pink-crystal-workbuddy-skin/assets/dynamic-light/skin.css"),
        ]
    else:
        candidates = [
            os.path.expanduser("~/.workbuddy/skills/pink-crystal-workbuddy-skin/assets/dynamic/skin.template.css"),
            os.path.expanduser("~/.workbuddy/skills/pink-crystal-workbuddy-skin/assets/dynamic/skin.css"),
        ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def build_css(scheme, bg_path, template_path=None):
    """
    从配色方案 + 模板生成皮肤 CSS

    替换逻辑:
    1. 皮肤标记名称
    2. accent 色 (HEX + rgba)
    3. secondary 色 (HEX)
    4. text 色 (HEX + rgba)
    5. 面板底色 (rgba) — LIGHT 用浅色，DARK 用深色
    6. 背景图 (base64)
    7. 背景遮罩
    """
    mode = scheme["mode"]  # DARK or LIGHT

    # 读取模板
    if not template_path:
        template_path = find_template(mode)
    if not template_path:
        print("ERROR: Cannot find CSS template. Please specify --template")
        sys.exit(1)

    print(f"  Template: {template_path}")

    with open(template_path, "r") as f:
        css = f.read()

    # 读取背景图并编码为 base64
    with open(bg_path, "rb") as f:
        bg_b64 = base64.b64encode(f.read()).decode("ascii")

    # 颜色转换
    accent_hex = scheme["accent"]
    accent_rgb = hex_to_rgb(accent_hex)
    secondary_hex = scheme["secondary"]
    text_hex = scheme["text"]
    text_rgb = hex_to_rgb(text_hex)

    # 面板底色：LIGHT 模式用 accent 的浅色版本，DARK 模式用 accent 的深色版本
    if mode == "LIGHT":
        surface_rgb = lighten(accent_rgb, 0.92)  # 92% white mix = warm off-white
    else:
        surface_rgb = accent_rgb  # DARK: use accent directly (panels are dark tinted)

    # 皮肤标记
    skin_name = f"ambient-skin-{accent_hex.lstrip('#')}-{mode.lower()}"
    css = re.sub(r'WORKBUDDY_SKIN:[^\s"\']+', f'WORKBUDDY_SKIN:{skin_name}', css)

    # --- HEX 颜色替换 ---
    # 模板中的 accent 色
    css = css.replace("#ff4d9c", accent_hex)
    # 模板中的 secondary 色
    css = css.replace("#ffb6d0", secondary_hex)

    # text 色替换 (LIGHT 模板用 #2d1b2e，DARK 模板用 #ffffff)
    if mode == "LIGHT":
        css = css.replace("#2d1b2e", text_hex)
    else:
        css = css.replace("#ffffff", text_hex)
        css = css.replace("#fff", text_hex)

    # --- rgba 颜色替换 ---
    # 关键修复：只替换 rgba(R,G,B, 前缀（含逗号），不替换 alpha 值和右括号
    # 模板中的 accent rgba: rgba(255,77,156,
    accent_rgba_prefix = f"rgba({accent_rgb[0]},{accent_rgb[1]},{accent_rgb[2]},"
    css = css.replace("rgba(255,77,156,", accent_rgba_prefix)

    if mode == "LIGHT":
        # LIGHT 模板的文字 rgba: rgba(45,27,46,
        text_rgba_prefix = f"rgba({text_rgb[0]},{text_rgb[1]},{text_rgb[2]},"
        css = css.replace("rgba(45,27,46,", text_rgba_prefix)

        # LIGHT 模板的面板 rgba: rgba(255,248,250, → 浅色 surface
        surface_rgba_prefix = f"rgba({surface_rgb[0]},{surface_rgb[1]},{surface_rgb[2]},"
        css = css.replace("rgba(255,248,250,", surface_rgba_prefix)

        # LIGHT 模板的背景遮罩: rgba(255,255,255,0.30) 保持白色遮罩
        # (不需要替换，白色遮罩在 LIGHT 模式是正确的)

    else:
        # DARK 模板的文字 rgba: rgba(255,255,255,
        text_rgba_prefix = f"rgba({text_rgb[0]},{text_rgb[1]},{text_rgb[2]},"
        css = css.replace("rgba(255,255,255,", text_rgba_prefix)

        # DARK 模板的面板 rgba: rgba(16,8,26,
        surface_rgba_prefix = f"rgba({surface_rgb[0]},{surface_rgb[1]},{surface_rgb[2]},"
        css = css.replace("rgba(16,8,26,", surface_rgba_prefix)

    # --- 背景图替换 ---
    # 替换占位符 __PINK_CRYSTAL_BG_B64__
    css = css.replace("__PINK_CRYSTAL_BG_B64__", bg_b64)

    # 也替换已有的 data:image/webp;base64,... 和 data:image/jpeg;base64,... 模式
    css = re.sub(
        r'data:image/webp;base64,[A-Za-z0-9+/=]+',
        f'data:image/jpeg;base64,{bg_b64}',
        css
    )
    css = re.sub(
        r'data:image/jpeg;base64,[A-Za-z0-9+/=]+',
        f'data:image/jpeg;base64,{bg_b64}',
        css
    )

    # --- 背景遮罩调整 ---
    if mode == "LIGHT":
        # LIGHT 模式：白色遮罩，保持柔化
        css = css.replace("rgba(255,255,255,0.30)", "rgba(255,255,255,0.35)")
    else:
        # DARK 模式：黑色遮罩，稍深
        css = css.replace("rgba(0,0,0,0.35)", "rgba(0,0,0,0.40)")

    return css, bg_b64


def main():
    parser = argparse.ArgumentParser(description="Build WorkBuddy skin CSS from color scheme")
    parser.add_argument("--scheme", required=True, help="Path to color_scheme.json")
    parser.add_argument("--background", default=None, help="Path to blur background image (defaults to scheme's background_path)")
    parser.add_argument("--template", default=None, help="Path to CSS template (auto-detected if omitted)")
    parser.add_argument("--output", required=True, help="Output CSS file path")
    args = parser.parse_args()

    with open(args.scheme, "r") as f:
        scheme = json.load(f)

    bg_path = args.background or scheme.get("background_path")
    if not bg_path or not os.path.exists(bg_path):
        print(f"ERROR: Background image not found: {bg_path}")
        sys.exit(1)

    print(f"Building skin CSS...")
    print(f"  Mode:      {scheme['mode']}")
    print(f"  Accent:    {scheme['accent']}")
    print(f"  Secondary: {scheme['secondary']}")
    print(f"  Text:      {scheme['text']}")
    print(f"  Background: {bg_path}")

    css, bg_b64 = build_css(scheme, bg_path, args.template)

    with open(args.output, "w") as f:
        f.write(css)

    print(f"\n  CSS written: {args.output}")
    print(f"  CSS size: {len(css):,} chars")
    print(f"  Background base64: {len(bg_b64):,} chars")

    # 验证
    if "__PINK_CRYSTAL_BG_B64__" in css:
        print("  ⚠️ WARNING: Background placeholder not replaced!")
    if "rgba(255,77,156," in css:
        print("  ⚠️ WARNING: Original accent rgba not fully replaced!")
    if "rgba(163,82,36,)" in css or "rgba(163,82,36,)0" in css:
        print("  ⚠️ WARNING: rgba syntax error detected!")
    print("  ✅ Validation complete")


if __name__ == "__main__":
    main()
