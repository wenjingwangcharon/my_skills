#!/usr/bin/env python3
"""
workbuddy-ambient-skin: 从任意图片提取配色方案
==============================================
输入: 图片路径
输出: JSON 格式的配色方案 + 裁剪图 + 模糊背景图

流程:
  1. 加载原图
  2. 自动检测并裁剪画纸边/白边
  3. 生成纯模糊背景 (1920x1080)
  4. K-Means 聚类提取 6 色调色板
  5. BT.601 亮度判定 DARK/LIGHT 模式
  6. 色相分桶 + 角色分配 (accent/secondary/surface/text)

用法:
  python3 extract_colors.py <image_path> [--output-dir <dir>]
"""

import os
import sys
import json
import argparse
from PIL import Image, ImageFilter
import numpy as np
from collections import Counter


def load_image(path):
    """加载图片并返回 PIL Image + numpy array"""
    img = Image.open(path).convert("RGB")
    arr = np.array(img)
    return img, arr


def auto_crop_border(img, arr, threshold=50, paper_frac=0.70, min_run=10, pad=8):
    """
    自动检测并裁剪画纸边/白边
    - 从四角采样估算"画纸色"
    - 逐行/列扫描, 找整条边都接近画纸色的位置
    - 返回裁剪后的 PIL Image
    """
    H, W = arr.shape[:2]
    CORNER = 30
    corners = np.concatenate([
        arr[0:CORNER, 0:CORNER, :].reshape(-1, 3),
        arr[0:CORNER, -CORNER:, :].reshape(-1, 3),
        arr[-CORNER:, 0:CORNER, :].reshape(-1, 3),
        arr[-CORNER:, -CORNER:, :].reshape(-1, 3),
    ])
    paper_color = corners.mean(axis=0).astype(int)

    diff = np.linalg.norm(arr.astype(int) - paper_color, axis=2)
    is_paper = diff < threshold
    row_frac = is_paper.mean(axis=1)
    col_frac = is_paper.mean(axis=0)

    def first_from_start(arr, thr, min_r):
        n = len(arr); i = 0
        while i < n and arr[i] >= thr: i += 1
        return i - 1 if i >= min_r else -1

    def first_from_end(arr, thr, min_r):
        n = len(arr); i = n - 1
        while i >= 0 and arr[i] >= thr: i -= 1
        return i + 1 if (n - 1 - i) >= min_r else -1

    top = first_from_start(row_frac, paper_frac, min_run)
    bot = first_from_end(row_frac, paper_frac, min_run)
    left = first_from_start(col_frac, paper_frac, min_run)
    right = first_from_end(col_frac, paper_frac, min_run)

    if top < 0: top = 0
    if bot < 0: bot = H - 1
    if left < 0: left = 0
    if right < 0: right = W - 1

    top = min(top + pad, H - 1)
    bot = max(bot - pad, 0)
    left = min(left + pad, W - 1)
    right = max(right - pad, 0)

    return img.crop((left, top, right + 1, bot + 1)), (left, top, right, bot)


def make_blur_background(cropped, target_w=1920, target_h=1080, blur_radius=60, top_dark=0.45):
    """
    从裁剪图生成纯模糊背景:
    - 拉伸到 16:9
    - 高斯模糊
    - 顶部渐变压暗确保文字可读
    """
    canvas = cropped.resize((target_w, target_h), Image.LANCZOS)
    canvas = canvas.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    for y in range(int(target_h * 0.35)):
        alpha = int(top_dark * 255 * (1 - y / (target_h * 0.35)))
        for x in range(target_w):
            overlay.putpixel((x, y), (0, 0, 0, alpha))
    canvas.paste(overlay, (0, 0), overlay)

    return canvas.convert("RGB")


def kmeans(points, k=6, iters=12, seed=42):
    """手写 K-Means 聚类 (K-Means++ 初始化), 返回 labels + palette"""
    rng = np.random.default_rng(seed)
    centers = [points[rng.integers(0, len(points))]]
    for _ in range(k - 1):
        d = np.min(np.linalg.norm(points[:, None, :] - np.array(centers)[None, :, :], axis=2), axis=1)
        probs = d ** 2
        probs /= probs.sum()
        centers.append(points[rng.choice(len(points), p=probs)])
    centers = np.array(centers, dtype=float)

    for it in range(iters):
        dists = np.linalg.norm(points[:, None, :] - centers[None, :, :], axis=2)
        labels = dists.argmin(axis=1)
        new_centers = np.array([
            points[labels == i].mean(axis=0) if (labels == i).any() else centers[i]
            for i in range(k)
        ])
        shift = np.linalg.norm(new_centers - centers, axis=1).max()
        centers = new_centers
        if shift < 1.0:
            break

    counts = Counter(labels.tolist())
    total = sum(counts.values())
    palette = []
    for i in range(k):
        n = counts.get(i, 0)
        c = centers[i].astype(int)
        palette.append((int(c[0]), int(c[1]), int(c[2]), n / total))
    palette.sort(key=lambda x: -x[3])
    return labels, palette


def name_color(rgb):
    """色相分桶: 将 RGB 归类到色相类别"""
    r, g, b = int(rgb[0]), int(rgb[1]), int(rgb[2])
    if r > 230 and g > 230 and b > 220: return "white"
    if r > 200 and g > 200 and b > 200: return "white"
    if b > r and b > g and b > 100:     return "blue"
    if r > b and r > g and r > 100 and g < r * 0.8: return "red"
    if g > r and g > b and g > 60:       return "green"
    if r > 180 and g > 120 and b < 100:  return "orange"
    if r < 60 and g < 60 and b < 80:     return "dark"
    if abs(r - g) < 15 and abs(g - b) < 15: return "gray"
    return "other"


def assign_roles(palette):
    """
    三层颜色角色决策管道:
    1. name_color() 色相分桶
    2. 角色功能需求选色

    角色选择逻辑:
    - accent: 占比最高的非白/非黑色 → 最跳眼
    - secondary: 与 accent 不同桶的次高占比色
    - surface: 与 accent 同桶中 RGB 总和最小的(最暗) → 安静退后
    - text: 固定值 #F0F5FA (DARK) 或 #1A1A2E (LIGHT), 走 WCAG 对比度

    返回: dict with accent, secondary, surface, text, mode, avg_lum
    """
    # 分桶
    buckets = {}
    for r, g, b, p in palette:
        cat = name_color((r, g, b))
        buckets.setdefault(cat, []).append(((r, g, b), p))

    # 计算加权亮度 (BT.601)
    avg_lum = sum(
        (r * 0.299 + g * 0.587 + b * 0.114) * p
        for r, g, b, p in palette
    ) / sum(p for _, _, _, p in palette)
    mode = "dark" if avg_lum < 128 else "light"

    # 选 accent: 占比最高的非 white/dark 桶
    accent = None
    accent_bucket = None
    for cat, items in sorted(buckets.items(), key=lambda x: -sum(p for _, p in x[1])):
        if cat not in ("white", "dark", "gray"):
            accent = max(items, key=lambda x: x[1])[0]
            accent_bucket = cat
            break
    if not accent:
        accent = tuple(palette[0][:3])
        accent_bucket = name_color(accent)

    # 选 secondary: 与 accent 不同桶的次高占比
    secondary = None
    for cat, items in sorted(buckets.items(), key=lambda x: -sum(p for _, p in x[1])):
        if cat != accent_bucket and cat not in ("white", "dark"):
            secondary = max(items, key=lambda x: x[1])[0]
            break
    if not secondary:
        secondary = tuple(palette[1][:3]) if len(palette) > 1 else accent

    # 选 surface: 与 accent 同桶中 RGB 总和最小的(最暗)
    surface = None
    if accent_bucket in buckets:
        surface = min(buckets[accent_bucket], key=lambda x: sum(x[0]))[0]
    if not surface:
        surface = (15, 30, 60) if mode == "dark" else (240, 240, 245)

    # text: 固定值, 走 WCAG
    text = (240, 245, 250) if mode == "dark" else (26, 26, 46)

    def to_hex(rgb):
        return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"

    def to_rgb_str(rgb):
        return f"rgb({rgb[0]},{rgb[1]},{rgb[2]})"

    return {
        "accent": to_hex(accent),
        "accent_rgb": to_rgb_str(accent),
        "secondary": to_hex(secondary),
        "secondary_rgb": to_rgb_str(secondary),
        "surface": to_hex(surface),
        "surface_rgb": to_rgb_str(surface),
        "text": to_hex(text),
        "text_rgb": to_rgb_str(text),
        "mode": mode.upper(),
        "avg_lum": round(avg_lum, 1),
        "palette": [
            {"hex": to_hex((r, g, b)), "rgb": to_rgb_str((r, g, b)), "proportion": round(p * 100, 1)}
            for r, g, b, p in palette
        ],
    }


def main():
    parser = argparse.ArgumentParser(description="Extract color scheme from image for WorkBuddy skin")
    parser.add_argument("image", help="Path to source image")
    parser.add_argument("--output-dir", default="/tmp/skin_making", help="Output directory")
    args = parser.parse_args()

    os.makedirs(args.output_dir, exist_ok=True)

    # Step 1: Load
    print(f"[1/5] Loading: {args.image}")
    img, arr = load_image(args.image)
    print(f"      Size: {img.size[0]}x{img.size[1]}")

    # Step 2: Auto-crop
    print(f"[2/5] Auto-cropping borders...")
    cropped, crop_box = auto_crop_border(img, arr)
    crop_path = os.path.join(args.output_dir, "01_cropped.jpg")
    cropped.save(crop_path, "JPEG", quality=92)
    print(f"      Cropped: {cropped.size[0]}x{cropped.size[1]} -> {crop_path}")

    # Step 3: Blur background
    print(f"[3/5] Generating blur background (1920x1080)...")
    bg = make_blur_background(cropped)
    bg_path = os.path.join(args.output_dir, "02_background_blur.jpg")
    bg.save(bg_path, "JPEG", quality=85)
    print(f"      Background: {bg_path}")

    # Step 4: K-Means
    print(f"[4/5] K-Means clustering (K=6, 50000 samples)...")
    H, W = arr.shape[:2]
    left, top, right, bot = crop_box
    sample = arr[top:bot + 1, left:right + 1, :].reshape(-1, 3).astype(float)
    rng = np.random.default_rng(42)
    if sample.shape[0] > 50000:
        idx = rng.choice(sample.shape[0], 50000, replace=False)
        sample = sample[idx]
    _, palette = kmeans(sample, k=6, iters=12)

    print(f"      Palette (by proportion):")
    for i, (r, g, b, p) in enumerate(palette, 1):
        print(f"        {i}. #{r:02x}{g:02x}{b:02x} ({p*100:.1f}%)")

    # Step 5: Assign roles
    print(f"[5/5] Assigning color roles...")
    scheme = assign_roles(palette)
    scheme["cropped_path"] = crop_path
    scheme["background_path"] = bg_path

    print(f"\n=== Color Scheme ===")
    print(f"  Mode:      {scheme['mode']} (avg luminance: {scheme['avg_lum']})")
    print(f"  Accent:    {scheme['accent']}  {scheme['accent_rgb']}")
    print(f"  Secondary: {scheme['secondary']}  {scheme['secondary_rgb']}")
    print(f"  Surface:   {scheme['surface']}  {scheme['surface_rgb']}")
    print(f"  Text:      {scheme['text']}  {scheme['text_rgb']}")

    # Save JSON
    json_path = os.path.join(args.output_dir, "color_scheme.json")
    with open(json_path, "w") as f:
        json.dump(scheme, f, indent=2, ensure_ascii=False)
    print(f"\n  Scheme JSON: {json_path}")


if __name__ == "__main__":
    main()
