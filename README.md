# tools

个人日常工具集仓库，目前主要沉淀自用的 Agent Skills 与配套自动化脚本。

## 目录结构

- `skills/`：Skills 源码目录。
- `.agents/skills/`、`.claude/skills/`：本地 AI Agent（Antigravity、Claude Code 等）发现并加载技能的目录。

## Skills 列表

| Skill | 一句话功能描述 | 文档 |
|---|---|---|
| `bipo-timesheet` | 通过接口查询 BIPO HRMS 工时记录与明细，并将工作内容自动保存为 `Pending Submission` 草稿（绝不自动提交）。 | [README](skills/bipo-timesheet/README.md) / [SKILL](skills/bipo-timesheet/SKILL.md) |

## 使用说明

各个 Skill 的初始化、参数说明与使用方式请查看对应子目录下的 `README.md` 与 `SKILL.md`。个人账号凭据均保存在本机用户目录（如 `~/.config/`），请勿放入仓库目录。
