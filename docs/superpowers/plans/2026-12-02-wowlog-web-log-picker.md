# 网页服务启动后选择日志文件 — 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `python -m wowlog --web` 启动空报告服务，页面按钮选择本地日志并上传解析。

**Architecture:** 浏览器把日志原始字节 `POST /api/upload` 到本机服务；服务写入临时文件调用现有 `build_report`，成功后替换内存中的 `Report`。CLI 的 `--web` 参数改为可选路径，保留旧用法。

**Tech Stack:** Python 3.13 标准库（`ThreadingHTTPServer`、`tempfile`、`threading`）、vanilla HTML/CSS/JS。

**Design:** `docs/superpowers/specs/2026-12-02-wowlog-web-log-picker-design.md`

---

### Task 1: 报告文件名覆盖 + 服务端上传与空报告

**Files:**
- Modify: `wowlog/report.py`
- Modify: `wowlog/web_server.py`
- Test: `tests/test_web.py`, `tests/test_report.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_report.py` 增加：

```python
def test_build_report_uses_display_file_name(self):
    lines = [ZONE_INSTANCE, COMBATANT, damage_line(...)]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "temp-name.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        report = build_report(str(path), Roster("我-服务器"), file_name="原始日志.txt")
    self.assertEqual(report.file_name, "原始日志.txt")
```

（复用该文件已有的日志行构造函数。）

在 `tests/test_web.py` 增加导入与测试：

```python
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from wowlog.report import build_report
from wowlog.roster import Roster
```

```python
UPLOAD_LOG = (
    '12/1/2026 22:23:05.9268  ZONE_CHANGE,229,"黑石塔",1\n'
    "12/1/2026 22:23:06.0000  COMBATANT_INFO,Player-1,0\n"
    '12/1/2026 22:23:07.0000  ENCOUNTER_START,1,"首领",1,5,229\n'
    '12/1/2026 22:23:08.0000  SPELL_DAMAGE,Player-1,"我-服务器",0x512,0x80000000,'
    'Creature-1,"怪",0xa48,0x80000000,133,"火球术",0x4,Creature-1,'
    "0000000000000000,100,100," + ",".join(["0"] * 15) + ",500,0,-1,4,0,0,0,nil,nil,nil,ST\n"
    '12/1/2026 22:23:10.0000  ENCOUNTER_END,1,"首领",1,5,1,2000\n'
).encode("utf-8")


def upload(base: str, name: str, body: bytes):
    request = Request(
        f"{base}/api/upload?name={quote(name)}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/octet-stream"},
    )
    with urlopen(request, timeout=5) as response:
        return response.status, json.loads(response.read().decode("utf-8"))
```

```python
class EmptyReportTest(unittest.TestCase):
    def setUp(self):
        self.server = ReportHTTPServer(("127.0.0.1", 0), None)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_report_endpoint_is_empty(self):
        with urlopen(self.base + "/api/report", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertIsNone(payload["file"])
        self.assertEqual(payload["scopes"], [])
        self.assertEqual(payload["fight_count"], 0)

    def test_summary_requires_file(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/summary?scope=all", timeout=5)
        self.assertEqual(caught.exception.code, 409)
        payload = json.loads(caught.exception.read().decode("utf-8"))
        self.assertIn("请先选择日志文件", payload["error"])

    def test_detail_requires_file(self):
        with self.assertRaises(HTTPError) as caught:
            urlopen(self.base + "/api/detail?scope=all&player=x", timeout=5)
        self.assertEqual(caught.exception.code, 409)


class UploadTest(unittest.TestCase):
    def setUp(self):
        self.loaded_paths = []

        def loader(path: str, file_name: str):
            self.loaded_paths.append(path)
            return build_report(path, Roster("我-服务器"), file_name=file_name)

        self.server = ReportHTTPServer(("127.0.0.1", 0), None, loader=loader)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_upload_then_summary_and_detail(self):
        status, payload = upload(self.base, "日志.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "日志.txt")
        self.assertEqual(payload["boss_count"], 1)

        with urlopen(self.base + "/api/summary?scope=boss", timeout=5) as response:
            summary = json.loads(response.read().decode("utf-8"))
        self.assertEqual(summary["total"], 500)

        detail_url = f"{self.base}/api/detail?scope=boss&player=Player-1"
        with urlopen(detail_url, timeout=5) as response:
            detail = json.loads(response.read().decode("utf-8"))
        self.assertEqual(detail["spells"][0]["name"], "火球术")

        self.assertEqual(len(self.loaded_paths), 1)
        self.assertFalse(Path(self.loaded_paths[0]).exists())

    def test_second_upload_replaces_report(self):
        upload(self.base, "one.txt", UPLOAD_LOG)
        status, payload = upload(self.base, "two.txt", UPLOAD_LOG)
        self.assertEqual(status, 200)
        self.assertEqual(payload["file"], "two.txt")

    def test_upload_without_loader_returns_400(self):
        server = ReportHTTPServer(("127.0.0.1", 0), sample_report())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{server.server_port}"
        try:
            with self.assertRaises(HTTPError) as caught:
                upload(base, "x.txt", UPLOAD_LOG)
            self.assertEqual(caught.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_oversized_upload_returns_413(self):
        from unittest.mock import patch

        with patch("wowlog.web_server.MAX_UPLOAD_BYTES", 10):
            with self.assertRaises(HTTPError) as caught:
                upload(self.base, "big.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 413)

    def test_missing_content_length_returns_411(self):
        import http.client

        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.putrequest("POST", "/api/upload?name=x.txt")
            connection.endheaders()
            response = connection.getresponse()
            self.assertEqual(response.status, 411)
        finally:
            connection.close()

    def test_parse_failure_returns_400_and_server_stays_up(self):
        def broken_loader(path: str, file_name: str):
            raise OSError("bad log")

        self.server.loader = broken_loader
        with self.assertRaises(HTTPError) as caught:
            upload(self.base, "bad.txt", UPLOAD_LOG)
        self.assertEqual(caught.exception.code, 400)

        with urlopen(self.base + "/api/report", timeout=5) as response:
            self.assertEqual(response.status, 200)
```

在 `WebServerTest` 增加静态资源结构测试（在 Task 3 实现前端后才会通过，因此放在 Task 3 执行；此处不要提前添加）。

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_web.py tests/test_report.py -v`
Expected: 新增测试失败（`build_report` 无 `file_name`、上传路由 404、空报告 500/404、页面无按钮）。

- [ ] **Step 3: 修改 `build_report`**

```python
def build_report(
    path: str,
    roster: Roster,
    silence_seconds: float = 5.0,
    file_name: str | None = None,
) -> Report:
    ...
    return builder.build(file_name or path)
```

- [ ] **Step 4: 修改 `wowlog/web_server.py`**

导入：`tempfile`、`threading`、`Callable`（如加类型）、`Path` 已有。

常量：

```python
MAX_UPLOAD_BYTES = 512 * 1024 * 1024
UPLOAD_CHUNK = 64 * 1024
```

`ReportHTTPServer`：

```python
class ReportHTTPServer(ThreadingHTTPServer):
    def __init__(self, address, report: Report | None = None, loader=None) -> None:
        super().__init__(address, ReportRequestHandler)
        self.report = report
        self.loader = loader
        self.load_lock = threading.Lock()
```

`ReportRequestHandler`：

- 将 `do_GET` 改为 `_route_get` + 异常包装；增加 `do_POST` → `_route_post`。
- `_report_payload()` 统一返回报告 JSON；`report is None` 时返回 `{"file": None, "fight_count": 0, "boss_count": 0, "scopes": []}`。
- `/api/summary`、`/api/detail` 开头：`if self.server.report is None: 409 {"error": "请先选择日志文件"}`。
- `/api/upload` 按设计文档 4.3 实现：校验 loader、Content-Length（411/400）、大小（413）、文件名 basename、临时文件分块写入、锁内调用 loader、替换 `self.server.report`、finally 删除临时文件、成功返回 `_report_payload()`。

`serve`：

```python
def serve(
    report: Report | None = None,
    port: int = 8765,
    open_browser: bool = True,
    loader=None,
) -> int:
    ...
    server = ReportHTTPServer(("127.0.0.1", port), report, loader)
```

- [ ] **Step 5: 运行测试确认通过**

Run: `python -m pytest tests/test_web.py tests/test_report.py -v`
Run: `python -m pytest -q`
Expected: PASS。

- [ ] **Step 6: 提交**

```bash
git add wowlog/report.py wowlog/web_server.py tests/test_web.py tests/test_report.py
git commit -m "feat: accept uploaded combat logs from the web page

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 2: CLI `--web` 可选日志路径

**Files:**
- Modify: `wowlog/main.py`
- Test: `tests/test_main.py`

- [ ] **Step 1: 写失败测试**

在 `WebCommandTest` 增加：

```python
def test_web_without_file_starts_empty(self):
    with tempfile.TemporaryDirectory() as directory:
        config_path = Path(directory) / "absent.json"
        buffer = io.StringIO()
        with patch("wowlog.main.CONFIG_PATH", config_path):
            with patch("wowlog.main.serve", return_value=0) as serve_mock:
                with contextlib.redirect_stdout(buffer):
                    code = main(["--web", "--no-browser"])
        self.assertEqual(code, 0)
        self.assertIn("请在网页中选择日志文件", buffer.getvalue())
        self.assertIsNone(serve_mock.call_args.args[0])
        self.assertTrue(callable(serve_mock.call_args.kwargs["loader"]))
        self.assertFalse(serve_mock.call_args.kwargs["open_browser"])
```

- [ ] **Step 2: 运行测试确认失败**

Run: `python -m pytest tests/test_main.py::WebCommandTest::test_web_without_file_starts_empty -v`
Expected: FAIL。

- [ ] **Step 3: 实现**

- `--web` 改为 `nargs="?"`、`const=""`、`metavar="LOGFILE"`。
- 冲突判断改为 `if args.replay and args.web is not None:`。
- `if args.web is not None:`：仅当 `args.web` 非空时校验文件；端口校验不变；调用 `run_web(args.web or None, ...)`。
- `run_web(path: str | None, ...)`：
  - 定义 `loader(log_path, file_name)`，每次新建 `Roster(config.player_name)` 并调用 `build_report(..., file_name=file_name)`。
  - 有路径：打印 `正在解析日志...`，用 loader 解析，OSError → 2。
  - 无路径：打印 `请在网页中选择日志文件`。
  - 返回 `serve(report, port=port, open_browser=open_browser, loader=loader)`。
- `--web <路径>`、`--replay`、端口/冲突行为保持不变。

- [ ] **Step 4: 运行测试**

Run: `python -m pytest tests/test_main.py -v`
Run: `python -m pytest -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add wowlog/main.py tests/test_main.py
git commit -m "feat: start web report without a log file

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 3: 页面文件选择按钮与上传状态

**Files:**
- Modify: `wowlog/web/index.html`
- Modify: `wowlog/web/app.js`
- Modify: `wowlog/web/style.css`
- Test: `tests/test_web.py`（结构断言，Task 1 已写）

- [ ] **Step 1: 写结构测试并确认失败**

在 `WebServerTest` 增加：

```python
def test_page_has_log_picker(self):
    _, _, body = self._get("/")
    text = body.decode("utf-8")
    self.assertIn('id="pick-file"', text)
    self.assertIn('id="log-file"', text)

def test_app_js_uploads_log(self):
    _, _, body = self._get("/app.js")
    self.assertIn("/api/upload", body.decode("utf-8"))
```

Run: `python -m pytest tests/test_web.py::WebServerTest::test_page_has_log_picker tests/test_web.py::WebServerTest::test_app_js_uploads_log -v`
Expected: FAIL。

- [ ] **Step 2: 修改 `index.html`**

顶栏改为：

```html
<header class="topbar">
  <div class="title-block">
    <h1>战斗日志伤害分析</h1>
    <p id="file-name" class="subtitle"></p>
  </div>
  <div class="topbar-actions">
    <div class="file-actions">
      <button type="button" id="pick-file" class="pick-btn">选择日志文件</button>
      <input type="file" id="log-file" accept=".txt,text/plain" hidden>
    </div>
    <div class="scope-controls">
      ...现有按钮与单场下拉保持不变...
    </div>
  </div>
</header>
```

- [ ] **Step 3: 修改 `style.css`**

```css
.topbar-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 16px;
}

.file-actions {
  display: flex;
  align-items: center;
}

.pick-btn {
  border: 1px solid var(--accent);
  border-radius: 6px;
  padding: 8px 16px;
  background: transparent;
  color: var(--accent);
  cursor: pointer;
  font: inherit;
}

.pick-btn:hover {
  background: rgba(169, 112, 255, 0.14);
}

.pick-btn:disabled,
.scope-btn:disabled,
.fight-select-label select:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
```

检查窄屏规则（文件末尾 media query）仍正常。

- [ ] **Step 4: 修改 `app.js`**

新增引用：

```js
const pickButton = document.getElementById("pick-file");
const fileInput = document.getElementById("log-file");
let uploading = false;
```

删除 `fightScopesPopulated`，`populateFightScopes()` 改为先清空再填充：

```js
function populateFightScopes() {
  while (fightSelect.options.length > 1) fightSelect.remove(1);
  const fightScopes = state.report.scopes.filter((scope) => scope.kind === "fight");
  for (const scope of fightScopes) {
    const option = document.createElement("option");
    option.value = scope.id;
    option.textContent = scope.label;
    fightSelect.appendChild(option);
  }
}
```

新增：

```js
function setScopeControlsEnabled(enabled) {
  for (const button of scopeButtons) button.disabled = !enabled;
  fightSelect.disabled = !enabled;
}

function wireFilePicker() {
  pickButton.addEventListener("click", () => {
    if (!uploading) fileInput.click();
  });
  fileInput.addEventListener("change", () => {
    const file = fileInput.files && fileInput.files[0];
    fileInput.value = "";
    if (file && !uploading) uploadLog(file);
  });
}

async function uploadLog(file) {
  uploading = true;
  state.requestId += 1;
  pickButton.disabled = true;
  setScopeControlsEnabled(false);
  const previousName = state.report ? state.report.file : "";
  fileName.textContent = file.name;
  content.innerHTML = '<div class="state">正在解析日志...</div>';
  try {
    const response = await fetch(
      `/api/upload?name=${encodeURIComponent(file.name)}`,
      { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: file },
    );
    const text = await response.text();
    let report;
    try {
      report = JSON.parse(text);
    } catch (error) {
      throw new Error(`HTTP ${response.status}`);
    }
    if (!response.ok) throw new Error(report.error || `HTTP ${response.status}`);
    state.report = report;
    state.summary = null;
    state.scope = "all";
    populateFightScopes();
    updateScopeUi();
    fileName.textContent = report.file || file.name;
    setScopeControlsEnabled(true);
    if (report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    await selectScope("all");
  } catch (error) {
    fileName.textContent = previousName;
    if (state.summary) {
      renderSummary(state.summary, `上传失败：${error.message || error}`);
    } else {
      content.innerHTML = `<div class="state error">上传失败：${escapeHtml(error.message || error)}</div>`;
    }
  } finally {
    uploading = false;
    pickButton.disabled = false;
    setScopeControlsEnabled(state.report !== null);
  }
}
```

`selectScope` 开头增加：

```js
if (uploading || !state.report || !state.report.file) return;
```

`init` 改为：

```js
async function init() {
  wireFilePicker();
  try {
    state.report = await getJson("/api/report");
    fileName.textContent = state.report.file || "";
    if (!state.report.file) {
      setScopeControlsEnabled(false);
      showEmpty("请选择日志文件");
      return;
    }
    setScopeControlsEnabled(true);
    populateFightScopes();
    if (state.report.fight_count === 0) {
      showEmpty("未找到副本战斗");
      return;
    }
    if (state.scope === "all") await selectScope("all");
  } catch (error) {
    setScopeControlsEnabled(false);
    showError(error);
  }
}
```

- [ ] **Step 5: 运行结构测试与全量测试**

Run: `python -m pytest tests/test_web.py -v`
Run: `python -m pytest -q`
Expected: PASS。

- [ ] **Step 6: 手动检查 JS**

无 Node，逐行检查：括号/模板字符串、`finally` 恢复、旧请求失效、空状态、上传失败保留旧报告。

- [ ] **Step 7: 提交**

```bash
git add wowlog/web/index.html wowlog/web/app.js wowlog/web/style.css
git commit -m "feat: add log file picker to web report

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 4: README 与真实日志上传验证

**Files:**
- Modify: `README.md`

- [ ] **Step 1: 更新 README**

将网页回放示例改为：

```bash
python -m wowlog --web
```

说明：

- 启动后在页面顶部点击「选择日志文件」。
- 仍可直接指定路径：`python -m wowlog --web "日志路径"`。
- `--port`、`--no-browser` 不变。
- 上传只在 `127.0.0.1` 内进行，解析后删除临时文件。

- [ ] **Step 2: 真实日志上传验证**

写临时脚本（仓库外）：
- 以 `python -m wowlog --web --no-browser --port <free>` 启动；
- 读取 45 MB 黑石塔日志字节，`POST /api/upload?name=WoWCombatLog-120126_222305.txt`；
- 核对返回 `file`、`boss_count=14`；
- 核对 `/api/summary?scope=boss` 总伤害 1,550,579；
- 核对米凯拉 `scope=all` 总伤害 1,361,914；
- 核对服务端临时文件已删除（loader 路径不存在）；
- 结束后终止进程、释放端口。

- [ ] **Step 3: 全量测试**

Run: `python -m pytest -q`
Expected: 全部 PASS。

- [ ] **Step 4: 提交**

```bash
git add README.md
git commit -m "docs: document choosing logs from the web page

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

## 计划自检

- [ ] 所有设计文档要求都有任务：CLI（Task 2）、上传/空报告（Task 1）、页面（Task 3）、文档与真实验证（Task 4）。
- [ ] 无 TBD/占位符。
- [ ] 类型与名称一致：`loader`、`ReportHTTPServer.report/loader/load_lock`、`MAX_UPLOAD_BYTES`、`build_report(..., file_name=)`、`/api/upload`。
- [ ] 每个任务包含测试、验证命令与提交步骤。
