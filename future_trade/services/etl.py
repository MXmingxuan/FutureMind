"""
ETL services for bridging analysis results to Phase 2 tables.

Provides:
- upsert_event_facts(): Convert notice analysis → event_fact records
- get_events_by_commodity(): Query event_fact by commodity and date range
"""
import logging
from datetime import date
from typing import Any

import psycopg2

from db import get_connection

logger = logging.getLogger(__name__)


# =============================================================================
# event_fact ETL
# =============================================================================

def upsert_event_facts(events: list[dict]) -> int:
    """
    Upsert a list of event_fact records into the database.

    Args:
        events: List of event dictionaries with fields matching event_fact columns:
            - event_id (str): Unique identifier
            - company (str): Company name
            - stock_code (str, optional): Stock code
            - commodity (str, default='PTA'): Commodity code
            - chain_position (str, optional): upstream/midstream/downstream
            - event_type (str): expansion/maintenance/shutdown/commission/order_change/cost_change
            - product (str, optional): Product name
            - capacity_mtpa (float, optional): Capacity in million tonnes per year
            - supply_impact (str): increase/decrease/no_change/uncertain
            - demand_impact (str): increase/decrease/no_change/uncertain
            - effective_date (date, optional): When the event takes effect
            - announcement_date (date): Announcement date
            - time_horizon (str, optional): short_term/medium_term/long_term
            - evidence_text (str, optional): Evidence snippet
            - confidence (str, optional): high/medium/low
            - source_art_code (str, optional): Source announcement art_code

    Returns:
        Number of records upserted
    """
    if not events:
        return 0

    columns = [
        "event_id", "company", "stock_code", "commodity", "chain_position",
        "event_type", "product", "capacity_mtpa", "supply_impact", "demand_impact",
        "effective_date", "announcement_date", "time_horizon", "evidence_text",
        "confidence", "source_art_code",
    ]

    conflict_cols = ["event_id"]
    update_cols = [c for c in columns if c not in conflict_cols]

    with get_connection() as conn:
        with conn.cursor() as cur:
            for event in events:
                values = []
                for col in columns:
                    val = event.get(col)
                    if isinstance(val, (list, dict)):
                        val = psycopg2.extras.Json(val)
                    values.append(val)

                placeholders = ", ".join(["%s"] * len(columns))
                col_str = ", ".join(columns)
                updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in update_cols)

                sql = f"""
                    INSERT INTO event_fact ({col_str})
                    VALUES ({placeholders})
                    ON CONFLICT (event_id) DO UPDATE SET {updates}
                """
                cur.execute(sql, values)
    return len(events)


def get_events_by_commodity(
    commodity: str = "PTA",
    days: int = 30,
    end_date: date | None = None,
    event_type: str | None = None,
) -> list[dict]:
    """
    Query event_fact records by commodity and date range.

    Args:
        commodity: Commodity code (default 'PTA')
        days: Number of days to look back (default 30)
        end_date: End date (default today)
        event_type: Optional filter by event type

    Returns:
        List of event_fact records as dicts
    """
    if end_date is None:
        end_date = date.today()

    from datetime import timedelta
    start_date = end_date - timedelta(days=days)

    with get_connection() as conn:
        with conn.cursor() as cur:
            if event_type:
                cur.execute(
                    """
                    SELECT event_id, company, stock_code, commodity, chain_position,
                           event_type, product, capacity_mtpa, supply_impact, demand_impact,
                           effective_date, announcement_date, time_horizon, evidence_text,
                           confidence, source_art_code, created_at
                    FROM event_fact
                    WHERE commodity = %s
                      AND announcement_date >= %s
                      AND announcement_date <= %s
                      AND event_type = %s
                    ORDER BY announcement_date DESC, created_at DESC
                    """,
                    (commodity, start_date, end_date, event_type),
                )
            else:
                cur.execute(
                    """
                    SELECT event_id, company, stock_code, commodity, chain_position,
                           event_type, product, capacity_mtpa, supply_impact, demand_impact,
                           effective_date, announcement_date, time_horizon, evidence_text,
                           confidence, source_art_code, created_at
                    FROM event_fact
                    WHERE commodity = %s
                      AND announcement_date >= %s
                      AND announcement_date <= %s
                    ORDER BY announcement_date DESC, created_at DESC
                    """,
                    (commodity, start_date, end_date),
                )
            rows = cur.fetchall()
            cols = [
                "event_id", "company", "stock_code", "commodity", "chain_position",
                "event_type", "product", "capacity_mtpa", "supply_impact", "demand_impact",
                "effective_date", "announcement_date", "time_horizon", "evidence_text",
                "confidence", "source_art_code", "created_at",
            ]
            return [dict(zip(cols, row)) for row in rows]


# =============================================================================
# Bridge: notice_analyzer → event_fact
# =============================================================================

def notice_analysis_to_event_fact(notice_result: dict, notice_info: dict) -> dict:
    """
    Convert a notice analysis result (single_notice_v2.md format) into an event_fact record.

    Args:
        notice_result: The LLM analysis output from single_notice_v2.md
            Expected fields: event_type, supply_impact, demand_impact, cost_impact,
            confidence, impact_level, time_horizon, capacity_change_mt,
            key_facts, pta_price_direction, reasoning
        notice_info: Notice metadata including art_code, stock_code, stock_name,
            notice_date, title

    Returns:
        event_fact dict ready for upsert_event_facts()
    """
    # Map impact directions
    impact_map = {
        "增加": "increase",
        "减少": "decrease",
        "不变": "no_change",
        "不确定": "uncertain",
    }
    supply_impact = impact_map.get(notice_result.get("supply_impact", ""), "uncertain")
    demand_impact = impact_map.get(notice_result.get("demand_impact", ""), "uncertain")

    # Map time_horizon
    horizon_map = {
        "短期(1个月内)": "short_term",
        "中期(1-3个月)": "medium_term",
        "长期(3个月以上)": "long_term",
    }
    time_horizon = horizon_map.get(notice_result.get("time_horizon", ""), "medium_term")

    # Map event_type from v2 format
    event_type_map = {
        "产能扩张": "expansion",
        "产能收缩": "shutdown",
        "需求变化": "demand_change",
        "成本变化": "cost_change",
        "政策影响": "policy",
        "融资重组": "financing",
        "股权激励": "incentive",
        "其他": "other",
    }
    event_type = event_type_map.get(notice_result.get("event_type", ""), "other")

    # Build evidence_text from key_facts and reasoning
    key_facts = notice_result.get("key_facts", [])
    reasoning = notice_result.get("reasoning", "")
    evidence_parts = key_facts[:2] if key_facts else []
    if reasoning:
        evidence_parts.append(reasoning)
    evidence_text = " | ".join(evidence_parts) if evidence_parts else notice_result.get("pta_price_direction", "")

    # Capacity change (in million tonnes per year)
    capacity_mtpa = notice_result.get("capacity_change_mt", 0) or None

    # Generate event_id
    art_code = notice_info.get("art_code", "")
    event_type_key = notice_result.get("event_type", "other")
    event_id = f"{art_code}_{event_type_key}" if art_code else f"{notice_info.get('stock_code', 'unknown')}_{event_type}"

    return {
        "event_id": event_id,
        "company": notice_info.get("stock_name", ""),
        "stock_code": notice_info.get("stock_code"),
        "commodity": "PTA",
        "chain_position": None,
        "event_type": event_type,
        "product": None,
        "capacity_mtpa": capacity_mtpa,
        "supply_impact": supply_impact,
        "demand_impact": demand_impact,
        "effective_date": None,
        "announcement_date": notice_info.get("notice_date"),
        "time_horizon": time_horizon,
        "evidence_text": evidence_text,
        "confidence": notice_result.get("confidence", "medium"),
        "source_art_code": art_code,
    }
