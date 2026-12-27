#!/usr/bin/env python3
"""解析抖音作品播放源并分段并发下载为 mp4。"""
import argparse, concurrent.futures as cf, json, os, re, subprocess as sp, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ensure_layout, safe_title, suffix, strip_custom_schemes

UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
      'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1')
BASE = ['curl.exe', '-fsSL', '--connect-timeout', '12', '--max-time', '120', '-A', UA] if os.name == 'nt' else \
       ['curl', '-fsSL', '--connect-timeout', '12', '--max-time', '120', '-A', UA]


def find_key(o, key):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                return v
            r = find_key(v, key)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find_key(v, key)
            if r is not None:
                return r
    return None


def extract_id(s):
    """先从分享文案剥离自定义 URL scheme，再提取作品数字 ID / HTTPS 链接。"""
    s = strip_custom_schemes(s).strip()
    m = re.search(r'/(?:video|note)/(\d{15,})', s)
    if m:
        return m.group(1)
    m = re.search(r'(?<!\d)(\d{15,})(?!\d)', s)
    if m:
        return m.group(1)
    m = re.search(r'https?://[^\s<>"\'\u4e00-\u9fff]+', s, re.I)
    if m and any(h in m.group(0) for h in ('douyin.com', 'iesdouyin.com')):
        return m.group(0).rstrip('.,;:!?)]}')
    return s


def resolve_short_link(url):
    """仅用 HTTPS 跟随 v.douyin.com 短链重定向，提取数字作品 ID。"""
    try:
        r = sp.run(BASE + ['-sIL', '--max-redirs', '8', url], capture_output=True,
                   text=True, encoding='utf-8', errors='ignore', timeout=40)
        locs = re.findall(r'(?im)^location:\s*(\S+)', r.stdout or '')
        for loc in reversed(locs):
            m = re.search(r'/(?:video|note|share/video)/(\d{15,})', loc)
            if m:
                return m.group(1)
    except Exception:
        pass
    return None


def resolve(item_id, cache_dir=None):
    item_id = extract_id(item_id)
    if re.match(r'(?i)^https?://', item_id):
        item_id = resolve_short_link(item_id) or item_id
    share = f'https://www.iesdouyin.com/share/video/{item_id}/'
    d = {}
    for trial in range(6):
        r = sp.run(BASE + ['-sL', '--max-redirs', '5', share], capture_output=True,
                   text=True, encoding='utf-8', errors='ignore')
        html = r.stdout or ''
        if cache_dir:
            Path(cache_dir).mkdir(parents=True, exist_ok=True)
            Path(cache_dir, f'share_{item_id}.html').write_text(html, encoding='utf-8')
        m = re.search(r'_ROUTER_DATA\s*=\s*(\{.*?\});?\s*</script>', html, re.S)
        if m:
            try:
                d = json.loads(m.group(1))
                break
            except Exception:
                pass
        time.sleep(1.5)
    item_list = find_key(d, 'item_list')
    item = item_list[0] if isinstance(item_list, list) and item_list else {}
    pa = find_key(item, 'play_addr') or {}
    urls = pa.get('url_list') or []
    play = next((u for u in urls if 'playwm' in u), urls[0] if urls else '')
    if not play:
        return None
    return {'item_id': item_id, 'video_id': pa.get('uri'), 'play_url': play,
            'author': find_key(item, 'nickname') or '', 'desc': find_key(item, 'desc') or '',
            'duration': find_key(item, 'duration') or 0}


def get_size(url):
    for _ in range(8):
        r = sp.run(BASE + ['-D', '-', '-r', '0-31', url], stdout=sp.PIPE, stderr=sp.PIPE)
        m = re.search(rb'bytes 0-31/(\d+)', r.stdout)
        if m:
            return int(m.group(1))
        time.sleep(1)
    return 0


def download(url, out_path, parts_dir, threads=16, chunk=500000):
    size = get_size(url)
    if not size:
        raise RuntimeError('无法获取视频大小，播放源可能已过期')
    out_path = Path(out_path)
    parts_dir = Path(parts_dir)
    parts_dir.mkdir(parents=True, exist_ok=True)
    count = (size + chunk - 1) // chunk

    def part(i):
        p = parts_dir / f'{i:04d}'
        a, b = i * chunk, min((i + 1) * chunk, size) - 1
        want = b - a + 1
        if p.is_file() and p.stat().st_size == want:
            return True
        for trial in range(18):
            r = sp.run(BASE + ['-r', f'{a}-{b}', '-o', str(p), url],
                       stdout=sp.PIPE, stderr=sp.PIPE)
            if p.is_file() and p.stat().st_size == want:
                return True
            if p.is_file() and p.stat().st_size != want:
                p.unlink(missing_ok=True)
            time.sleep(min(2 + trial * 0.3, 5))
        return False

    print(f'DOWNLOAD size={size} chunks={count} threads={threads}', flush=True)
    with cf.ThreadPoolExecutor(threads) as pool:
        results = list(pool.map(part, range(count)))
    if not all(results):
        missing = [i for i, ok in enumerate(results) if not ok]
        raise RuntimeError(f'分片下载未完成，缺失 {len(missing)} 片（前 5：{missing[:5]}），可重跑续传')

    tmp = out_path.with_suffix('.part.mp4')
    with open(tmp, 'wb') as f:
        for i in range(count):
            with open(parts_dir / f'{i:04d}', 'rb') as p:
                shutil_copyfileobj(p, f)
    tmp.replace(out_path)
    return size


def shutil_copyfileobj(src, dst):
    while True:
        b = src.read(1024 * 1024)
        if not b:
            break
        dst.write(b)


def verify_mp4(path):
    try:
        import imageio_ffmpeg as ff
        exe = ff.get_ffmpeg_exe()
    except Exception:
        return True
    r = sp.run([exe, '-v', 'error', '-i', str(path), '-f', 'null', '-'], capture_output=True, text=True)
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', required=True)
    ap.add_argument('--folder', required=True)
    ap.add_argument('--agent', default='workbuddy')
    ap.add_argument('--title', default='')
    ap.add_argument('--threads', type=int, default=16)
    ap.add_argument('--match-existing-case', action='store_true')
    args = ap.parse_args()

    folder = ensure_layout(args.folder)
    rec = resolve(args.id, cache_path := folder / '.workbuddy_cache')
    if not rec:
        print('RESOLVE FAILED', args.id, flush=True)
        return 1
    title = args.title or rec['desc'].split('#')[0].strip() or args.id
    short = safe_title(title)
    sfx = suffix(args.agent)
    if args.match_existing_case:
        for p in (folder / '视频').glob(f'*{short[:10]}*'):
            found = re.search(r'-([^-]*生成)\.mp4$', p.name)
            if found:
                sfx = found.group(1)
                break
    out = folder / '视频' / f'{folder.name}_{short}-{sfx}.mp4'
    if out.is_file() and verify_mp4(out):
        print('EXISTS', out, flush=True)
        print(json.dumps({**rec, 'title': title, 'video_path': str(out)}, ensure_ascii=False), flush=True)
        return 0
    parts = folder / '.workbuddy_cache' / 'parts' / rec['item_id']
    size = download(rec['play_url'], out, parts, args.threads)
    ok = verify_mp4(out)
    print('DOWNLOADED', out, size, 'decode_ok=', ok, flush=True)
    info = {**rec, 'title': title, 'video_path': str(out), 'size': size, 'decode_ok': ok}
    (folder / '.workbuddy_cache' / f'rec_{rec["item_id"]}.json').write_text(
        json.dumps(info, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(info, ensure_ascii=False), flush=True)
    return 0 if ok else 2


if __name__ == '__main__':
    sys.exit(main())
