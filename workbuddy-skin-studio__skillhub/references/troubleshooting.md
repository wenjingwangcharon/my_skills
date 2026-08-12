# Troubleshooting — WorkBuddy Skin Studio

## Symptom: no 🎨 menu after apply
1. Read `apply-result.txt` in the skill dir: `OK …` means injection succeeded → the running WorkBuddy may not be the debug instance; restart WorkBuddy once more (the skin only attaches to the CDP-launched instance).
2. `FAIL: CDP not ready` → WorkBuddy did not come up with the debug port. Ensure no second instance is holding the user-data dir, then re-run step 4.
3. `FAIL: WorkBuddy.exe not found` → set `WB_EXE` explicitly to the install path.
4. `FAIL: cli.mjs missing` → set `WB_REPO` to the cloned repo root.

## Symptom: PowerShell `apply.ps1` errors with "unexpected }"
Do **not** debug the repo's PowerShell script. PowerShell 5.1 mis-parses `$env:ProgramFiles(x86)` and similar patterns, producing spurious brace errors at the `while`/`else` closes even when the file is balanced. Use the bundled `scripts/apply-node.mjs` instead, which avoids PowerShell entirely.

## Symptom: theme files fail to load / blank skin
Clone path contains non-ASCII characters (e.g. `F:\缓存\...`). Re-clone to an ASCII path such as `C:\Users\<user>\workbuddy-skin-studio`.

## Symptom: agent session dies and skin never applies
The apply step killed WorkBuddy before injection finished. Cause: the launcher was run *inside* the agent session (inline or background task), and the agent's process tree is hosted by WorkBuddy.exe. Fix: launch fully detached with `cmd //c 'start "" node apply-node.mjs <theme>'` so the launcher survives the restart.

## Verify CDP independently
```bash
curl -s -m 3 http://127.0.0.1:9223/json/list
```
A JSON array containing a `page` whose `url` includes `renderer/index.html` means the debug instance is ready.

## Restore native look
```bash
node <REPO>/src/cli.mjs pause
```
