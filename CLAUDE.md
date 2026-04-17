# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

**Important**: See `docs/CHANGELOG.md` for a record of bug fixes, architectural changes, and notable decisions.

## Project Overview

**Future Trade** is a PTA (精对苯二甲酸) industry chain data analysis platform. It combines:
- Futures price data (Tushare)
- Spot price data (100ppi.com)
- Corporate announcements (East Money) for 8 PTA-related listed companies
- Stock data (Tushare, stored in separate `fcta` database)

## Core Commands

```bash
cd future_trade

# Sync futures data (Tushare) - incremental from last date
python scripts/sync_tushare.py

# Full sync from 2010
python scripts/sync_tushare.py --full

# Sync announcements (East Money) - all PTA companies
python scripts/sync_notices.py

# Single stock announcements
python scripts/sync_notices.py --stock 000301

# Date range
python scripts/sync_notices.py --stock 000301 --start 20250101 --end 20260401

# Export data by commodity
python scripts/export_by_commodity.py

# Calculate basis factor
python scripts/calc_basis_factor.py
```

## Architecture

```
future_trade/
├── config/postgres_config.py    # Settings (DB, Tushare token, rate limits)
├── db/connection.py            # Connection pooling (future_trade + fcta databases)
├── fetchers/                   # FCTA-style data fetchers
│   ├── base_fetcher.py         # Base class: rate limiting (0.5s), retry, upsert
│   ├── fut_daily_fetcher.py    # Futures daily OHLCV
│   ├── fut_mapping_fetcher.py  # Main contract mapping
│   ├── fut_wsr_fetcher.py      # Warehouse receipts
│   └── notice_fetcher.py       # East Money announcements
├── models/                     # Data models
└── scripts/                    # Sync orchestration scripts
```

### BaseFetcher Pattern

All fetchers inherit from `BaseFetcher` which provides:
- **Rate limiting**: 0.5s between API calls
- **Retry with exponential backoff**: 5 retries, max 30s wait
- **Upsert**: `ON CONFLICT DO UPDATE` for data consistency
- **Date iteration**: `fetch_all_by_date_range()` for batch fetching

```python
class MyFetcher(BaseFetcher):
    @property
    def table_name(self) -> str:
        return "my_table"
    
    @property
    def api_name(self) -> str:
        return "my_api_method"  # Tushare pro API method name
```

### Database Layout

| Database | Content | Key Tables |
|----------|---------|------------|
| `future_trade` | Futures + Spot + Announcements | `fut_daily`, `price_data`, `basis_factor_daily`, `announcements` |
| `fcta` | Stock data (shared with fcta-equity project) | `eq_daily`, `eq_daily_features` |

**PTA Industry Chain Companies** (8 stocks in `announcements` table):
- 上游炼化: 荣盛石化(002493), 恒逸石化(000703), 恒力石化(600346), 东方盛虹(000301)
- 下游聚酯: 桐昆股份(601233), 新凤鸣(603225)
- 瓶片: 万凯新材(301216), 三房巷(600370)

### Announcement Priority

| Priority | Types |
|----------|-------|
| ⭐⭐⭐ | 重大事项(投资/合同), 业绩预告/快报 |
| ⭐⭐ | 融资公告, 资产重组 |
| ⭐ | 股权激励 |
| 低优先级 | 高管变动, 股东大会 |

## Data Models

- `fut_daily`: trade_date, ts_code, open, high, low, close, vol, oi
- `price_data`: trade_date, commodity_code, spot_price
- `basis_factor_daily`: trade_date, commodity_code, basis (spot - futures)
- `announcements`: art_code(PK), stock_code, stock_name, title, notice_date, f_node_name, s_node_name, full_text(HTML), attach_url

## Key Design Decisions

1. **Per-date fetching**: Fetches day-by-day instead of per-contract for speed
2. **HTML full_text**: Announcements stored as HTML for LLM analysis
3. **Dual database**: `fcta` shared with equity project to avoid duplication
4. **Conflict-based upsert**: Uses PostgreSQL `ON CONFLICT DO UPDATE` for idempotent sync
