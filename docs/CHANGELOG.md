# Changelog

## 2026-04-13

### Phase A: 创建 Agent D 提示词 `trade_translator_v1.md`

**文件**：`prompts/trade_translator_v1.md`（新建）

基于 `services/trade_translator.py` 中硬编码的 SYSTEM_PROMPT（lines 17-52），提取为独立提示词模板。Agent D 输入 Agent A+C 结论，输出期货+股票双路径分析。

---

### Phase B: 创建 Phase 2 数据库表

**目标**：在 `future_trade` 数据库创建 5 张核心表

| 表名 | 说明 |
|------|------|
| `commodity_master` | 品种主表 |
| `company_master` | 公司主表 |
| `company_chain_exposure` | 产业链暴露度 |
| `event_fact` | 事件抽取结果（核心缺失表） |
| `commodity_state_daily` | 日频品种状态 |

**脚本**：`future_trade/scripts/init_phase2_tables.py`

---

### Phase C: 实现 ETL 接口

**文件**：`future_trade/services/etl.py`（新建）

提供：
- `upsert_event_facts(events)`: 将 notice 分析结果批量写入 `event_fact`
- `get_events_by_commodity(commodity, days)`: 按品种和时间范围查询 `event_fact`
- `notice_analysis_to_event_fact()`: notice_result → event_fact 字段映射

**集成**：`notice_analyzer.py` 的 `analyze_single_notice()` 末尾自动调用 `upsert_event_facts()`，每次公告分析完成后自动写入 `event_fact`。

---

### Phase D: 补充 price_factor_daily 表和派生字段

**问题**：`sync_pta_to_postgres.py` 引用的 `price_factor_daily` 表不存在，且 `basis_5d_change`、`basis_20d_change`、`wr_5d_change` 等派生字段未计算。

**修复**：
1. 在 `INSERT_SQL` 前添加 `CREATE_TABLE_SQL`（含 `basis_5d_change`、`basis_20d_change`、`basis_percentile_60`、`wr_5d_change`、`wr_percentile_60` 等字段）
2. `build_price_factors()` 中增加滚动历史队列，计算 5 日/20 日基差变化和 60 日分位数
3. `save_to_postgres()` 执行前先创建表

---

### Bug Fix: daily_report.py UnboundLocalError

**问题**：`generate_daily_state()` 中 `agent_d_result` 在 `if agent_a_result and agent_c_result:` 块内赋值，但后续代码无条件访问。

**修复**：在 `agent_d_result` 赋值前添加显式初始化声明 `agent_d_result: dict[str, Any] = {}`。

---

## 2026-04-13

### Cleanup: 删除 future_trade 中的冗余股票数据

**操作**：从 `future_trade` 数据库删除之前错误写入的 `eq_*` 股票表

```sql
DROP TABLE eq_trade_cal;
DROP TABLE eq_basic;
DROP TABLE eq_daily;
DROP TABLE eq_adj_factor;
DROP TABLE eq_daily_features;
DROP TABLE eq_index_members;
DROP TABLE eq_namechange;
```

**验证**：代码检查确认只有 `sync_equity.py` 引用这些表，且已修复使用 `get_fcta_connection()`。

**结果**：`future_trade` 数据库现在只保留期货、现货、公告相关表（18个），股票数据统一在 `fcta` 数据库。

---

### Bug Fix: sync_equity.py 数据库连接错误

**问题**：股票数据（`eq_*` 表）存储在 `fcta` 数据库，但 `sync_equity.py` 脚本错误地使用了 `get_connection()`（连接 `future_trade` 数据库）。

**根因**：
- `_upsert()` 函数使用 `get_connection()` 写入 `future_trade`
- `_latest_date()` 函数使用 `get_connection()` 查询 `future_trade`
- `sync_daily_features_bulk()` 中所有连接都用错数据库
- `future_trade.eq_trade_cal` 缺少主键，导致 `ON CONFLICT` upsert 失败

**修复内容**：

1. **修改 `sync_equity.py`**：所有函数改用 `get_fcta_connection()`
   - `_upsert()` → `get_fcta_connection()`
   - `_latest_date()` → `get_fcta_connection()`
   - `sync_daily_features_bulk()` 中所有连接 → `get_fcta_connection()`
   - 末尾统计输出 → `get_fcta_connection()`

2. **添加主键**：`future_trade.eq_trade_cal` 添加主键约束
   ```sql
   ALTER TABLE eq_trade_cal ADD CONSTRAINT eq_trade_cal_pkey PRIMARY KEY (exchange, cal_date)
   ```

**影响**：之前运行 `sync_equity.py` 时，`eq_*` 股票表数据也被写入到了 `future_trade` 数据库（冗余），但由于没有主键约束，upsert 实际失败了。数据以 `fcta` 数据库为准。

---

## 2026-04-10

### 项目初始化

- 创建 `future_trade` 项目（PTA 产业链数据分析）
- 数据库设计：双数据库架构（`future_trade` + `fcta`）
- 实现 FCTA 风格数据抓取器（`BaseFetcher`）
- 同步 Tushare 期货数据、股票数据
- 同步东方财富公告数据（8家PTA产业链公司）
