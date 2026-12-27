#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""解析抖音分享口令/短链/长链接并下载原视频到指定目录（支持 Range 分片断点续传与全片解码校验）。"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

import requests


def find_tool(name):
    w = shutil.which(name)
    if w:
        return w
    if name == 'ffmpeg':
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            if exe and Path(exe).is_file():
                return exe
        except Exception:
            pass
    local = os.environ.get('LOCALAPPDATA')
    cands = []
    if local:
        cands.append(Path(local) / 'Microsoft' / 'WinGet' / 'Links' / f'{name}.exe')
    for c in cands:
        if c.is_file():
            return str(c)
    return None

PC_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
IOS_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.6 Mobile/15E148 Safari/604.1'


def clean_filename(s, max_len=45):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', s or '')
    s = re.sub(r'\s+', ' ', s).strip(' .-_')
    return s[:max_len].strip(' .-_') or '视频'


def extract_json_after(html, marker):
    idx = html.find(marker)
    if idx < 0:
        return None
    brace = html.find('{', idx + len(marker))
    if brace < 0:
        return None
    obj, _end = json.JSONDecoder().raw_decode(html[brace:])
    return obj


def deep_find_item(node):
    if isinstance(node, dict):
        if 'desc' in node and isinstance(node.get('video'), dict) and isinstance(node['video'].get('play_addr'), dict):
            return node
        for v in node.values():
            r = deep_find_item(v)
            if r is not None:
                return r
    elif isinstance(node, list):
        for v in node:
            r = deep_find_item(v)
            if r is not None:
                return r
    return None


def resolve_meta(share_text, no_proxy=False, play_uri_override=None):
    urls = re.findall(r'https?://[^\s<>"，。]+', share_text or '')
    urls = [u.rstrip(').,;】）]') for u in urls]
    douyin_urls = [u for u in urls if 'douyin.com' in u or 'iesdouyin.com' in u]
    target_url = douyin_urls[0] if douyin_urls else (urls[0] if urls else None)

    session = requests.Session()
    if no_proxy:
        session.trust_env = False

    item_id = None
    final_page_url = None
    if target_url:
        r = session.get(target_url, headers={'User-Agent': PC_UA}, allow_redirects=True, timeout=30)
        final_page_url = r.url
        candidates = [final_page_url] + [h.url for h in r.history]
        for u in candidates:
            m = re.search(r'/video/(\d{15,22})', u) or re.search(r'modal_id=(\d{15,22})', u)
            if m:
                item_id = m.group(1)
                break
    elif re.fullmatch(r'\d{15,22}', (share_text or '').strip()):
        item_id = share_text.strip()
    if not item_id:
        raise RuntimeError(f'无法从输入解析作品 ID；链接={target_url}')

    share_page = f'https://www.iesdouyin.com/share/video/{item_id}/'
    r2 = session.get(share_page, headers={'User-Agent': IOS_UA, 'Referer': 'https://www.iesdouyin.com/'}, timeout=30)
    rd = extract_json_after(r2.text, 'window._ROUTER_DATA')
    item = deep_find_item(rd) if rd else None
    if item is None:
        raise RuntimeError('分享页未解析到 videoInfo（可能被风控或页面结构变更；请改用 Browser Use 打开作品页提取视频地址）')

    video = item.get('video') or {}
    play_addr = video.get('play_addr') or {}
    url_list = play_addr.get('url_list') or []
    url_list = [u.replace('http://', 'https://', 1) for u in url_list]
    play_uri = play_addr.get('uri') or ''
    candidates = list(url_list)
    if play_uri:
        for host in ('https://www.douyin.com', 'https://api.amemv.com'):
            candidates.append(f'{host}/aweme/v1/play/?video_id={play_uri}&ratio=1080p&line=0')
    # 去重保序
    seen_c, ordered_c = set(), []
    for u in candidates:
        if u not in seen_c:
            seen_c.add(u)
            ordered_c.append(u)

    # 依次用 Range 0-0 探测候选地址，收集可达且文件大小一致的 CDN 池
    cdn_pool = []
    total_size = None
    probe_errs = []
    for cu in ordered_c:
        try:
            h = session.get(cu, headers={
                'User-Agent': PC_UA, 'Referer': 'https://www.douyin.com/', 'Range': 'bytes=0-0'
            }, stream=True, timeout=(12, 20), allow_redirects=True)
            cr = h.headers.get('Content-Range', '')
            m = re.search(r'/(\d+)', cr)
            size = int(m.group(1)) if m else (int(h.headers['Content-Length']) if h.headers.get('Content-Length') else None)
            final_c = h.url
            h.close()
            if size:
                if total_size is None:
                    total_size = size
                    cdn_pool.append(final_c)
                elif size == total_size and final_c not in cdn_pool:
                    cdn_pool.append(final_c)
                if len(cdn_pool) >= 2:
                    break
        except Exception as e:
            probe_errs.append(f'{cu[:80]}: {type(e).__name__}')

    cdn_url = cdn_pool[0] if cdn_pool else (ordered_c[0] if ordered_c else None)
    if not cdn_url:
        raise RuntimeError('作品数据中缺少 play_addr.url_list 播放地址')

    author = ((item.get('author') or {}).get('nickname')) or '抖音作者'
    desc = (item.get('desc') or '').strip()
    duration_ms = video.get('duration') or item.get('duration')
    return {
        'item_id': item_id,
        'canonical_url': f'https://www.douyin.com/video/{item_id}',
        'final_page_url': final_page_url,
        'author': author,
        'desc': desc,
        'duration_ms': duration_ms,
        'play_uri': play_uri,
        'cdn_url': cdn_url,
        'cdn_pool': cdn_pool,
        'total_size': total_size,
        'cdn_probe_errors': probe_errs,
        'no_proxy': no_proxy,
    }


def download_range(meta, out_path, workers=24, chunk_mb=4, max_retries=8):
    total = meta['total_size']
    cdn_url = meta['cdn_url']
    chunk_size = chunk_mb * 1024 * 1024
    n_chunks = (total + chunk_size - 1) // chunk_size
    state_file = Path(out_path)
    done_path = Path(str(state_file) + '.done.json')

    done = set()
    if state_file.exists() and done_path.exists():
        try:
            st = json.loads(done_path.read_text(encoding='utf-8'))
            if st.get('total_size') == total:
                done = set(st.get('done', []))
        except Exception:
            done = set()

    if not state_file.exists():
        with open(state_file, 'wb') as f:
            f.truncate(total)

    lock = threading.Lock()
    f = open(state_file, 'r+b')
    session_local = threading.local()

    def get_session():
        if not hasattr(session_local, 's'):
            s = requests.Session()
            if meta.get('no_proxy'):
                s.trust_env = False
            session_local.s = s
        return session_local.s

    def save_done():
        done_path.write_text(json.dumps({
            'total_size': total, 'cdn_url': cdn_url, 'done': sorted(done)
        }), encoding='utf-8')

    pool = meta.get('cdn_pool') or [cdn_url]

    def fetch_chunk(idx):
        start = idx * chunk_size
        end = min(total - 1, start + chunk_size - 1)
        last_err = None
        for attempt in range(1, max_retries + 1):
            # 每轮换一个候选 CDN 重试，避免单一境外/卡顿节点拖死
            u_try = pool[(attempt - 1) % len(pool)] if pool else cdn_url
            try:
                s = get_session()
                r = s.get(u_try, headers={
                    'User-Agent': PC_UA, 'Referer': 'https://www.douyin.com/',
                    'Range': f'bytes={start}-{end}',
                    'Connection': 'close',
                }, stream=True, timeout=(15, 60))
                if r.status_code not in (200, 206):
                    r.close()
                    raise RuntimeError(f'HTTP {r.status_code}')
                buf = bytearray()
                for blk in r.iter_content(chunk_size=65536):
                    if blk:
                        buf.extend(blk)
                r.close()
                want = end - start + 1
                if len(buf) < want and r.status_code == 206:
                    raise RuntimeError(f'short chunk {len(buf)}/{want}')
                # 单连接未走 Range 返回整文件时，截取对应片段
                if r.status_code == 200 and len(buf) == total:
                    buf = buf[start:end + 1]
                if len(buf) != want:
                    raise RuntimeError(f'size mismatch {len(buf)} != {want}')
                with lock:
                    f.seek(start)
                    f.write(buf)
                    done.add(idx)
                    if len(done) % 5 == 0 or len(done) == n_chunks:
                        f.flush()
                        save_done()
                return idx
            except Exception as e:
                last_err = e
                if attempt == max_retries:
                    raise RuntimeError(f'chunk {idx} failed after {max_retries} tries: {last_err}')
                time.sleep(min(15, 1.0 * (2 ** (attempt - 1))))

    pending = [i for i in range(n_chunks) if i not in done]
    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = [ex.submit(fetch_chunk, i) for i in pending]
            for fu in as_completed(futs):
                fu.result()
        f.flush()
    finally:
        f.close()
    return state_file


def verify_mp4(path):
    ff = find_tool('ffmpeg')
    if not ff:
        return False, 'ffmpeg not found; run `python -m pip install imageio-ffmpeg` or install ffmpeg'
    r = subprocess.run([ff, '-v', 'error', '-i', str(path), '-f', 'null', '-'],
                       capture_output=True, text=True, timeout=600)
    return r.returncode == 0, (r.stderr or '')[:500]


def find_video_subdir(root_dir):
    root = Path(root_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    subs = [p for p in root.iterdir() if p.is_dir()]
    named = [p for p in subs if '视频' in p.name]
    if named:
        return named[0]
    scored = sorted(subs, key=lambda p: len(list(p.glob('*.mp4'))), reverse=True)
    if scored and list(scored[0].glob('*.mp4')):
        return scored[0]
    v = root / '视频'
    v.mkdir(exist_ok=True)
    return v


def main():
    ap = argparse.ArgumentParser(description='Resolve and download Douyin video via HTTP Range chunks.')
    ap.add_argument('share_text', help='Share copy text, short URL, long video URL, or item_id.')
    ap.add_argument('--root-dir', default=None, help='Target root folder (e.g. Desktop/秋芝2046). Auto-detects its video subfolder.')
    ap.add_argument('--out-dir', default=None, help='Explicit video output directory (overrides --root-dir).')
    ap.add_argument('--work-dir', default=None, help='Temp working directory for partial chunks and metadata JSON.')
    ap.add_argument('--slug', default=None, help='Optional short filename slug; defaults to cleaned video desc.')
    ap.add_argument('--workers', type=int, default=24, help='Concurrent range connections (default 24; lower to 10-12 on unstable proxy).')
    ap.add_argument('--chunk-mb', type=int, default=4, help='Range chunk size in MB (default 4).')
    ap.add_argument('--no-proxy', action='store_true', help='Bypass system/env proxy.')
    ap.add_argument('--skip-download', action='store_true', help='Only resolve metadata and save meta.json (no download).')
    args = ap.parse_args()

    work_dir = Path(args.work_dir).expanduser().resolve() if args.work_dir else Path(tempfile.mkdtemp(prefix='douyin_fetch_'))
    work_dir.mkdir(parents=True, exist_ok=True)

    meta = resolve_meta(args.share_text, no_proxy=args.no_proxy)
    (work_dir / 'video_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')

    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else (
        find_video_subdir(args.root_dir) if args.root_dir else None
    )
    if out_dir is None:
        raise RuntimeError('Must provide --out-dir or --root-dir')
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = clean_filename(args.slug or meta['desc'].split('#')[0].strip() or meta['item_id'], 40)
    author = clean_filename(meta['author'], 20)
    final_path = out_dir / f'{author}_{slug}.mp4'

    if args.skip_download:
        print(json.dumps({'downloaded': False, 'meta_only': True, 'video_path': str(final_path), 'meta': meta}, ensure_ascii=False, indent=2))
        return

    if not meta.get('total_size'):
        raise RuntimeError(f'未能从任何候选地址探测到文件大小，CDN 不可达：{meta.get("cdn_probe_errors")}。可尝试 --no-proxy 或用浏览器兜底获取播放地址。')

    if final_path.exists() and final_path.stat().st_size == meta['total_size']:
        ok, detail = verify_mp4(final_path)
        if ok:
            print(json.dumps({'downloaded': False, 'reused_existing': True, 'video_path': str(final_path), 'meta': meta}, ensure_ascii=False, indent=2))
            return

    part = work_dir / f'{meta["item_id"]}.mp4.part'
    download_range(meta, part, workers=max(1, args.workers), chunk_mb=max(1, args.chunk_mb))
    ok, detail = verify_mp4(part)
    if not ok:
        raise RuntimeError(f'ffmpeg decode verification failed: {detail}')

    shutil.move(str(part), str(final_path))
    done_json = Path(str(part) + '.done.json')
    if done_json.exists():
        done_json.unlink()
    print(json.dumps({
        'downloaded': True, 'video_path': str(final_path), 'size_bytes': final_path.stat().st_size,
        'verified_decode': True, 'work_dir': str(work_dir), 'meta': meta,
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
