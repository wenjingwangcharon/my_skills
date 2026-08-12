// WorkBuddy Skin Studio - reliable Node launcher (Windows)
// Kills WorkBuddy, relaunches it with the CDP debug port, waits for the
// renderer, then injects the chosen theme via the repo's cli.mjs.
//
// Intended to be launched DETACHED (e.g. `cmd //c start "" node apply-node.mjs <theme>`)
// so it survives the WorkBuddy restart killing the agent's own process tree.
//
// Env overrides:
//   WB_EXE   path to WorkBuddy.exe (auto-detected if omitted)
//   WB_REPO  cloned repo root (defaults to cwd); cli.mjs is <WB_REPO>/src/cli.mjs
//   WB_NODE  node binary (defaults to process.execPath)
//   PORT     CDP port (defaults to 9223)
// First CLI arg = theme id (defaults to miku-light).

import { spawn, execSync, execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { existsSync } from "node:fs";
import { readdirSync, statSync } from "node:fs";
import { join, dirname } from "node:path";
import http from "node:http";
import fs from "node:fs";
import { setTimeout as sleep } from "node:timers/promises";

const PORT = Number(process.env.PORT) || 9223;
const THEME = process.argv[2] || "miku-light";
const REPO = process.env.WB_REPO || process.cwd();
const CLI = join(REPO, "src", "cli.mjs");
const NODE = process.env.WB_NODE || process.execPath;
const SKILL_DIR = dirname(fileURLToPath(import.meta.url));
const LOG = join(SKILL_DIR, "apply-log.txt");
const RESULT = join(SKILL_DIR, "apply-result.txt");

function log(msg) {
  const line = "[" + new Date().toISOString() + "] " + msg;
  try { fs.appendFileSync(LOG, line + "\n"); } catch {}
  console.log(line);
}

function candidateExes() {
  const env = process.env;
  const list = [
    process.env.WB_EXE,
    env.WORKBUDDY_EXE,
    env.LOCALAPPDATA && join(env.LOCALAPPDATA, "workbuddy", "WorkBuddy.exe"),
    env.LOCALAPPDATA && join(env.LOCALAPPDATA, "Programs", "workbuddy", "WorkBuddy.exe"),
    env.ProgramFiles && join(env.ProgramFiles, "WorkBuddy", "WorkBuddy.exe"),
    "D:\\DevTools\\workbuddy\\WorkBuddy.exe",
  ].filter(Boolean);
  return [...new Set(list)];
}

// Bounded recursive search for WorkBuddy.exe under a few drive roots (depth <= 4).
function walkForExe(roots, maxDepth = 4) {
  const found = [];
  const visit = (dir, depth) => {
    if (found.length || depth > maxDepth) return;
    let entries;
    try { entries = readdirSync(dir, { withFileTypes: true }); } catch { return; }
    for (const e of entries) {
      const p = join(dir, e.name);
      try {
        if (e.isDirectory()) {
          if (e.name.toLowerCase() === "node_modules" || e.name.startsWith("$") || e.name === "Windows") continue;
          visit(p, depth + 1);
        } else if (e.name === "WorkBuddy.exe") {
          found.push(p);
          return;
        }
      } catch { /* skip */ }
    }
  };
  for (const r of roots) visit(r, 0);
  return found;
}

function findExe() {
  for (const c of candidateExes()) {
    if (existsSync(c)) return c;
  }
  const roots = ["C:\\", "D:\\"].filter((d) => existsSync(d));
  const hits = walkForExe(roots);
  return hits[0] || null;
}

function killWb() {
  try {
    execSync("taskkill /f /im WorkBuddy.exe", { stdio: "ignore" });
    log("kill: taskkill sent");
  } catch (e) {
    log("kill: taskkill error (maybe no running process): " + e.message);
  }
}

function cdpReady() {
  return new Promise((resolve) => {
    const req = http.get("http://127.0.0.1:" + PORT + "/json/list", (res) => {
      let data = "";
      res.on("data", (c) => (data += c));
      res.on("end", () => {
        try {
          const arr = JSON.parse(data);
          resolve(arr.some((p) => p.type === "page" && String(p.url).includes("renderer/index.html")));
        } catch { resolve(false); }
      });
    });
    req.on("error", () => resolve(false));
    req.setTimeout(1000, () => { req.destroy(); resolve(false); });
  });
}

async function waitCdp(timeoutMs = 30000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await cdpReady()) return true;
    await sleep(400);
  }
  return false;
}

async function main() {
  fs.writeFileSync(LOG, "");
  const exe = findExe();
  log("start: REPO=" + REPO + " CLI=" + CLI + " NODE=" + NODE + " PORT=" + PORT + " THEME=" + THEME);
  if (!existsSync(CLI)) {
    log("FAIL: cli.mjs not found at " + CLI + " (set WB_REPO to the cloned repo root)");
    fs.writeFileSync(RESULT, "FAIL: cli.mjs missing");
    process.exit(1);
  }
  if (!exe) {
    log("FAIL: WorkBuddy.exe not found; set WB_EXE");
    fs.writeFileSync(RESULT, "FAIL: WorkBuddy.exe not found");
    process.exit(1);
  }
  log("exe: " + exe);

  log("[1/4] exiting WorkBuddy ...");
  killWb();
  await sleep(2000);

  log("[2/4] relaunching with CDP port " + PORT + " ...");
  const child = spawn(exe, ["--remote-debugging-port=" + PORT], {
    detached: true,
    stdio: "ignore",
    windowsHide: false,
  });
  child.on("error", (e) => log("spawn error: " + e.message));
  child.unref();

  log("[3/4] waiting for CDP ...");
  if (!(await waitCdp())) {
    log("CDP not ready in 30s; abort");
    fs.writeFileSync(RESULT, "FAIL: CDP not ready");
    process.exit(1);
  }
  log("CDP ready");

  log("[4/4] injecting theme " + THEME);
  try {
    execFileSync(NODE, [CLI, "apply", "--port", String(PORT), "--theme", THEME], { stdio: "inherit" });
    log("DONE: skin applied");
    fs.writeFileSync(RESULT, "OK " + THEME + " @ " + new Date().toISOString());
  } catch (e) {
    log("inject error: " + e.message);
    fs.writeFileSync(RESULT, "FAIL: " + e.message);
    process.exit(1);
  }
}

main().catch((e) => {
  log("fatal: " + (e && e.stack ? e.stack : e));
  fs.writeFileSync(RESULT, "FAIL: " + (e && e.message ? e.message : e));
  process.exit(1);
});
