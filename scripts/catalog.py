#!/usr/bin/env python3
"""按磁盘实际文件生成/刷新作品清单 CSV 与未拆解链接 TXT。"""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import write_catalog


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--folder', required=True)
    ap.add_argument('--agent', default='workbuddy')
    ap.add_argument('--source-json', default='', help='第 1 步采集的 catalog.json 路径')
    ap.add_argument('--match-existing-case', action='store_true')
    args = ap.parse_args()
    write_catalog(args.folder, args.agent, args.source_json or None, args.match_existing_case)


if __name__ == '__main__':
    main()
