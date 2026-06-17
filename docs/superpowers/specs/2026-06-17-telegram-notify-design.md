# auto-pr Telegram 通知渠道 — 设计文档

- 日期:2026-06-17
- 状态:已确认设计,待写实现计划
- 分支:`feat/telegram-notify`
- 工作目录:`~/code/auto-pr`

## 1. 目标

给现有的每日汇总增加一个 **Telegram 通知渠道**,与现有的邮件渠道**并列、各自独立开关**:

- 填了 SMTP 配置 → 发邮件(现状不变)。
- 填了 Telegram 配置 → 发 Telegram。
- 两个都填 → 两个都发;互不影响,一个渠道失败不拖累另一个。

两个渠道共用 orchestrator 算出来的同一份 `stats` + `rows`(`list[ResultRow]`)。

### 已确认的关键决定

- **消息形态**:用 Telegram **Rich Messages**(Bot API 10.1,2026-06-11 发布)的 `sendRichMessage`,把汇总渲染成一张**表格**(富 HTML `<table>`),对应邮件里那张表。只用基本标签(标题/段落/表格/链接),不嵌套媒体、不花哨。
- **不做 HTML 回退**:富消息调用失败时只记日志、不降级。兜底依靠"两渠道独立 + 邮件通常仍在 + 失败有日志"。
- **不引第三方库**:用 stdlib `urllib.request` 直接打 Telegram HTTP API(与项目此前选 `smtplib` 而非 msmtp 同思路)。

### 新 API 的 schema(实现期已核实)

Rich Messages 是发布仅数日的新接口,写设计时确切 JSON schema 无法离线核实;实现期对照官网文档 + 真实发送验证后**已确认**,要点如下:

- `sendRichMessage` 请求体:`{"chat_id": ..., "rich_message": InputRichMessage}`(富内容字段名是 **`rich_message`**,不是 `content`)。
- `InputRichMessage` **只接受 `html`(或 `markdown`)字符串字段**——富排版不是结构化 block 数组,而是一段**富 HTML**。`RichBlockTable`/`RichBlockParagraph` 等类型是接收方解析后的表示,发送时不用。
- 富 HTML 支持 `<h1>`–`<h6>`、`<p>`、`<table bordered striped>`(含 `<th>/<td>`、`align`、`<caption>`)、`<a href>` 链接、`<b>`/`<i>`/`<code>` 等;命名实体只支持少数几个,务必转义 `& < > "`。
- 富消息的**确切 payload 构造完全隔离在 `build_rich_message` 一个纯函数里**,日后 schema 变动只改这里 + `send_telegram` 的 body 字段名。
- 单元测试只断言"我们构造的 HTML/结构符合预期",不连真实 API;另有一次性**真实发送验证**(用真实 bot token 发一条确认渲染)。

## 2. 现状(被修改的部分)

- `auto_pr/email_report.py`:`build_html(stats, rows)` + `send_email(config, subject, html)`,经 smtplib 发 HTML 表格邮件。
- `auto_pr/config.py`:`Config` dataclass + `load_config()`。**当前强制要求 SMTP 必填项**,缺失即抛 `ValueError`。本设计要放宽这一点。
- `auto_pr/orchestrator.py`:`run()` 末尾**无条件** `build_html` + `send_email`。本设计改成按渠道开关分发。
- `auto_pr/models.py`:`ResultRow(repo, number, title, status, note, pr_url=None)`,`status ∈ {fixed, would_fix, skipped, failed, deferred}`。不改。

## 3. 组件设计

### 3.1 新模块 `auto_pr/telegram_report.py`

与 `email_report.py` 对称,职责单一。

**`build_rich_message(stats, rows, dry_run=False) -> dict`** — 纯函数,返回 `InputRichMessage`,即 `{"html": <富 HTML 字符串>}`(随 `chat_id` 一起 POST 时放进 `rich_message` 字段;富排版结构集中在此函数)。HTML 由三部分拼成(所有动态文本经 `_esc` 转义):

1. **标题**(`<h3>`):`auto-pr 每日汇总 · <日期>`,`dry_run=True` 时前缀 `[DRY-RUN] `。
2. **总览段落**(`<p>`):`扫描 N 个仓库 · 共 X issue · 修复 Y · (dry-run 将修复 D ·) 跳过 Z · 失败 W · 未处理 U`。
3. **表格**(`<table bordered striped>`):表头 `仓库 | Issue | 状态 | 备注`;每个 `ResultRow` 一行:
   - 仓库:`row.repo`
   - Issue:`#<number> <title>`
   - 状态:emoji 文案(复用与邮件一致的映射:✅已修并提PR / 🔍将会修复(dry-run) / ⏭️跳过 / ❌修复失败 / ⏸️本次未处理)
   - 备注:修好的 → PR 链接(`row.pr_url`,做成富文本链接);否则 → `row.note`
   - 行按仓库名排序、同仓库内保持 rows 顺序(与邮件一致)。

   单元格内文本经 `_esc`(HTML 转义)防注入;PR 链接渲染成 `<a href="...">...</a>`。表格行数即 rows 数(上限很小:≤9 修复 + 跳过/未处理,不会触及消息体量上限)。

**`send_telegram(config, stats, rows, dry_run=False) -> None`** — 副作用函数:

1. `rich_message = build_rich_message(stats, rows, dry_run)`。
2. 组装请求体:`{"chat_id": config.telegram_chat_id, "rich_message": rich_message}`。
3. POST 到 `https://api.telegram.org/bot{config.telegram_bot_token}/sendRichMessage`(`urllib.request`,`Content-Type: application/json`,设超时,如 30s)。
4. 解析返回 JSON,`ok` 非真 → 抛 `RuntimeError`(含 Telegram 返回的 `description`)。
5. 不做任何回退。

> 传输层抽一个内部函数 `_post(url, payload_bytes, timeout) -> dict`,测试时 monkeypatch 它(而非真打网络),以隔离副作用。`_post` 捕获 `HTTPError` 并读取响应 body,把 Telegram 的 `description` 抛进 `RuntimeError`——否则非 2xx 只剩 "HTTP Error 400: Bad Request",真因被吞。

### 3.2 `config.py` 调整

`Config` 新增字段:`telegram_bot_token: str = ""`、`telegram_chat_id: str = ""`,以及两个派生只读属性/计算:

- `email_enabled`:SMTP 必填项(host/user/password/to)全部非空。
- `telegram_enabled`:`telegram_bot_token` 与 `telegram_chat_id` 均非空。

`load_config()` 读取新增的 `[telegram]` 段(`bot_token`、`chat_id`),并改写校验:

- 校验规则简化为唯一一条:**至少要有一个渠道开启**——`email_enabled or telegram_enabled` 必须为真,否则抛 `ValueError("至少需要配置一个通知渠道(SMTP 或 Telegram)")`。
- `email_enabled` 的定义即"SMTP 四个必填项全非空",所以**部分填写 SMTP**(如填了 host 没填 password)视为邮件渠道未开启;此时只要 TG 开着就正常运行,两者都没开才报错。
- 不再像现状那样无条件强制 SMTP 必填。

`config.example.toml` 增补:
```toml
[telegram]
bot_token = ""     # @BotFather 申请的 bot token
chat_id = ""       # 接收通知的 chat id(个人或群)
```

### 3.3 `orchestrator.py` 调整

`run()` 末尾原本的无条件发邮件,改为按渠道分发(`stats`/`rows`/`dry_run`/subject 计算逻辑不变):

```
if cfg.email_enabled:
    try: send_email(cfg, subject, build_html(stats, rows))
    except Exception as e: _log(..., f"邮件发送失败: {e}")
if cfg.telegram_enabled:
    try: send_telegram(cfg, stats, rows, dry_run=dry_run)
    except Exception as e: _log(..., f"Telegram 发送失败: {e}")
```

`send_telegram`/`build_rich_message` 通过模块级名字导入 orchestrator,便于测试 monkeypatch(与现有 `build_html`/`send_email` 一致)。subject 行的 `[DRY-RUN]`/日期/计数逻辑保持现状。

## 4. 数据流

`orchestrator.run()` 收集 `stats` + `rows`(现有逻辑)→ 依 `cfg.email_enabled` / `cfg.telegram_enabled` 分别构造并发送 → 各渠道独立 try/except + 日志 → 完成。

## 5. 错误处理

- 渠道级隔离:邮件或 TG 任一发送异常都被捕获、记日志、不影响另一渠道、不让整次运行失败。
- `send_telegram` 内:HTTP 错误、超时、`ok:false` 均抛 `RuntimeError`,由 orchestrator 捕获记录。
- 不做 HTML 回退(已确认)。
- 配置层:无任何可用渠道时 `load_config` 直接报错(早失败,避免空跑)。

## 6. 测试策略

- **`build_rich_message`**(纯函数):断言返回 `{"html": ...}`、标题(含 dry-run 标记)、总览数字、每个 issue 行(仓库/`#号 标题`/状态文案/备注)、修复行渲染成 `<a href>`、表头 `<th>` 齐全;另测含尖括号/`&`/引号的文本被正确 HTML 转义(不注入标签)。
- **`send_telegram`**:monkeypatch 传输层 `_post`,断言:URL 含正确 token、请求体含 `chat_id` 与 `rich_message.html`、`ok:true` 正常返回、`ok:false` 时抛 `RuntimeError`;另测 `_post` 在 `HTTPError` 时把响应 body 的 `description` 抛进异常。不连真实网络。
- **`config`**:新增用例——只填 TG(`telegram_enabled` 真、`email_enabled` 假、不报错)、只填邮件(现状)、两个都填(都为真)、都没填(抛 `ValueError`)。
- **`orchestrator`**:两渠道都开 → 两个 send 都被调用;只开一个 → 只调一个;TG 发送抛异常 → 被捕获、邮件仍发、run 正常结束。
- 全部沿用现有 monkeypatch 风格;不触网络、不发真实消息。
- **实现期人工验证(非单测)**:用真实 bot token + chat id 跑一次(可配合 `--dry-run`),确认 Telegram 端表格渲染正确、schema 无误。

## 7. 交付物清单

- `auto_pr/telegram_report.py`(新)+ `tests/test_telegram_report.py`(新)
- `auto_pr/config.py`(改)+ `tests/test_config.py`(增用例)
- `auto_pr/orchestrator.py`(改)+ `tests/test_orchestrator.py`(增用例)
- `config.example.toml`(增 `[telegram]` 段)
- `README.md`(增 Telegram 配置说明 + BotFather/chat_id 获取提示 + 实现期验证步骤)

## 8. 明确不做(YAGNI)

- 不做 HTML/纯文本回退。
- 不引第三方 Telegram 库。
- 不做消息分条(行数极小,不会触上限);若未来富消息有体量上限再议。
- 不改动邮件渠道的现有行为与格式。
- 不做富消息的流式 / 编辑(`sendRichMessageDraft`/`editMessageText`)。
