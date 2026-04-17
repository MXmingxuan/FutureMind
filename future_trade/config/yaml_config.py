"""
YAML 全局配置加载器

所有业务配置统一从 config.yaml 读取。
敏感信息（Token）优先读取环境变量。
"""
import os
from pathlib import Path
from functools import lru_cache
from typing import Any

import yaml

# config.yaml 在 repo 根目录（future_trade/ 的上一层）
PROJECT_ROOT = Path(__file__).parent.parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.yaml"
COMMODITIES_DIR = PROJECT_ROOT / "config" / "commodities"


@lru_cache
def load_config() -> dict[str, Any]:
    """加载 config.yaml，缓存结果"""
    if not CONFIG_PATH.exists():
        raise FileNotFoundError(f"配置文件不存在: {CONFIG_PATH}")
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---- 品种配置加载器 ----

@lru_cache
def load_commodity_config(commodity_code: str) -> dict[str, Any]:
    """加载单个品种的 YAML 配置（如 'pta' -> config/commodities/pta.yaml）"""
    filename = f"{commodity_code.lower()}.yaml"
    path = COMMODITIES_DIR / filename
    if not path.exists():
        raise FileNotFoundError(f"品种配置文件不存在: {path}")
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_companies_for_commodity(commodity_code: str) -> list[dict]:
    """获取指定品种的产业链公司列表"""
    cfg = load_commodity_config(commodity_code)
    return cfg.get("companies", [])


def list_commodities() -> list[str]:
    """返回 config/commodities/ 下所有已配置的品种代码列表"""
    if not COMMODITIES_DIR.exists():
        return []
    return sorted([p.stem.lower() for p in COMMODITIES_DIR.glob("*.yaml")])


# ---- 快捷访问函数 ----

def get_pta_stocks() -> list[dict]:
    """PTA 产业链股票列表（向后兼容，内部委托给 get_companies_for_commodity）"""
    return get_companies_for_commodity("pta")


def get_spot_commodities() -> list[dict]:
    """100ppi 现货爬虫品种映射"""
    return load_config().get("spot_commodities", [])


def get_tushare_token() -> str:
    """Tushare Token（优先环境变量）"""
    token = os.environ.get("TUSHARE_TOKEN")
    if token:
        return token
    return load_config().get("tushare", {}).get("token", "")


def get_tushare_start_date() -> str:
    return load_config().get("tushare", {}).get("trade_start_date", "20200101")


def get_crawl_log_dir() -> Path:
    """爬虫日志目录"""
    log_dir = load_config().get("crawl", {}).get("log_dir", "logs")
    return PROJECT_ROOT / log_dir


def get_sync_default_start() -> str:
    return load_config().get("sync", {}).get("default_start_date", "20260101")
