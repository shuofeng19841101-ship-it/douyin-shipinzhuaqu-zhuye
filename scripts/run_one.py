#!/usr/bin/env python3
"""单条抖音作品一键全流程：解析 → 下载 → 拆解 → Word → 刷新清单。"""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import cache_path, ensure_layout, safe_title, suffix, save_known, write_catalog
import fetch, analyze, build_doc


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', required=True, help='作品数字 ID、douyin.com/video/<ID> 或 v.douyin.com 短链')
    ap.add_argument('--folder', required=True, help='主播根目录，内含 视频/ 与 逐字稿/')
    ap.add_argument('--agent', default='workbuddy', help='生成智能体名，用于 -<名称>生成 后缀')
    ap.add_argument('--title', default='')
    ap.add_argument('--source-json', default='', help='可选 catalog.json，用于刷新完整清单')
    ap.add_argument('--model-dir', default=None)
    ap.add_argument('--threads', type=int, default=16, help='下载并发线程；源站限流时改为 1')
    ap.add_argument('--asr-threads', type=int, default=4)
    ap.add_argument('--step', type=int, default=0)
    ap.add_argument('--match-existing-case', action='store_true')
    args = ap.parse_args()

    folder = ensure_layout(args.folder)
    cache = cache_path(folder)
    rec = fetch.resolve(args.id, cache)
    if not rec:
        print('RESOLVE FAILED', args.id, flush=True)
        return 1
    vid = rec['item_id']
    title = args.title or (rec['desc'] or '').split('#')[0].strip() or vid
    short = safe_title(title)
    sfx = suffix(args.agent)
    if args.match_existing_case:
        for p in (folder / '视频').glob(f'*{short[:10]}*'):
            import re
            m = re.search(r'-([^-]*生成)\.mp4$', p.name)
            if m:
                sfx = m.group(1); break
    video = folder / '视频' / f'{folder.name}_{short}-{sfx}.mp4'
    doc = folder / '逐字稿' / f'{folder.name}_{short}_逐字稿与声画拆解-{sfx}.docx'
    v = cache / vid
    v.mkdir(parents=True, exist_ok=True)

    # 记录 ID ↔ 标题，便于清单按文件名匹配状态
    known = json.load(open(cache / 'known_id_title.json', encoding='utf-8')) if (cache / 'known_id_title.json').is_file() else {}
    known[vid] = title
    save_known(folder, known)

    if not (video.is_file() and fetch.verify_mp4(video)):
        parts = cache / 'parts' / vid
        fetch.download(rec['play_url'], video, parts, args.threads)
    assert fetch.verify_mp4(video), '视频解码校验失败'
    print('VIDEO OK', video, flush=True)

    info = {**rec, 'title': title, 'video_path': str(video), 'source': f'https://www.douyin.com/video/{vid}'}
    json.dump(info, open(cache / f'rec_{vid}.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    analyze.main(video=str(video), work_dir=str(v), title=title, source=info['source'],
                 model_dir=args.model_dir, threads=args.asr_threads, step=args.step)
    build_doc.main(v, doc, folder.name)
    write_catalog(folder, args.agent, args.source_json or None, args.match_existing_case)
    print('DONE', vid, title, flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
