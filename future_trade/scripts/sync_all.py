#!/usr/bin/env python3
"""
全量数据同步脚本

一键同步所有数据源：
1. 东方财富公告（sync_notices.py）
2. Tushare 期货行情（sync_tushare.py）
3. 100ppi.com 现货价格（crawl_100ppi_spot.py）

Usage:
    python scripts/sync_all.py
    python scripts/sync_all.py --from 20250101
    python scripts/sync_all.py --notice-only
    python scripts/sync_all.py --fut-only
    python scripts/sync_all.py --spot-only
"""
import subprocess
import sys
import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

TODAY = date.today().strftime("%Y%m%d")


def run_script(name: str, cmd: list[str], check: bool = True) -> int:
    """执行子脚本，返回 returncode"""
    print(f"\n{'='*60}")
    print(f">>> [{name}] {' '.join(cmd)}")
    print('='*60)
    result = subprocess.run(cmd, cwd=Path(__file__).parent.parent)
    if check and result.returncode != 0:
        print(f"!!! [{name}] 失败，returncode={result.returncode}")
    else:
        print(f"<<< [{name}] 完成")
    return result.returncode


def main():
    parser = argparse.ArgumentParser(description="全量数据同步")
    parser.add_argument("--from", dest="from_date", default="20260101",
                        help="起始日期 YYYYMMDD（默认: 20260101）")
    parser.add_argument("--to", dest="to_date", default=TODAY,
                        help="截止日期 YYYYMMDD（默认: 今天）")
    parser.add_argument("--notice-only", action="store_true", help="只同步公告")
    parser.add_argument("--fut-only", action="store_true", help="只同步期货行情")
    parser.add_argument("--spot-only", action="store_true", help="只同步现货价格")
    parser.add_argument("--full", action="store_true",
                        help="从 20100101 全量同步（慎用，耗时较长）")
    parser.add_argument(
        "--commodity",
        default=None,
        help="品种代码，如 pta / px（默认：同步所有品种公告）",
    )
    args = parser.parse_args()

    from_dt = args.from_date
    to_dt = args.to_date

    if args.full:
        from_dt = "20100101"
        print("⚠️  全量模式：从 20100101 开始同步（期货数据量大，耗时较长）")

    scripts = []

    # 东方财富公告（全部 8 只 PTA 股票）
    if not args.fut_only and not args.spot_only:
        notice_cmd = [
            sys.executable, "scripts/sync_notices.py",
            "--start", from_dt, "--end", to_dt,
        ]
        if args.commodity:
            notice_cmd.extend(["--commodity", args.commodity])
        scripts.append(("东方财富公告", notice_cmd))

    # Tushare 期货行情（增量）
    if not args.notice_only and not args.spot_only:
        scripts.append(("Tushare 期货行情", [
            sys.executable, "scripts/sync_tushare.py",
            "--start", from_dt, "--end", to_dt,
        ]))

    # 100ppi.com 现货价格
    if not args.notice_only and not args.fut_only:
        scripts.append(("100ppi 现货价格", [
            sys.executable, "scripts/crawl_100ppi_spot.py",
            "--start", from_dt, "--end", to_dt,
        ]))

    if not scripts:
        print("错误：未选择任何数据源（检查 --notice-only / --fut-only / --spot-only 参数）")
        sys.exit(1)

    print(f"\n{'='*60}")
    print(f"全量数据同步")
    print(f"  区间: {from_dt} ~ {to_dt}")
    print(f"  数据源: {[s[0] for s in scripts]}")
    print(f"{'='*60}")

    failed = []
    for name, cmd in scripts:
        rc = run_script(name, cmd, check=False)
        if rc != 0:
            failed.append(name)

    print(f"\n{'='*60}")
    if not failed:
        print("✅ 全部同步完成")
    else:
        print(f"⚠️  以下数据源失败: {', '.join(failed)}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
