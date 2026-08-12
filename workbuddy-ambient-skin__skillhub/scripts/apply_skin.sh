#!/bin/bash
###############################################################################
# WorkBuddy Ambient Skin - 皮肤安装脚本
#
# 将生成的皮肤 CSS 注入 WorkBuddy 的 app.asar 并重启。
# 使用 extract -> inject -> repack 方式，自然保留 Electron 37 asar integrity。
#
# 用法：
#   bash apply_skin.sh --css /tmp/skin_making/skin.css
#   bash apply_skin.sh --css /tmp/skin_making/skin.css --rollback-point
#
# 幂等：重复运行先剥离旧皮肤块（通过 WORKBUDDY_SKIN 标记识别）再重注入。
#
# ⚠️  关键：Electron 37 对 asar 内文件校验 SHA256 integrity hash。
#     不能用删除 integrity 字段的方式做二进制手术，否则 CSS 会被静默拒绝加载。
#     本脚本使用 @electron/asar 的 extract + pack，自动生成正确的 integrity。
###############################################################################
set -euo pipefail
unset NODE_OPTIONS

# ---------- 解析参数 ----------
SKIN_CSS=""
ROLLBACK_HINT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --css|-c) SKIN_CSS="$2"; shift 2;;
    --rollback-point) ROLLBACK_HINT="$2"; shift 2;;
    *) shift;;
  esac
done

[ -n "$SKIN_CSS" ] || { echo "用法: bash apply_skin.sh --css <path_to_skin.css>"; exit 1; }
[ -f "$SKIN_CSS" ] || { echo "ERROR: 皮肤 CSS 不存在: $SKIN_CSS"; exit 1; }

APP="/Applications/WorkBuddy.app"
ASAR="$APP/Contents/Resources/app.asar"
WORK="/tmp/wb_ambient_$(date +%s)"
STAMP="$(date +%Y%m%d_%H%M%S)"
BAK="$HOME/WorkBuddy/App_app.asar.bak.$STAMP"

log(){ printf "\033[1;36m[AmbientSkin]\033[0m %s\n" "$*"; }
die(){ printf "\033[1;31m[FAIL]\033[0m %s\n" "$*" >&2; exit 1; }

[ -d "$APP" ]  || die "未找到 $APP"
[ -f "$ASAR" ] || die "未找到 app.asar: $ASAR"

# 定位 node
NODE=""
for c in "$HOME"/.workbuddy/binaries/node/versions/*/bin/node; do [ -x "$c" ] && NODE="$c" && break; done
[ -z "$NODE" ] && NODE="$(command -v node || true)"
[ -n "$NODE" ] || die "找不到 node"

# 定位 asar 工具
ASAR_BIN=""
for c in "$HOME/.workbuddy/binaries/node/workspace/node_modules/.bin/asar" \
         "$(dirname "$0")/../node_modules/.bin/asar"; do
  [ -x "$c" ] && ASAR_BIN="$c" && break
done
asar_extract(){ [ -n "$ASAR_BIN" ] && "$ASAR_BIN" extract "$@" || npx --yes @electron/asar extract "$@"; }
asar_pack(){    [ -n "$ASAR_BIN" ] && "$ASAR_BIN" pack "$@"    || npx --yes @electron/asar pack "$@"; }

# 提取 entitlements（可能为空）
codesign -d --entitlements :- "$APP" > /tmp/wb_ent.plist 2>/dev/null || true
ENT_FLAG=""
if [ -s /tmp/wb_ent.plist ]; then ENT_FLAG="--entitlements /tmp/wb_ent.plist"; fi

log "node=$NODE  asar=${ASAR_BIN:-npx}  css=$SKIN_CSS"

# ---------- 1. 解包 asar ----------
log "解包 asar..."
rm -rf "$WORK"; mkdir -p "$WORK"
asar_extract "$ASAR" "$WORK" || die "解包失败"

# ---------- 2. 找到主 CSS 文件（文件名含 hash，可能随版本变化） ----------
MAIN="$(ls "$WORK"/renderer/assets/index-*.css 2>/dev/null | head -1)"
[ -n "$MAIN" ] && [ -f "$MAIN" ] || die "未找到 renderer/assets/index-*.css"
log "主样式: ${MAIN#$WORK/}"

# ---------- 3. 幂等剥离旧皮肤 ----------
if grep -q "WORKBUDDY_SKIN" "$MAIN"; then
  log "检测到旧皮肤块，先剥离（幂等）..."
  "$NODE" -e '
    const fs=require("fs"); const f=process.argv[1];
    let s=fs.readFileSync(f,"utf8");
    const a=s.indexOf("/* WORKBUDDY_SKIN");
    const e=s.lastIndexOf("/* END SKIN */");
    if(a>=0 && e>a){ s=s.slice(0,a)+s.slice(e+"/* END SKIN */".length); fs.writeFileSync(f,s); }
  ' "$MAIN"
fi

# ---------- 4. 注入新皮肤 CSS ----------
log "注入皮肤 CSS ($(du -h "$SKIN_CSS" | cut -f1))..."
printf "\n" >> "$MAIN"
cat "$SKIN_CSS" >> "$MAIN"

# 清理 index.html 中可能残留的 skin.css <link>
IDX="$WORK/renderer/index.html"
if [ -f "$IDX" ] && grep -q "skin.css" "$IDX"; then
  log "移除 index.html 中残留的 skin.css <link>..."
  "$NODE" -e 'const fs=require("fs");const f=process.argv[1];let s=fs.readFileSync(f,"utf8");s=s.replace(/<link[^>]*skin\.css[^>]*>\s*/gi,"");fs.writeFileSync(f,s);' "$IDX"
fi

grep -q "WORKBUDDY_SKIN" "$MAIN" || die "注入后未检出皮肤标识，中止"

# ---------- 5. 重打包 asar ----------
log "重打包 asar..."
NEW="/tmp/new_app_$STAMP.asar"
asar_pack "$WORK" "$NEW" || die "重打包失败"
[ -f "$NEW" ] || die "未生成新 asar"
log "新 asar 大小: $(du -h "$NEW" | cut -f1)"

# ---------- 6. 退出 WorkBuddy ----------
log "退出 WorkBuddy..."
osascript -e 'tell application "WorkBuddy" to quit' 2>/dev/null || true
for i in $(seq 1 12); do pgrep -f "WorkBuddy.app/Contents/MacOS" >/dev/null 2>&1 || break; sleep 1; done
pkill -f "WorkBuddy.app/Contents/MacOS" 2>/dev/null || true
sleep 2

# ---------- 7. 备份 + 替换 ----------
log "备份原始 asar -> $BAK"
cp "$ASAR" "$BAK" || die "备份失败（中止，绝不无备份替换）"
cp "$NEW" "$ASAR" || die "替换失败"

# ---------- 8. 重签 + 去隔离 ----------
log "重签（ENT_FLAG=${ENT_FLAG:-<ad-hoc>}）..."
codesign --force --deep --sign - $ENT_FLAG "$APP" \
  || { log "重签失败，回滚..."; cp "$BAK" "$ASAR"; codesign --force --deep --sign - $ENT_FLAG "$APP" || true; die "已回滚，请检查"; }
xattr -cr "$APP" || true

# ---------- 9. 自检 ----------
CNT="$(grep -a -c "WORKBUDDY_SKIN" "$ASAR" 2>/dev/null || echo 0)"
[ "$CNT" -gt 0 ] || die "自检失败：asar 内未检出皮肤标识"
codesign --verify --verbose=2 "$APP" >/dev/null 2>&1 || die "自检失败：签名无效"
log "皮肤标识命中=$CNT  签名有效"

# ---------- 10. 重启 ----------
log "重启 WorkBuddy..."
open "$APP"
log "Done! 回滚点: $BAK"
log "若界面异常: bash $(dirname "$0")/rollback.sh \"$BAK\""
