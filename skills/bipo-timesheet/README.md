# BIPO HRMS 工时单快填 Skill

通过纯 Python 标准库脚本直接调用 BIPO HRMS 接口填报工时单，数秒完成单日/整周填报与草稿保存（**仅保存为 `Pending Submission` 草稿，绝不自动提交**）。

## 特性

- **零第三方依赖**：仅使用 Python 3.7+ 标准库（优先调用系统自带 `curl --http2 --compressed` 以保证代理/Cloudflare 稳定性，无 `curl` 时自动回退 `urllib` + `gzip`/重试）。
- **自动识别工号**：登录后自动读取当前账号的 `EmployeeCode` 与最新下拉选项（也可在 `--init` 时通过 `--employee-code` 预设以加速只读查询）。
- **安全只存草稿**：脚本内无任何 `Submit` 接口，填完后需本人去 HRMS 核对并手动提交。

---

## 安装与初始化（3 步）

### 1. 安装到 Agent Skills 目录

将 `bipo-timesheet` 放入你的 Agent Skills 目录（例如 `~/.claude/skills/`、项目内的 `.agents/skills/` 或 `skills/`）。

*(下文中 `<SKILL_DIR>` 表示该 Skill 目录路径。)*

### 2. 初始化个人账号与默认项（仅需一次）

在终端执行（密码输入不回显，配置保存在本机 `~/.config/bipo-timesheet/config.json`，权限 `0600`）：

```bash
python3 <SKILL_DIR>/scripts/bipo_timesheet.py --init
```

若你平时的默认项目不是 `DK Bank Core Banking` 或不在 `Remote` 办公，可在初始化时指定（也可附带 `--employee-code`）：

```bash
python3 <SKILL_DIR>/scripts/bipo_timesheet.py --init \
  --project "DK Bank Core Banking" \
  --location "Remote" \
  --start-time "09:00" \
  --end-time "18:00"
```

### 3. 验证连通性（只读）

```bash
python3 <SKILL_DIR>/scripts/bipo_timesheet.py --options
python3 <SKILL_DIR>/scripts/bipo_timesheet.py --list 2026-11
python3 <SKILL_DIR>/scripts/bipo_timesheet.py --detail <RECORD_ID>
```

---

## 日常在 Claude Code 中使用

直接把每天或本周的工作内容发给 Claude Code，例如：

- 「帮我把今天的工作填到 BIPO 工时单：排查并修复 XX 接口超时问题」
- 「把这一周的工作填到 BIPO 工时单（附上每天任务）」
- 「查一下我 2026-11 的 BIPO 工时单状态」

Claude Code 会自动按每天工作内容匹配 `Category` / `Subcategory`，调用脚本保存到草稿并回传 `RecordID`；你打开 HRMS `Attendance -> Timesheet Record` 核对无误后手动提交即可。

*(注：如需删除已保存的 `Pending Submission` 草稿，请在 HRMS 网页端 `Timesheet Record` 里点编辑 → `Delete`。)*
