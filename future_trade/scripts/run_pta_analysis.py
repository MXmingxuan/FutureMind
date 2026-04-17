"""
PTA 综合分析报告脚本

从数据库读取数据 → generate_daily_state() → 格式化输出

Usage:
    python scripts/run_pta_analysis.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "future_trade"))

import logging
from datetime import date, datetime, timedelta

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 1. Fetch announcements and analyze
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("📊 PTA 综合分析报告")
print(f"   日期: {date.today()}")
print("=" * 60)

from db import get_connection
from services.llm_client import LLMClient

from config.yaml_config import get_pta_stocks

# PTA 产业链 8 只股票
PTA_STOCK_CODES = [s["code"] for s in get_pta_stocks()]
PTA_PLACEHOLDERS = ",".join([f"'{c}'" for c in PTA_STOCK_CODES])

llm = LLMClient()

# Get un-analyzed recent announcements (only PTA stocks)
cutoff = (datetime.now() - timedelta(days=90)).strftime("%Y-%m-%d")
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT a.art_code, a.stock_code, a.stock_name, a.title,
                   a.notice_date, a.f_node_name, a.s_node_name, a.full_text
            FROM announcements a
            LEFT JOIN notice_analysis_cache c ON c.art_code = a.art_code
            WHERE a.notice_date >= %s
              AND a.stock_code IN ({PTA_PLACEHOLDERS})
              AND c.art_code IS NULL
            ORDER BY a.notice_date DESC
            LIMIT 30
        """, (cutoff,))
        cols = ["art_code", "stock_code", "stock_name", "title",
                "notice_date", "f_node_name", "s_node_name", "full_text"]
        notices = [dict(zip(cols, row)) for row in cur.fetchall()]

print(f"\n[1] 待分析公告: {len(notices)} 条")

# Load prompt template
prompt_dir = Path(__file__).parent.parent.parent / "prompts"
single_notice_prompt = (prompt_dir / "single_notice_v1.md").read_text(encoding="utf-8")

analyzed_count = 0
for notice in notices:
    full_text = (notice.get("full_text") or "（正文为空）")[:8000]
    prompt = single_notice_prompt.format(
        stock_name=notice["stock_name"],
        stock_code=notice["stock_code"],
        notice_date=notice["notice_date"],
        f_node_name=notice["f_node_name"] or "未分类",
        s_node_name=notice["s_node_name"] or "未分类",
        title=notice["title"],
        full_text=full_text,
    )
    try:
        result = llm.analyze_notice(prompt)
        # Save to notice_analysis_cache
        import json
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO notice_analysis_cache (art_code, result)
                    VALUES (%s, %s)
                    ON CONFLICT (art_code) DO UPDATE SET result = EXCLUDED.result
                """, (notice["art_code"], json.dumps(result)))
        # Upsert event_fact
        from services.etl import notice_analysis_to_event_fact, upsert_event_facts
        notice_info = {
            "art_code": notice["art_code"],
            "stock_code": notice["stock_code"],
            "stock_name": notice["stock_name"],
            "notice_date": notice["notice_date"],
        }
        event = notice_analysis_to_event_fact(result, notice_info)
        upsert_event_facts([event])
        analyzed_count += 1
        print(f"  ✅ {notice['stock_name']} | {notice['notice_date']} | {notice['title'][:30]}")
    except Exception as e:
        print(f"  ⚠️  {notice['art_code']}: {e}")

print(f"  分析完成: {analyzed_count}/{len(notices)}")

# ---------------------------------------------------------------------------
# 2. Load latest price factor data
# ---------------------------------------------------------------------------
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT fut_close, fut_settle, basis_main, basis_5d_change,
                   basis_20d_change, basis_percentile_60,
                   warehouse_receipt, wr_change, wr_5d_change,
                   wr_percentile_60, time_spread, back_or_contango
            FROM price_factor_daily
            WHERE commodity_id = 1
            ORDER BY trade_date DESC
            LIMIT 1
        """)
        row = cur.fetchone()
        if row:
            numeric_data = {
                "fut_close": float(row[0]) if row[0] else None,
                "fut_settle": float(row[1]) if row[1] else None,
                "basis_main": float(row[2]) if row[2] else None,
                "basis_5d_change": float(row[3]) if row[3] else None,
                "basis_20d_change": float(row[4]) if row[4] else None,
                "basis_percentile_60": float(row[5]) if row[5] else None,
                "warehouse_receipt": int(row[6]) if row[6] else None,
                "wr_change": int(row[7]) if row[7] else None,
                "wr_5d_change": int(row[8]) if row[8] else None,
                "wr_percentile_60": float(row[9]) if row[9] else None,
                "time_spread": float(row[10]) if row[10] else None,
                "back_or_contango": row[11],
            }
        else:
            numeric_data = {}

print(f"\n[2] 最新数值因子:")
print(f"  期货收盘: {numeric_data.get('fut_close')} | "
      f"基差: {numeric_data.get('basis_main')} | "
      f"基差60日分位: {numeric_data.get('basis_percentile_60') or 'N/A'} | "
      f"期限结构: {numeric_data.get('back_or_contango')}")

# ---------------------------------------------------------------------------
# 3. Load recent events from event_fact (only PTA stocks)
# ---------------------------------------------------------------------------
event_cutoff = (datetime.now() - timedelta(days=60)).strftime("%Y-%m-%d")
with get_connection() as conn:
    with conn.cursor() as cur:
        cur.execute(f"""
            SELECT company, event_type, supply_impact, demand_impact,
                   capacity_mtpa, announcement_date, evidence_text, confidence
            FROM event_fact
            WHERE commodity = 'PTA'
              AND announcement_date >= %s
              AND stock_code IN ({PTA_PLACEHOLDERS})
            ORDER BY announcement_date DESC
            LIMIT 50
        """, (event_cutoff,))
        cols = ["company", "event_type", "supply_impact", "demand_impact",
                "capacity_mtpa", "announcement_date", "evidence_text", "confidence"]
        events = [dict(zip(cols, row)) for row in cur.fetchall()]

print(f"\n[3] 最近60天事件: {len(events)} 条")
for e in events[:5]:
    print(f"  {e['announcement_date']} | {e['company']} | {e['event_type']} | "
          f"供给:{e['supply_impact']} | 置信度:{e['confidence']}")

# ---------------------------------------------------------------------------
# 4. Run full pipeline via generate_daily_state (ONLY once)
# ---------------------------------------------------------------------------
print("\n[4] 运行 Agent A + C + D ...")

from services.daily_report import generate_daily_state

report = generate_daily_state(
    commodity_code="PTA",
    trade_date=date.today(),
    numeric_data=numeric_data,
    recent_events=events,
    llm_client=llm,
)

# Extract results
agent_a = report.get("agent_a", {})
agent_c = report.get("agent_c", {})
agent_d = report.get("agent_d", {})

print(f"  Agent A: direction={agent_a.get('direction')} confidence={agent_a.get('confidence')}")
print(f"  Agent C: supply={agent_c.get('supply_trend')} demand={agent_c.get('demand_trend')}")
if agent_d.get("fut_interpretation"):
    print(f"  Agent D: fut={agent_d['fut_interpretation'].get('direction')} "
          f"stock={agent_d['stock_interpretation'].get('direction')}")
    print(f"  一致性: {agent_d.get('consistency')}")

# ---------------------------------------------------------------------------
# 5. Summary Report
# ---------------------------------------------------------------------------
print("\n" + "=" * 60)
print("📋 综合分析结论")
print("=" * 60)

supply = agent_c.get("supply_trend", "数据不足") if isinstance(agent_c, dict) else "数据不足"
demand = agent_c.get("demand_trend", "数据不足") if isinstance(agent_c, dict) else "数据不足"
print(f"\n供给侧: {supply}")
print(f"需求侧: {demand}")

if isinstance(agent_d, dict) and agent_d.get("fut_interpretation"):
    fut = agent_d["fut_interpretation"]
    print(f"\n期货观点: {fut.get('direction')}")
    print("理由:")
    for r in fut.get("reasoning", []):
        print(f"  • {r}")
    print("风险点:")
    for r in fut.get("risk_points", []):
        print(f"  ⚠️ {r}")
    print("进场考虑:")
    for r in fut.get("entry_considerations", []):
        print(f"  ▶ {r}")
else:
    print("\n期货观点: 数据不足")

if isinstance(agent_d, dict) and agent_d.get("stock_interpretation"):
    stk = agent_d["stock_interpretation"]
    print(f"\n股票观点: {stk.get('direction')}")
    print(f"上游视角: {stk.get('upstream_view', '')}")
    print(f"下游视角: {stk.get('downstream_view', '')}")
    print(f"一体化视角: {stk.get('一体化_view', '')}")
    print("\n受影响公司:")
    for c in stk.get("affected_companies", []):
        print(f"  {c.get('code')} {c.get('name')}: {c.get('impact')} - {c.get('reason')}")
else:
    print("\n股票观点: 数据不足")

if isinstance(agent_d, dict) and agent_d.get("consistency"):
    c = agent_d["consistency"]
    rw = agent_d.get("reality_weight", {})
    print(f"\n期现一致性: {c}")
    if rw:
        print(f"期货更偏: {'现实' if rw.get('fut_more_real') else '预期'}")
        print(f"股票更偏: {'现实' if rw.get('stock_more_expectation') else '预期'}")
        print(f"解释: {rw.get('explanation', '')}")

if agent_d.get("hedge_suggestion"):
    print(f"\n对冲建议: {agent_d.get('hedge_suggestion')}")

print(f"\n综合方向: {report.get('overall_direction')} (置信度: {report.get('overall_confidence')})")
print(f"市场状态: {report.get('state_type')}")
print(f"关键结论: {report.get('key_takeaway', '')}")

print("\n" + "=" * 60)
