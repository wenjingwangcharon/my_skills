# Beacon DataTalk SQL 自动化操作路径

## 环境要求

- Python 3.9+，Playwright（`pip install playwright && playwright install chromium`）
- 内网环境，能访问 `https://beacon.woa.com`
- 目标数据源权限：`Xingpan_StarRocks_ima(新)`

## 认证流程

### 方式一（推荐）：iOA 快捷登录（Send verification request 按钮）

iOA 现在检测到已安装客户端后，登录页显示 "Send verification request" 按钮而非二维码。**这是当前最可靠的登录方式。**

```python
import asyncio, json
from playwright.async_api import async_playwright

async def ioa_login(auth_path):
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=['--no-sandbox'])
        ctx = await browser.new_context(viewport={'width': 1600, 'height': 1000})
        page = await ctx.new_page()
        page.set_default_timeout(10000)

        await page.goto('https://beacon.woa.com/datatalk/ima/card?mode=sql',
                        wait_until='domcontentloaded')
        await page.wait_for_timeout(8000)

        body = await page.inner_text('body')
        if 'Send verification request' in body:
            btn = page.locator('button:has-text("Send verification request")')
            await btn.click(timeout=5000)
            # 用户需要在手机 iOA 上点确认
            await page.wait_for_url('**/beacon.woa.com/**', timeout=120000)
            await page.wait_for_timeout(15000)

        storage = await ctx.storage_state()
        with open(auth_path, 'w') as f:
            json.dump(storage, f, ensure_ascii=False, indent=2)
        await browser.close()
```

**流程**：导航 → 检测到 "Send verification request" → 点击按钮 → 用户手机确认 → URL 跳转 → 保存 auth state。

### 运行时：自动发现认证文件

`beacon_sql_runner.py` 按以下优先级查找认证文件：
1. 环境变量 `BEACON_AUTH_STATE`
2. `<cwd>/beacon_auth_state.json`
3. `~/.workbuddy/beacon_auth_state.json`
4. `~/.workbuddy/skills/beacon-data-fetcher/runtime/beacon_auth_state.json`
5. `<cwd>/beacon-data-fetcher/runtime/beacon_auth_state.json`

### 过期检测

如果脚本报 `iOA Mobile` 二次认证页面，说明 auth state 已过期，需重新走 iOA 快捷登录。

## 完整操作路径（已验证可跑通）

### 1. 启动浏览器 & 认证

```python
browser = await p.chromium.launch(headless=True, args=["--no-sandbox"])
context = await browser.new_context(storage_state="beacon_auth_state.json")
page = await context.new_page()
```

### 2. 导航到 SQL 页面

```python
await page.goto("https://beacon.woa.com/datatalk/ima/card?mode=sql", wait_until="domcontentloaded")
await page.wait_for_timeout(40000)  # SPA 加载 SQL 编辑器需要 ~30s+
```

### 3. 关闭引导弹窗

- 弹窗文案: "DataTalk——人人可用数据图表对话"
- 关闭按钮: class 含 `close`, `cancel`, `modal-close`; 或文本为 `关闭`/`关 闭`/`知道了` 的 button
- 关闭后截图确认
- **`engine-tpl-overlay` 浮层**（编辑器上方"StarRocks请过来问我"）必须隐藏，否则 Monaco 区域被挡住

### 4. 选择数据源

**两步选择**：

第一步 — 选数据库类型：
- 点击 `.category-prefix-trigger`
- 从下拉菜单选 `StarRocks`

第二步 — 选具体数据连接：
- 点击 `.source-select`（placeholder 为"请输入数据连接名称进行搜索"的 ant-select）
- 输入 "Ima" 搜索
- JS evaluate 遍历 `.ant-select-item-option`，匹配 "Xingpan" + "Ima" 的选项并 click

注意：有两个不同的输入框——
- "请输入数据连接名称进行搜索" → 选 StarRocks 连接
- "请输入表名称进行搜索" → 选具体表（先选连接，再选表）

### 5. 注入 SQL 到 Monaco 编辑器

Monaco 使用虚拟滚动，只有当前可见行在 textarea 中。**唯一可靠的方式**是 dispatch `ClipboardEvent('paste')`：

```javascript
const ta = document.querySelector('.monaco-editor textarea.inputarea');
ta.focus();
const dt = new DataTransfer();
dt.setData('text/plain', sql);
ta.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true}));
```

**禁止的方式**（都会被虚拟滚动截断）：
- `keyboard.type()` — 字符丢失
- `editor.setValue()` — 需用 Monaco API 实例，不稳定
- `clipboard.writeText()` + `Ctrl+V` — 浏览器剪贴板权限问题

### 6. 执行查询

- 查询按钮文本: **"查 询"**（中间有空格！匹配时需精确处理）
- 点击方式：JS evaluate 遍历所有 button，`textContent.replace(/\s+/g, '') === '查询'`
- 点击后等待轮询结果状态

### 7. 轮询等待结果

```javascript
// 轮询逻辑 — 只看 table tbody tr 行数（不要数 error class！）
const tables = document.querySelectorAll('table');
let dataRows = 0;
for (const t of tables) {
    dataRows += t.querySelectorAll('tbody tr').length;
}
// 失败检测
const hasFail = document.body.innerText.includes('查询失败');
```

**轮询间隔 3s，最长 120s**。

### 8. 提取数据 & 存 Excel

- 找到行数最大的 `table`
- 提取 `thead th` → headers，`tbody tr td` → rows
- 用 openpyxl 写入 Excel

## 关键陷阱（踩过的坑）

| 陷阱 | 原因 | 解决方案 |
|------|------|----------|
| `networkidle` 永久超时 | DataTalk 有 WebSocket 长连接 | 用 `domcontentloaded` + 固定等待 |
| Modal 没关就操作 | 遮罩挡住页面元素 | 先关弹窗再操作 |
| SQL 注入不完整 | Monaco 虚拟滚动只显示当前可见行 | 必须用 `ClipboardEvent('paste')` dispatch |
| 数据源选不到 | 混淆了"表名搜索"和"数据连接名称搜索"两个 input | 先 `.category-prefix-trigger` 选类型，再 `.source-select` 选连接 |
| 查询按钮找不到 | 文字是"查 询"（含空格） | 匹配时 `replace(/\s+/g, '')` 去空格 |
| 误报查询失败 | `querySelectorAll('[class*="error"]')` 误命中无关 DOM 元素 | 只看 `table tbody tr` 行数 + `bodyText.includes('查询失败')` |
| auth state 过期 | 跳转 iOA 二次认证页 | 重新走 iOA 快捷登录 |
| CTE (WITH 子句) 报错 | — | CTE 在 DataTalk SQL 模式下**可以正常执行**，不是问题 |

## 仪表盘 API 数据取数（算力券周报）

### Sniff 抓请求体

仪表盘卡片 `line_0hj7sgin` / `table_xaw0lw80` / `table_ueub7onq` 的 API 请求体通过 `scripts/sniff_dashboard_cards.py` 抓取。

**canvas 检测坑**：不要用 `querySelectorAll('*')` 遍历找 `.lite-publish-canvas-scroll`（SVG 元素会报错）。直接用 `document.querySelector('.lite-publish-canvas-scroll')`。

### Requests + cookies 回放取数据

`target_card_posts.json` 只存了请求体，不包含响应数据。**不要用 `page.evaluate` 发 fetch**——浏览器同源策略会拦截。正确做法是用 `requests` + auth cookies 回放：

```python
import json, requests

# 从 auth state 提取 cookies
with open('beacon_auth_state.json') as f:
    auth = json.load(f)
cookies = {c['name']: c['value'] for c in auth.get('cookies', [])}

# 回放 API
with open('target_card_posts.json') as f:
    posts = json.load(f)
for cid, card in posts.items():
    resp = requests.post(card['url'], data=card['post'],
                         cookies=cookies,
                         headers={'Content-Type': 'application/json'})
    objs = resp.json()['data']['objects']
