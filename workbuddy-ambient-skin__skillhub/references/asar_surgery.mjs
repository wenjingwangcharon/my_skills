/**
 * asar_surgery.mjs — Asar 二进制手术参考实现
 * ============================================
 * 
 * 直接修改 asar header 中的 offset/size/integrity，把新 CSS 追加到文件末尾。
 * 不需要全量解包+重打包，速度快，但需要手动处理 Pickle 格式和 integrity 计算。
 * 
 * ⚠️  关键：必须计算并写入正确的 SHA256 integrity hash（含分块 hash）。
 *     如果删除 integrity 字段，Electron 37+ 会静默拒绝加载该 CSS 文件。
 * 
 * 用法：
 *   node asar_surgery.mjs <asar_path> <skin_css_path> <output_path>
 * 
 * 依赖：
 *   npm install @electron/asar
 */

import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const asar = require('@electron/asar');
const crypto = require('node:crypto');

// ---------- Pickle 格式工具 ----------
// asar header 使用 Chromium Pickle 格式：
// sizePickle: [4 bytes: payloadSize=4] [4 bytes: headerBufLength]
// headerPickle: [4 bytes: payloadSize] [4 bytes: stringLen] [stringBytes] [padding to 4-byte align]

function createSizePickle(headerBufLength) {
  const buf = Buffer.alloc(8);
  buf.writeUInt32LE(4, 0);                    // payload size = 4
  buf.writeUInt32LE(headerBufLength, 4);       // the value
  return buf;
}

function createHeaderPickle(jsonStr) {
  const strBuf = Buffer.from(jsonStr, 'utf8');
  const strLen = strBuf.length;
  const alignedLen = strLen + ((4 - (strLen % 4)) % 4);
  const payloadSize = 4 + alignedLen;
  const totalSize = 4 + payloadSize;
  const buf = Buffer.alloc(totalSize);
  buf.writeUInt32LE(payloadSize, 0);
  buf.writeUInt32LE(strLen, 4);
  strBuf.copy(buf, 8);
  return buf;
}

// ---------- 主流程 ----------

/**
 * @param {string} asarPath  原始 asar 路径
 * @param {string} skinCssPath  皮肤 CSS 文件路径
 * @param {string} outPath  输出 asar 路径
 */
function surgery(asarPath, skinCssPath, outPath) {
  // --- 1. 读取原始 header ---
  console.log('Reading original asar header...');
  const raw = asar.getRawHeader(asarPath);
  const origHeaderSize = raw.headerSize;
  const origHeaderStr = raw.headerString;
  const header = JSON.parse(origHeaderStr);

  console.log('Header size:', origHeaderSize);

  // --- 2. 找到 CSS 文件（递归搜索） ---
  function findFileEntry(obj, prefix, target) {
    for (const key in obj.files) {
      const e = obj.files[key];
      const full = prefix + key;
      if (e.files) {
        const r = findFileEntry(e, full + '/', target);
        if (r) return r;
      } else if (full === target) {
        return { parent: obj, key, entry: e, path: full };
      }
    }
    return null;
  }

  // ⚠️ CSS 文件名含 hash，会随版本变化。这里用 glob 先找到实际文件名。
  // apply_skin.sh 用的是 extract + pack 方式，不需要硬编码文件名。
  const cssFileName = findCssFileName(asarPath);
  const cssPath = `renderer/assets/${cssFileName}`;
  const cssEntry = findFileEntry(header, '', cssPath);
  if (!cssEntry) {
    console.error('CSS file not found:', cssPath);
    process.exit(1);
  }

  console.log('CSS file:', cssPath);
  console.log('  offset:', cssEntry.entry.offset);
  console.log('  size:', cssEntry.entry.size);
  console.log('  integrity:', cssEntry.entry.integrity ? 'yes' : 'no');

  // --- 3. 读取原始 CSS 内容 ---
  const origDataSize = fs.statSync(asarPath).size - 8 - origHeaderSize;
  const origCss = asar.extractFile(asarPath, cssPath).toString('utf8');
  console.log('Original CSS size:', origCss.length, 'bytes');

  // 幂等：剥离旧皮肤
  let baseCss = origCss;
  if (origCss.includes('WORKBUDDY_SKIN')) {
    console.log('  Stripping old skin...');
    const s = origCss.indexOf('/* WORKBUDDY_SKIN');
    const e = origCss.lastIndexOf('/* END SKIN */');
    if (s >= 0 && e > s) {
      baseCss = origCss.slice(0, s) + origCss.slice(e + '/* END SKIN */'.length);
    }
  }

  // --- 4. 构建修改后的 CSS ---
  const skinCss = fs.readFileSync(skinCssPath, 'utf8');
  const modifiedCss = baseCss + '\n' + skinCss;
  const modifiedCssBuf = Buffer.from(modifiedCss, 'utf8');
  console.log('Modified CSS size:', modifiedCssBuf.length, 'bytes');

  // --- 5. 更新 header ---
  const newCssOffset = String(origDataSize);
  const newCssSize = modifiedCssBuf.length;

  cssEntry.entry.offset = newCssOffset;
  cssEntry.entry.size = newCssSize;

  // ★★★ 关键：计算 SHA256 integrity hash ★★★
  // Electron 37+ 校验 integrity，缺失或不匹配会静默拒绝加载
  const fullHash = crypto.createHash('sha256').update(modifiedCssBuf).digest('hex');
  const blockSize = 4 * 1024 * 1024; // 4MB，Electron 默认
  const blocks = [];
  for (let i = 0; i < modifiedCssBuf.length; i += blockSize) {
    const chunk = modifiedCssBuf.subarray(i, Math.min(i + blockSize, modifiedCssBuf.length));
    blocks.push(crypto.createHash('sha256').update(chunk).digest('hex'));
  }
  cssEntry.entry.integrity = {
    algorithm: 'SHA256',
    hash: fullHash,
    blockSize: blockSize,
    blocks: blocks
  };
  console.log('  Set integrity: hash=' + fullHash.substring(0, 16) + '... blocks=' + blocks.length);

  // 序列化新 header
  const newJsonStr = JSON.stringify(header);
  console.log('JSON growth:', newJsonStr.length - origHeaderStr.length, 'bytes');

  // --- 6. 构建 Pickle 格式 ---
  const headerBuf = createHeaderPickle(newJsonStr);
  const sizeBuf = createSizePickle(headerBuf.length);

  if (headerBuf.length !== origHeaderSize) {
    console.log('⚠️ Header size changed! Data offsets shift, but relative offsets remain valid.');
  }

  // --- 7. 写入新 asar ---
  console.log('Writing new asar...');
  const outFd = fs.openSync(outPath, 'w');
  fs.writeSync(outFd, sizeBuf);
  fs.writeSync(outFd, headerBuf);

  // 复制原始数据段
  const inFd = fs.openSync(asarPath, 'r');
  const dataStart = 8 + origHeaderSize;
  const chunkSize = 4 * 1024 * 1024;
  let remaining = origDataSize;
  let pos = dataStart;
  const copyBuf = Buffer.alloc(chunkSize);
  while (remaining > 0) {
    const read = Math.min(chunkSize, remaining);
    fs.readSync(inFd, copyBuf, 0, read, pos);
    fs.writeSync(outFd, copyBuf, 0, read);
    pos += read;
    remaining -= read;
  }

  // 追加修改后的 CSS
  console.log('Appending modified CSS...');
  fs.writeSync(outFd, modifiedCssBuf);

  fs.closeSync(outFd);
  fs.closeSync(inFd);

  const newSize = fs.statSync(outPath).size;
  const origSize = fs.statSync(asarPath).size;
  console.log('✅ New asar:', outPath);
  console.log('   Original:', origSize, '  New:', newSize, '  Diff:', newSize - origSize);

  // 验证
  try {
    const testRaw = asar.getRawHeader(outPath);
    console.log('✅ Header readable, headerSize:', testRaw.headerSize);
    const testCss = asar.extractFile(outPath, cssPath).toString('utf8');
    console.log('✅ CSS extractable, size:', testCss.length);
    console.log('   Contains skin:', testCss.includes('WORKBUDDY_SKIN'));
  } catch (e) {
    console.error('❌ Verification failed:', e.message);
  }
}

/** 从 asar 中找到主 CSS 文件名 */
function findCssFileName(asarPath) {
  const raw = asar.getRawHeader(asarPath);
  const header = JSON.parse(raw.headerString);
  
  function search(obj, prefix) {
    for (const key in obj.files) {
      const e = obj.files[key];
      const full = prefix + key;
      if (e.files) {
        const r = search(e, full + '/');
        if (r) return r;
      } else if (full.match(/^renderer\/assets\/index-.*\.css$/)) {
        return full;
      }
    }
    return null;
  }
  
  const found = search(header, '');
  if (!found) {
    console.error('Cannot find renderer/assets/index-*.css in asar');
    process.exit(1);
  }
  return found.split('/').pop();
}

// CLI 入口
const args = process.argv.slice(2);
if (args.length < 3) {
  console.log('用法: node asar_surgery.mjs <asar_path> <skin_css_path> <output_path>');
  process.exit(1);
}
surgery(args[0], args[1], args[2]);
