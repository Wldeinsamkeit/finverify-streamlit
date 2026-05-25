# FinVerify 架构升级说明

本次升级借鉴 `anthropics/financial-services` 的设计模式，但不删除旧文件、不迁移大段业务逻辑、不改变 Streamlit 页面行为。

## 当前分层

```text
core/          标准数据结构、组件注册表
connectors/    数据源连接器薄封装
skills/        可复用能力模块
workflows/     非 UI 工作流编排
quality/       快速质量门禁和固定样例
```

## 保持兼容

- `app.py` 仍然是当前页面入口。
- `data_source.py` 仍然保留所有重逻辑。
- `comparator.py`、`logic_checker.py`、`trend_checker.py` 只通过 `connectors.official_data` 访问官方数据入口，底层仍调用原函数。
- 新增 `workflows/fact_check.py` 给后续 API、批量验证、云端任务复用，不影响页面。

## 后续迁移路线

1. 先把东方财富、巨潮、交易所逻辑逐步从 `data_source.py` 拆到 connector 文件。
2. 把指标规则逐步拆到 `skills/metric_rules/`。
3. 让 `app.py` 调用 `workflows/fact_check.py`，页面只负责展示。
4. 扩展 `quality/fixtures/`，每新增一种金融文本类型就加一个固定测试样例。

