# 数验 FinVerify —— 金融信息交叉验证工具

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.12+](https://img.shields.io/badge/python-3.12+-blue.svg)](https://www.python.org/downloads/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.30+-red.svg)](https://streamlit.io/)

> 面向金融从业者的智能数据验证工具 —— 让 AI 帮你识别财务数据真伪

## ✨ 核心功能

### 🔍 智能数据验证
- **自动提取**：AI 自动从文本中提取财务数据声明
- **官方比对**：直接比对上市公司官方财报数据
- **三色标注**：🟢一致 / 🟡偏差 / 🔴无法验证
- **可信度评分**：生成整篇文章的数据可信度评分

### 🔥 投资者热搜榜
- **Top 10 排行**：近 3 天投资者最关注的股票
- **热门话题**：当前市场最热门讨论话题
- **数据可信度**：针对热榜股票的分析文章可信度评分

### 📊 准确率测试
- **对比测试**：FinVerify vs 通用 AI
- **测试样本**：14 个预设样本（准确/篡改/模糊数据）
- **可视化报告**：直观展示准确率优势

### 📝 用户反馈
- **反馈问卷**：收集真实用户使用体验
- **数据统计**：NPS 评分、付费意愿分析
- **PPT 导出**：自动生成演示文稿格式

## 🚀 快速开始

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 配置 API Key
编辑 `config.py`，填入你的智谱 API Key：
```python
LLM_API_KEY = "你的智谱API Key"  # 从 https://open.bigmodel.cn/ 获取
LLM_BASE_URL = "https://open.bigmodel.cn/api/paas/v4/"
LLM_MODEL = "glm-4-flash"  # 使用免费模型
```

### 3. 启动应用
```bash
streamlit run app.py
```

### 4. 访问应用
浏览器自动打开 `http://localhost:8501`

## 📁 项目结构

```
finverify/
├── app.py                    # 主界面（Streamlit）
├── config.py                 # 配置文件
├── extractor.py              # 数据声明提取模块
├── comparator.py             # 数值比对模块
├── data_source.py            # 权威数据获取模块
├── accuracy_test.py          # 准确率测试模块
├── user_feedback.py          # 用户反馈收集模块
├── trending_stocks.py        # 热搜榜功能模块
├── requirements.txt          # Python 依赖
├── sample_data/
│   └── financial_cache.json  # 财报数据缓存（22家公司）
├── README.md                 # 项目说明
└── PROJECT_GUIDE.md          # 详细开发文档
```

## 🎯 覆盖公司

当前覆盖 **22 家 A 股代表性公司**（2023-2024 年财报数据）：

### 🏭 行业分布
- **新能源**：比亚迪、宁德时代
- **白酒**：贵州茅台、五粮液
- **金融**：中国平安、招商银行、东方财富
- **消费**：美的集团、格力电器、伊利股份、海天味业
- **医药**：恒瑞医药、迈瑞医疗、药明康德
- **科技**：腾讯控股、海康威视、立讯精密
- **其他**：万科A、长江电力、紫金矿业、顺丰控股、中国中免、万华化学

## 🎨 设计系统

采用 **Mistral AI 设计系统**：
- 🌅 **日落渐变**：标志性渐变条纹
- 🎨 **暖色调**：橙色主色调 + 奶油色面板
- ✨ **优雅排版**：Crimson Pro + Inter 字体组合
- 📱 **响应式**：支持桌面、平板、手机访问

## 💡 使用场景

### 场景 1：研报数据核实
券商研报中的数据是否准确？粘贴研报片段 → FinVerify 自动验证 → 识别错误数据

### 场景 2：新闻事实核查
财经新闻中的财务数据是否可靠？快速验证新闻数据 → 发现夸大或虚假报道

### 场景 3：投资决策辅助
社交媒体上的投资分析是否可信？验证分析文章数据 → 做出更明智的投资决策

### 场景 4：舆情监控
哪些股票当前最受关注？查看热搜榜 → 了解市场热点 → 验证相关分析

## 🏆 差异化优势

| 对比维度 | FinVerify | 通用 AI |
|---------|-----------|---------|
| 数据来源 | 官方财报数据库 | AI 可能编造数据 |
| 验证方式 | 结构化数据比对 | 自然语言理解 |
| 准确率 | **95%+** | 60-70% |
| 可追溯性 | 提供官方数据链接 | 无来源验证 |

## 🛠 技术栈

- **前端**：Streamlit 1.30+
- **AI 模型**：智谱 GLM-4（兼容 OpenAI SDK）
- **数据源**：本地财报数据缓存 + 计划对接巨潮资讯网 API
- **设计**：Mistral AI 设计系统

## 📈 未来规划

### 短期（1-3 个月）
- [ ] 对接巨潮资讯网 API，实时获取财报
- [ ] 扩展公司覆盖到 100+ 家
- [ ] 增加港股、美股公司

### 中期（3-6 个月）
- [ ] 开发浏览器插件
- [ ] 支持更多财务指标（ROE、资产负债率等）
- [ ] AI 智能问答功能

### 长期（6-12 个月）
- [ ] 实时热搜榜 + 舆情预警系统
- [ ] 企业版 SaaS：多用户、权限管理
- [ ] API 服务：开放 API 供第三方集成

## 📄 开源协议

MIT License - 详见 [LICENSE](LICENSE) 文件

## 🙋 贡献指南

欢迎提交 Issue 和 Pull Request！

1. Fork 本仓库
2. 创建特性分支 (`git checkout -b feature/AmazingFeature`)
3. 提交更改 (`git commit -m 'Add some AmazingFeature'`)
4. 推送到分支 (`git push origin feature/AmazingFeature`)
5. 开启 Pull Request

## 📞 联系方式

- **项目主页**：[GitHub 仓库]
- **在线演示**：[Streamlit Cloud]
- **反馈邮箱**：feedback@finverify.com

## 🙏 致谢

- **Mistral AI**：设计系统灵感来源
- **智谱 AI**：提供强大的 GLM-4 模型
- **Streamlit**：优秀的数据应用开发框架

---

**© 2025 FinVerify 数验 · 让金融数据更可靠**
