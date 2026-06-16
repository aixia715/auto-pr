# auto-pr

每天 16:00 自动遍历 ~/code 下的 GitHub 仓库,用 Claude 挑选清晰的 issue 修复、测试并开 PR,最后发邮件汇总。

## 前置条件
- `gh` CLI 已认证(`gh auth status`)
- `claude` CLI 已安装
- Python 3.11+(用到 tomllib)
- `pip install -r requirements.txt`(仅测试需要 pytest)

## 配置
1. `cp config.example.toml config.toml`
2. 填写 SMTP(Gmail 需用 app password)与收件人
3. `chmod 600 config.toml`

## 首次手动试跑(先 dry-run!)
先用 dry-run:照常发现仓库、拉 issue、跑分类,但**不改代码、不 push、不提 PR、不打标签**,只把"本会修哪些 / 跳过哪些"汇总成邮件给你确认。
```bash
cd ~/code/auto-pr
python3 run.py --dry-run
```
确认分类靠谱后,再真正跑(会真的提 PR):
```bash
python3 run.py
```
检查收到的邮件与 logs/ 下日志。

## 安装 cron(每天 16:00)
```bash
chmod +x cron_wrapper.sh
( crontab -l 2>/dev/null; echo "0 16 * * * $HOME/code/auto-pr/cron_wrapper.sh" ) | crontab -
```
确认:`crontab -l`

## 安全说明
- 代码改动只在 ~/code/auto-pr/work/ 的隔离 git worktree 中进行,不触碰原始工作目录。
- 处理过的 issue 打 `auto-pr-tried` 标签去重。
- 每仓库最多 3 个、全局最多 9 个 issue/次,轮转分配。
