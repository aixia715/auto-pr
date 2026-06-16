# auto-pr 每日自动修复机器人 — 设计文档

- 日期:2026-06-16
- 状态:已确认设计,待写实现计划
- 工作目录:`~/code/auto-pr`

## 1. 目标

每天 16:00 由 cron 触发一个脚本,自动遍历 `~/code` 下的子目录(每个子目录是一个项目根目录),对其中是 Git 仓库且配有 GitHub remote 的项目:

1. 拉取仓库的开放 issue。
2. 用 Claude 判断哪些 issue **描述清晰、范围明确**,跳过模糊、有争议、或需要大量重构的。
3. 对选中的 issue 自动修复、运行测试,并提交**正式 PR**。
4. 运行结束后发送一封邮件,用表格汇总:当前有哪些 issue、哪些已修复(附 PR)、哪些被跳过(并说明还需要明确什么)、哪些尝试失败。

### 核心约束(已与用户确认)

- **名额上限**:每个仓库一次最多修 3 个 issue;所有仓库合计一次最多修 9 个;**不限制扫描的仓库数量**(全部遍历)。
- **名额分配**:跨仓库**轮转分配**——第一轮每个仓库各取「最该修的 1 个」,第二轮各取第 2 个……直到凑满 9 个,且任一仓库不超过 3 个。避免靠后的仓库被饿死。
- **技术顺序与关联**:同一仓库内选中的 issue 要按技术依赖排序;互不关联的各自独立 PR,有依赖的用**堆叠 PR**(B 依赖 A 时,B 的分支基于 A 的分支,PR base 指向 A 的分支)。
- **PR 形态**:正式(非 draft)PR,正文带 `Closes #N`。
- **去重**:处理过的 issue 打 `auto-pr-tried` 标签;开 PR 前再查一次是否已有关联开放 PR。已打标签 **或** 已有开放 PR → 跳过。
- **邮件**:通过本地 msmtp + SMTP(如 Gmail app password)发送 HTML 表格。
- **运行时间**:每天 16:00。

### 安全前提(关键)

脚本**绝不在用户的实际工作目录中切分支或改文件**。用户在 `reflow`、`speed` 等目录里有正在进行的开发,脚本对原始目录只读。所有代码改动在 `~/code/auto-pr/work/` 下的**隔离 Git worktree**(或临时 clone)中进行,push 后清理。

## 2. 环境现状

- `~/code` 子目录中,有 GitHub remote 的仓库:`my_notify`、`reflow`、`speed`(均在 `github.com/aixia715`)。其余(`auto-pr`、`dataview`、`pi-atten`、`test`)非 git 仓库,自动跳过。
- `gh` CLI 已认证(账号 `aixia715`),`claude` CLI 已安装(v2.1.178),`node`、`python3` 可用。
- **本机未安装任何邮件程序**,需安装并配置 `msmtp`。

## 3. 架构与组件

```
cron (0 16 * * *)
   └── cron_wrapper.sh        # 设置 PATH (node/claude/gh),再调 run.py
         └── run.py            # 编排:读配置 → 遍历仓库 → 分类 → 修复 → 汇总 → 发邮件
               ├── repo 发现与过滤
               ├── 名额规划(轮转分配,全局 ≤9 / 每仓库 ≤3)
               ├── 分类(Claude)
               ├── 修复(Claude,在隔离 worktree 内)+ 脚本统一做 git/PR
               ├── 去重(auto-pr-tried 标签 + 关联开放 PR 检查)
               └── 邮件汇总(HTML 表格 → msmtp)
```

### 3.1 `cron_wrapper.sh`
cron 的最小环境通常不含 nvm 的 PATH。此薄壳负责显式导出 `node`/`claude`/`gh` 所在路径(或 source 用户 profile),然后执行 `run.py`,并把 stdout/stderr 重定向到当日日志。

### 3.2 `run.py`(Python 主程序)
选 Python 而非 bash:涉及 JSON 解析、HTML 生成、跨仓库错误隔离与状态聚合,Python 更易维护。职责:

1. 读取 `config.toml`。
2. 发现仓库:遍历 `<scan_root>/*/`,保留「是 git 仓库且 `git remote get-url origin` 指向 GitHub」的目录。
3. 对每个仓库:`gh issue list --state open --json number,title,body,labels`,过滤掉已打 `auto-pr-tried` 标签的、以及已有关联开放 PR 的 issue,得到候选集。
4. **分类**:对每个仓库的候选集调用一次 Claude(见 3.3),得到 `fixable`(有序、带依赖标注)与 `skipped`(带「需明确什么」)。
5. **名额规划**:在所有仓库的 `fixable` 上做轮转分配,得到本次实际要修的列表(全局 ≤9,每仓库 ≤3),保持仓库内顺序与依赖关系。
6. 对每个待修 issue 执行**修复流程**(见 3.4)。
7. 聚合所有结果,生成 HTML 邮件并经 msmtp 发送(见 3.6)。
8. 全程写日志到 `~/code/auto-pr/logs/YYYY-MM-DD.log`。

### 3.3 分类(一次 Claude 调用 / 每仓库)
输入:该仓库候选 issue 的 `number/title/body`。要求 Claude 输出**严格 JSON**:

```json
{
  "fixable": [
    {"number": 12, "order": 1, "depends_on": null, "reason": "为什么清晰可做"},
    {"number": 15, "order": 2, "depends_on": 12, "reason": "..."}
  ],
  "skipped": [
    {"number": 7, "reason": "模糊/争议/大重构", "needs_clarification": "还需要明确什么"}
  ]
}
```

- `order`:仓库内技术执行顺序(先底层/基础,后依赖方)。
- `depends_on`:该 issue 是否依赖同仓库另一个 issue(用于堆叠 PR);无依赖为 `null`。
- 调用方式:`claude -p --output-format json`(或在 prompt 中强约束 JSON 输出),解析失败时该仓库标记为分类错误并记入邮件,不中断整体。

### 3.4 修复流程(每个待修 issue)
1. **建隔离工作区**:在 `~/code/auto-pr/work/<repo>-issue-<N>/` 用 `git worktree add`(基于该仓库最新默认分支;若 `depends_on` 非空,则基于被依赖 issue 已 push 的分支)。
2. **建分支**:`auto-pr/issue-<N>`。
3. **Claude 修复**:在该工作区内运行 `claude -p --dangerously-skip-permissions`,prompt 给出 issue 内容,要求:修改代码解决该 issue;**自行探测并运行该项目的测试**;最后输出 JSON 报告:

   ```json
   {"success": true, "tests_passed": true, "test_command": "...", "summary": "改了什么", "notes": "..."}
   ```
   `--dangerously-skip-permissions` 是无人值守执行 git/测试命令所必需,且仅作用于隔离工作区。设置单次修复超时;超时记为失败。
4. **判定**:仅当 `success && tests_passed` 才继续;否则记为 ❌ 失败(附原因:测试未过 / 超时 / Claude 报告失败),清理 worktree。
5. **统一 git/PR(由脚本做,保证格式一致)**:`git add -A && commit` → `push` → `gh pr create`(正式 PR,base 为默认分支或被依赖分支,正文含 `Closes #N` 与改动摘要;若堆叠,注明依赖)。
6. **打标签**:`gh issue edit <N> --add-label auto-pr-tried`(首次运行前用 `gh label create auto-pr-tried` 确保标签存在,已存在则忽略)。
7. **清理**:`git worktree remove`,删除临时目录。

### 3.5 去重逻辑
- 候选过滤阶段:跳过已含 `auto-pr-tried` 标签的 issue。
- 开 PR 前二次校验:查询该 issue 是否已有关联开放 PR(按分支命名约定 `auto-pr/issue-<N>` 或搜索引用),有则跳过并记录。
- 处理完(无论成功失败)均打 `auto-pr-tried` 标签,避免下次重复尝试。

### 3.6 邮件汇总
HTML 邮件,顶部总览统计,下面按仓库分组的表格:

- 总览:扫描 N 个仓库、共 X 个开放 issue、本次修复 Y、跳过 Z、失败 W。
- 表头:`仓库 | Issue(编号+标题) | 状态 | 备注`
  - ✅ 已修并提 PR → 备注为 PR 链接
  - ⏭️ 跳过 → 备注为「需明确:……」(来自分类的 `needs_clarification`)
  - ❌ 修复失败 → 备注为失败原因
  - ⏸️ 未处理(超出本次 9 个名额) → 备注说明「本次名额已满,下次优先」
- 经 `msmtp` 发送到配置的收件人。

## 4. 配置 `config.toml`(用户填写一次)

```toml
[smtp]
host = ""          # 如 smtp.gmail.com
port = 587
user = ""          # 发件邮箱
password = ""      # app password(非登录密码)
from = ""
to = ""            # 收件人

[run]
scan_root = "~/code"
max_per_repo = 3
max_total = 9
fix_timeout_seconds = 1800
# claude_model = ""   # 可选
```

配置文件含密钥,权限设为 600,且加入 `.gitignore`;仓库内只提交 `config.example.toml`。

## 5. 错误处理与隔离

- 仓库无 GitHub remote / 非 git → 静默跳过。
- `gh`、Claude、git 任一调用对单个仓库或 issue 失败 → 记录该项错误并继续,不中断整体;最终都体现在邮件中。
- Claude 输出非合法 JSON → 该步骤标记错误并记入邮件。
- 修复超时 → 记为失败,清理 worktree。
- 原始工作目录全程只读;所有改动在隔离 worktree 中,异常时也要确保 worktree 被清理(用 try/finally)。
- 每日日志保留,便于排查。

## 6. 测试策略

- **被修项目的测试**:由 Claude 在修复时自行探测并运行(npm/pytest/cargo 等),结果体现在其 JSON 报告中;脚本据此决定是否开 PR。
- **本脚本自身的测试**:对纯函数逻辑(仓库发现/过滤、轮转名额分配、JSON 解析、HTML 生成)写单元测试;对外部命令(`gh`/`claude`/`git`/`msmtp`)做 mock/桩,验证编排与错误隔离路径。端到端可用一个本地测试仓库 + 桩 SMTP 验证一次完整流程。

## 7. 交付物清单

- `run.py`、`cron_wrapper.sh`
- `config.example.toml`、`.gitignore`
- 单元测试
- `README.md`:安装(msmtp、依赖)、配置、cron 安装命令(`0 16 * * *`)、首次手动试跑说明
- (脚本可写,但安装 crontab 由用户确认后执行)

## 8. 明确不做(YAGNI)

- 不做 Web UI / 仪表盘。
- 不做多机/并发调度。
- 不自动合并 PR(只开 PR,合并由用户决定)。
- 不处理私有 SMTP 之外的通知渠道(本期只做邮件)。
