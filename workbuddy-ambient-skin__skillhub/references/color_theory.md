# 配色提取与角色分配原理

## 概述

本参考文档说明 `workbuddy-ambient-skin` 技能中颜色提取和角色分配的完整原理，供需要理解或调整算法的场景参考。

## 1. 自动裁剪画纸边

许多画作/照片有白色或米色边框，直接参与聚类会污染调色板。

**算法**：
1. 从图片四角各取 30×30 像素块，合并后取均值估算"画纸色"
2. 计算每个像素到画纸色的欧氏距离，距离 < 50 视为"画纸像素"
3. 逐行/列计算画纸像素占比，占比 ≥ 70% 视为"画纸带"
4. 从四边向内扫描，找到第一条非画纸带的行/列
5. 向内缩 8px padding 去掉 JPEG 抗锯齿过渡

**参数**：
- `threshold = 50`：像素到画纸色的距离阈值
- `paper_frac = 0.70`：行/列画纸占比阈值
- `min_run = 10`：最小连续画纸带宽度
- `pad = 8`：裁剪后向内缩的 padding

## 2. 纯模糊背景生成

画作本身有丰富细节，直接做背景会导致文字不可读。

**处理**：
1. 将裁剪图拉伸到 1920×1080
2. 高斯模糊 `radius=60`，消除所有细节，只保留色块氛围
3. 顶部 35% 高度渐变压暗 45%，确保标题区文字可读

**为什么不放画心**：画心细节会干扰文字阅读。纯模糊版只保留色调氛围，文字浮在上面清晰可读。

## 3. K-Means 聚类提取主色

### 3.1 采样
- 从裁剪后的画心区域采样像素
- 随机抽取 50000 个像素点（加速计算）

### 3.2 K-Means++ 初始化
1. 随机选第一个中心点
2. 后续中心点选择概率正比于到已有中心的最小距离平方
3. 这保证了初始中心点分散在颜色空间中

### 3.3 迭代
1. 每个像素归入最近的中心（欧氏距离）
2. 中心更新为簇内均值
3. 重复直到中心位移 < 1.0 或达到 12 次迭代

### 3.4 输出
- 6 个色簇，每个包含 RGB 值和占比
- 按占比降序排列

## 4. BT.601 亮度判定

**公式**：`L = 0.299 × R + 0.587 × G + 0.114 × B`

BT.601 是 ITU-R 推荐的亮度计算标准，权重反映了人眼对不同颜色的敏感度（绿色最敏感）。

**判定**：
- 计算每个色簇的 BT.601 亮度
- 按色簇占比加权平均，得到整体平均亮度
- `avg_lum < 128` → DARK 模式
- `avg_lum ≥ 128` → LIGHT 模式

## 5. 色相分桶

将 K-Means 提取的 6 色按色相归入桶：

| 桶名 | 判定条件 |
|------|---------|
| `white` | R>230, G>230, B>220 或 R>200, G>200, B>200 |
| `blue` | B>R, B>G, B>100 |
| `red` | R>B, R>G, R>100, G<R*0.8 |
| `green` | G>R, G>B, G>60 |
| `orange` | R>180, G>120, B<100 |
| `dark` | R<60, G<60, B<80 |
| `gray` | abs(R-G)<15, abs(G-B)<15 |
| `other` | 不满足以上 |

## 6. 颜色角色分配

### 6.1 Accent（强调色）
- **从哪个桶选**：占比最高的非 white/dark/gray 桶
- **选哪个**：该桶中占比最高的色
- **为什么**：强调色需要最跳眼，占比最高意味着这是画面的主视觉信号

### 6.2 Secondary（辅助色）
- **从哪个桶选**：与 accent 不同桶的次高占比色
- **选哪个**：该桶中占比最高的色
- **为什么**：辅助色需要与 accent 形成对比但又不冲突，不同桶保证色相差异

### 6.3 Surface（背景面色）
- **从哪个桶选**：与 accent 同桶
- **选哪个**：该桶中 RGB 总和最小的色（最暗）
- **为什么**：同源不同选——同桶保证色调统一，最暗保证安静退后不抢戏

### 6.4 Text（文字色）
- **不走调色板**：固定值
- DARK 模式 → `#F0F5FA`（白偏蓝）
- LIGHT 模式 → `#1A1A2E`（深蓝黑）
- **为什么**：文字需要最高对比度，固定值确保 WCAG AAA 合规，不依赖调色板中可能不适合做文字的颜色

### 6.5 同源不同选原则
accent 和 surface 都来自同一个色相桶，但：
- accent 取占比最高（亮、跳、抢眼）
- surface 取 RGB 总和最小（暗、退、安静）

这样背景和强调色色调统一但明度反差大，既有整体感又有层次。

## 7. CSS 生成

基于 `pink-crystal-workbuddy-skin` 的 CSS 模板，做以下替换：

| 替换项 | 模板值 | 新值 |
|--------|--------|------|
| 皮肤标记 | `WORKBUDDY_SKIN:pink-crystal-frost` | `WORKBUDDY_SKIN:ambient-skin-{hex}-{mode}` |
| Accent HEX | `#ff4d9c` | scheme.accent |
| Secondary HEX | `#ffb6d0` | scheme.secondary |
| Accent rgba | `rgba(255,77,156,` | `rgba({accent_rgb},` |
| Panel rgba | `rgba(16,8,26,` | `rgba({surface_rgb},` |
| Text | `--wb-text:#ffffff` | `--wb-text:{text_hex}` |
| 背景图 | WebP base64 | JPEG base64 (模糊背景) |
| 遮罩 | `rgba(0,0,0,0.35)` | DARK: 0.40 / LIGHT: 0.25 |

## 8. Asar 注入

### 8.1 Electron Asar Integrity 校验机制

**Electron 37+ 对 asar 内的每个文件校验 SHA256 integrity hash。** asar header 中每个文件条目包含一个 `integrity` 字段：

```json
{
  "offset": "12345",
  "size": 67890,
  "integrity": {
    "algorithm": "SHA256",
    "hash": "full-file-sha256-hex",
    "blockSize": 4194304,
    "blocks": ["block1-sha256-hex", "block2-sha256-hex", ...]
  }
}
```

- `hash`：整个文件的 SHA256
- `blocks`：按 4MB 分块，每块的 SHA256（用于流式校验）
- `blockSize`：分块大小，Electron 默认 4MB (4194304)

**如果 integrity 字段缺失或 hash 不匹配，Electron 会静默拒绝加载该文件**——CSS 不生效，且无报错日志。这是皮肤不生效的最常见原因。

### 8.2 两种注入方式

#### 方式 A：Extract + Pack（推荐）

```
asar extract app.asar /tmp/work
# 修改 /tmp/work/renderer/assets/index-*.css
asar pack /tmp/work /tmp/new_app.asar
```

`@electron/asar` 的 `pack` 命令自动计算并写入正确的 integrity hash，无需手动处理。缺点是需要全量解包+重打包（~150MB），耗时稍长。

`apply_skin.sh` 使用此方式。

#### 方式 B：Binary Surgery（备选，更快）

直接修改 asar header 中的 offset/size/integrity，把新 CSS 追加到文件末尾：
1. 读取 asar header（Pickle 格式），找到 CSS 文件的 entry
2. 将新 CSS 追加到 asar 文件末尾
3. 更新 entry 的 `offset`（指向新位置）和 `size`
4. **计算新 CSS 的 SHA256 hash 和分块 hash，写入 `integrity` 字段**
5. 序列化 header JSON，重新构建 Pickle 格式，写回

优点：不需要全量重打包，速度快。缺点：需要手动处理 Pickle 格式和 integrity 计算，容易出错。

参考实现：`references/asar_surgery.mjs`

### 8.3 完整安装流程

```
1. asar extract → 修改 CSS → asar pack（生成新 asar，含正确 integrity）
2. 退出 WorkBuddy（osascript quit + pkill）
3. 备份原 asar → cp app.asar app.asar.bak.{timestamp}
4. 替换 → cp new_app.asar app.asar
5. 重签 → codesign --force --deep --sign - WorkBuddy.app
6. 去隔离 → xattr -cr WorkBuddy.app
7. 自检 → grep WORKBUDDY_SKIN + codesign --verify
8. 重启 → open WorkBuddy.app
```

### 8.4 CSS 文件名版本依赖

asar 内的主 CSS 文件名包含内容 hash（如 `index-CFKYcVXk.css`），会随 WorkBuddy 版本更新而变化。`apply_skin.sh` 使用 glob 模式 `renderer/assets/index-*.css` 自动匹配，不硬编码文件名。

### 8.5 幂等性

通过 `WORKBUDDY_SKIN` 标记实现幂等：
- 注入前检查 CSS 中是否已有 `/* WORKBUDDY_SKIN` 到 `/* END SKIN */` 的块
- 如有，先剥离旧块再注入新块
- 这样重复运行不会累积多个皮肤块
