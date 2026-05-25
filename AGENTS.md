# FinVerify 项目协作规则

## 每次更新前必须先读
- 在修改本项目任何代码、配置、部署包之前，先读取本文件。
- 默认解释语言为中文，说明要简洁、具体、可复制执行。

## 两个版本必须分清
- 本地版本：`/Users/Zhuanz/Downloads/finverify`
- 云端备份版本：`/Users/Zhuanz/Downloads/finverify_streamlit_cloud_20260513_173431`
- 默认只修改本地版本。
- 不要把本地改动自动同步到云端备份版本。
- 正确流程：
  1. 先更新本地版本。
  2. 向用户说明更新了什么、改了哪些文件、跑了哪些检查。
  3. 等用户明确确认后，再同步到云端备份版本并重新打包。

## API Key 规则
- 本地版本可以保留用户配置的 ChatGPT/FAC 中转 API key。
- 智谱 API key 不要上传到云端备份版本、GitHub、Streamlit 仓库或任何公开文件。
- 不要在回复、日志摘要、代码 diff 说明里明文展示任何 API key。
- `.env` 默认视为本地私密配置；上传前必须检查是否包含智谱 key。
- `.env.example` 应使用占位符，除非用户明确要求某个可上传 key 写入部署配置。

## 修改与部署流程
- 代码改动用 `apply_patch`。
- 运行命令前，先说明命令和目的。
- 先跑最快的相关检查，例如：
  `python3 -m py_compile app.py config.py`
- 本地确认无误后，只向用户汇报，不主动同步云端。
- 用户确认“上传/同步云端/打包”后，才更新云端备份版本。

## 输出要求
- 调试问题时说明：假设、实验、最小修复。
- 代码变更后说明：改动摘要、文件列表、检查结果。
- 不要把云端版本和本地版本的状态混在一起。

## Agent skills

### Issue tracker

Issues tracked via GitHub Issues. See `docs/agents/issue-tracker.md`.

### Triage labels

Default label vocabulary (5 canonical roles). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout — one `CONTEXT.md` + `docs/adr/` at repo root. See `docs/agents/domain.md`.
