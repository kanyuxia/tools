# BIPO HRMS 工时单快填 Skill（Claude Code 版）

通过纯 Python 标准库脚本直接调用 BIPO HRMS 接口填报工时单，数秒完成单日/整周填报与草稿保存（**仅保存为 `Pending Submission` 草稿，绝不自动提交**）。

## 特性

- **零依赖**：仅使用 Python 3.7+ 标准库，无需 `pip install`。
- **自动识别工号**：登录后自动读取当前账号的 `EmployeeCode` 与最新下拉选项。
- **安全只存草稿**：脚本内无任何 `Submit` 接口，填完后需本人去 HRMS 核对并手动提交。

---

## 安装与初始化（3 步）

### 1. 解压到 Claude Code Skills 目录

```bash
mkdir -p ~/.claude/skills
unzip bipo-timesheet.zip -d ~/.claude/skills/
```

*(若仅限当前项目使用，也可解压到 `<你的项目>/.claude/skills/`。)*

### 2. 初始化个人账号与默认项（仅需一次）

在终端执行（密码输入不回显，配置保存在本机 `~/.config/bipo-timesheet/config.json`，权限 `0600`）：

```bash
python3 ~/.claude/skills/bipo-timesheet/scripts/bipo_timesheet.py --init
```

若你平时的默认项目不是 `DK Bank Core Banking` 或不在 `Remote` 办公，可在初始化时指定：

```bash
python3 ~/.claude/skills/bipo-timesheet/scripts/bipo_timesheet.py --init \
  --project "DK Bank Core Banking" \
  --location "Remote" \
  --start-time "09:00" \
  --end-time "18:00"
```

### 3. 验证连通性（只读）

```bash
python3 ~/.claude/skills/bipo-timesheet/scripts/bipo_timesheet.py --options
python3 ~/.claude/skills/bipo-timesheet/scripts/bipo_timesheet.py --list 2026-11
```

---

## 日常在 Claude Code 中使用

直接把每天或本周的工作内容发给 Claude Code，例如：

- 「帮我把今天的工作填到 BIPO 工时单：排查并修复 XX 接口超时问题」
- 「把这一周的工作填到 BIPO 工时单（附上每天任务）」
- 「查一下我 2026-11 的 BIPO 工时单状态」

Claude Code 会自动按每天工作内容匹配 `Category` / `Subcategory`，调用脚本保存到草稿并回传 `RecordID`；你打开 HRMS `Attendance -> Timesheet Record` 核对无误后手动提交即可。

*(注：如需删除已保存的 `Pending Submission` 草稿，请在 HRMS 网页端 `Timesheet Record` 里点编辑 → `Delete`。)*
