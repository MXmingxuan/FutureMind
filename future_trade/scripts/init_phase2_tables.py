"""
Initialize Phase 2 database tables in future_trade PostgreSQL.
Creates: commodity_master, company_master, company_chain_exposure, event_fact, commodity_state_daily

Usage:
    python scripts/init_phase2_tables.py
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from db import get_connection

DDL_STATEMENTS = [
    # B.1 commodity_master
    """
    CREATE TABLE IF NOT EXISTS commodity_master (
        id SERIAL PRIMARY KEY,
        commodity_code VARCHAR(20) UNIQUE NOT NULL,
        commodity_name VARCHAR(100) NOT NULL,
        exchange VARCHAR(10) NOT NULL,
        unit VARCHAR(20),
        notes TEXT,
        created_at TIMESTAMP DEFAULT NOW()
    );
    """,

    # B.2 company_master
    """
    CREATE TABLE IF NOT EXISTS company_master (
        id SERIAL PRIMARY KEY,
        stock_code VARCHAR(10) UNIQUE NOT NULL,
        stock_name VARCHAR(100) NOT NULL,
        exchange VARCHAR(10),
        industry VARCHAR(100),
        is_listed BOOLEAN DEFAULT TRUE,
        created_at TIMESTAMP DEFAULT NOW()
    );
    """,

    # B.3 company_chain_exposure
    """
    CREATE TABLE IF NOT EXISTS company_chain_exposure (
        id SERIAL PRIMARY KEY,
        stock_code VARCHAR(10) NOT NULL,
        commodity_code VARCHAR(20) NOT NULL,
        chain_position VARCHAR(50),
        exposure_degree VARCHAR(20),
        一体化程度 VARCHAR(20),
        capacity_mtpa DECIMAL(10,2),
        created_at TIMESTAMP DEFAULT NOW(),
        UNIQUE(stock_code, commodity_code)
    );
    """,

    # B.4 event_fact (core missing table)
    """
    CREATE TABLE IF NOT EXISTS event_fact (
        id SERIAL PRIMARY KEY,
        event_id VARCHAR(100) UNIQUE NOT NULL,
        company VARCHAR(100) NOT NULL,
        stock_code VARCHAR(10),
        commodity VARCHAR(20) DEFAULT 'PTA',
        chain_position VARCHAR(50),
        event_type VARCHAR(50) NOT NULL,
        product VARCHAR(100),
        capacity_mtpa DECIMAL(10,2),
        supply_impact VARCHAR(20),
        demand_impact VARCHAR(20),
        effective_date DATE,
        announcement_date DATE NOT NULL,
        time_horizon VARCHAR(20),
        evidence_text TEXT,
        confidence VARCHAR(10),
        source_art_code VARCHAR(100),
        created_at TIMESTAMP DEFAULT NOW()
    );
    """,

    # event_fact indexes
    """
    CREATE INDEX IF NOT EXISTS idx_event_commodity ON event_fact(commodity, announcement_date);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_event_company ON event_fact(stock_code, announcement_date);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_event_type ON event_fact(event_type);
    """,

    # B.5 commodity_state_daily
    """
    CREATE TABLE IF NOT EXISTS commodity_state_daily (
        id SERIAL PRIMARY KEY,
        commodity_code VARCHAR(20) NOT NULL,
        trade_date DATE NOT NULL,
        numeric_direction VARCHAR(20),
        numeric_confidence VARCHAR(10),
        basis_signal TEXT,
        warehouse_signal TEXT,
        volume_signal TEXT,
        supply_trend VARCHAR(50),
        demand_trend VARCHAR(50),
        cost_trend VARCHAR(50),
        data_event_consistency VARCHAR(20),
        trend_confidence VARCHAR(10),
        fut_direction VARCHAR(20),
        fut_reasoning JSONB,
        fut_risk_points JSONB,
        stock_direction VARCHAR(20),
        affected_companies JSONB,
        overall_direction VARCHAR(20),
        overall_confidence VARCHAR(10),
        report_text TEXT,
        created_at TIMESTAMP DEFAULT NOW(),
        UNIQUE(commodity_code, trade_date)
    );
    """,

    # commodity_state_daily index
    """
    CREATE INDEX IF NOT EXISTS idx_state_commodity_date ON commodity_state_daily(commodity_code, trade_date);
    """,
]


def main():
    with get_connection() as conn:
        with conn.cursor() as cur:
            for sql in DDL_STATEMENTS:
                cur.execute(sql)
                conn.commit()
                # Extract table/index name for logging
                first_words = sql.strip().split()
                if first_words[0] == "CREATE" and first_words[1] == "TABLE":
                    print(f"  Created table: {first_words[2]}")
                elif first_words[0] == "CREATE" and first_words[1] == "INDEX":
                    # Extract index name from ON clause
                    on_idx = sql.find(" ON ")
                    if on_idx > 0:
                        idx_name = sql[sql.find("IF NOT EXISTS") + 13:on_idx].strip()
                        print(f"  Created index: {idx_name}")
    print("\nPhase 2 tables created successfully.")


if __name__ == "__main__":
    main()
