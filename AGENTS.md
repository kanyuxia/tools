# AGENTS.md

本仓库用于存放个人工具与自用 Agent Skills。在仓库中开发或维护代码时，请遵循以下约定。

## 目录结构与同步规范

- `skills/<skill-name>/`：Skill 主源码目录（唯一纳入 Git 版本控制的源码目录），所有代码与文档修改应在此处完成。
- `.agents/skills/<skill-name>/`、`.claude/skills/<skill-name>/`：本地 AI Agent（Antigravity、Claude Code 等）运行时加载目录，已在 `.gitignore` 中忽略，**不纳入 Git 追踪**。
  - 两者均使用独立目录拷贝（不使用软链接），避免开发调试 `skills/` 时实时影响运行中的技能。
  - 需要使改动生效时，再将 `skills/<skill-name>/` 同步复制到 `.agents/skills/` 与 `.claude/skills/`，并用 `diff -rq -x __pycache__` 确认一致。
- `README.md`：仓库总览文档；新增或移除 Skill 时，同步更新其中的 Skills 列表与一句话描述。

## 开发与安全规范

- **语言约定**：代码注释使用中文，程序日志与错误提示使用英文。
- **凭据安全**：严禁将个人账号、密码、Token 或本地配置文件写入仓库；个人配置统一存放在 `~/.config/` 等本机目录。
- **草稿安全边界**：涉及外部系统填报（如 `bipo-timesheet`）时，仅允许保存草稿或只读查询，禁止实现或触发自动提交（`Submit`）。
- **版本控制**：不要把 `__pycache__/`、`*.pyc` 等编译缓存纳入 Git 追踪。

## 修改后验证

- 同步 `skills/` 至 `.agents/skills/` 与 `.claude/skills/` 并做目录对比（排除 `__pycache__`）。
- 优先使用语法检查、本地 `--dry-run` 或只读查询命令（如 `--list`、`--detail`、`--options`）验证改动，避免向线上写入测试草稿。
