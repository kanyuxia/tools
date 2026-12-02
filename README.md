# tools

个人日常工具集仓库，目前主要沉淀自用的 Agent Skills 与配套自动化脚本。

## 目录结构

- `skills/`：Skills 主源码目录（唯一纳入 Git 版本控制）。
- `.agents/skills/`、`.claude/skills/`：本地 AI Agent（Antigravity、Claude Code 等）运行时发现并加载技能的目录（已在 `.gitignore` 中忽略，不提交到仓库，采用本地同步拷贝而非软链接）。

## 首次拉取与本地同步

克隆仓库后，如本地 Agent 需要加载技能，请手动复制 `skills/` 下的对应目录（不使用软链接，避免开发过程影响运行时版本）：

```bash
mkdir -p .agents/skills .claude/skills
cp -R skills/bipo-timesheet .agents/skills/
cp -R skills/bipo-timesheet .claude/skills/
```

## Skills 列表

| Skill | 一句话功能描述 | 文档 |
|---|---|---|
| `bipo-timesheet` | 通过接口查询 BIPO HRMS 工时记录与明细，并将工作内容自动保存为 `Pending Submission` 草稿（绝不自动提交）。 | [README](skills/bipo-timesheet/README.md) / [SKILL](skills/bipo-timesheet/SKILL.md) |

## 使用说明

各个 Skill 的初始化、参数说明与使用方式请查看对应子目录下的 `README.md` 与 `SKILL.md`。个人账号凭据均保存在本机用户目录（如 `~/.config/`），请勿放入仓库目录。
