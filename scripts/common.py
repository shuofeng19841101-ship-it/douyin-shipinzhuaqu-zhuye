#!/usr/bin/env python3
"""共享工具：目录、后缀、文件名清洗、状态扫描与清单生成。"""
import csv, difflib, json, os, re, shutil
from pathlib import Path

WATERMARK = re.compile(r'(?:抖[音普管警营科料培]?号|[4科件O晋]营号|科[音商]号|料音号|音号)[:：]?[A-Za-z0-9]{0,4}')
BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')
# 字节系自定义 URL scheme：macOS 未注册处理器会弹「未设定用来打开 URL 的应用程序」
CUSTOM_SCHEME = re.compile(r'(?i)\b(?:bytedance|douyin|snssdk\d*|aweme|tiktok|byteoven)[:/]+[^\s]*')
HTTP_URL = re.compile(r'https?://[^\s<>"\'\u4e00-\u9fff]+', re.I)


def strip_custom_schemes(text):
    """剔除 bytedance/douyin/snssdk 等自定义协议片段（如 dispatch_message），只保留可安全处理的文本。

    这些协议是字节系 App 内嵌 WebView 的 JSBridge 地址，不是视频链接；
    在 macOS 上点击或唤起会触发系统弹窗，因此解析前一律剥离，且绝不写回产物。
    """
    return CUSTOM_SCHEME.sub(' ', text or '')


def extract_douyin_refs(text):
    """从整段分享文案/口令中安全提取 HTTP(S) 链接与 15+ 位作品数字 ID。"""
    s = strip_custom_schemes(text)
    refs = []
    for m in HTTP_URL.finditer(s):
        u = m.group(0).rstrip('.,;:!?)]}')
        if any(h in u for h in ('douyin.com', 'iesdouyin.com')):
            refs.append(u)
    for m in re.finditer(r'(?<!\d)(\d{15,})(?!\d)', s):
        if m.group(1) not in refs:
            refs.append(m.group(1))
    return refs


def suffix(agent):
    """-<智能体名>生成，例如 -workbuddy生成 / -豆包生成。"""
    a = (agent or 'workbuddy').strip()
    return a if a.endswith('生成') else a + '生成'


def suffix_from_name(name):
    m = re.search(r'-([^-]+?生成)(?:\.|$|\s)', name)
    return m.group(1) if m else ''


def norm_text(s):
    s = WATERMARK.sub('', s or '')
    s = re.sub(r'[^\w\u4e00-\u9fff]+', '', s)
    return s.replace('_', '').lower()


def safe_title(s, limit=34):
    s = BAD_CHARS.sub('', s or '').strip()
    s = re.sub(r'\s+', '', s)
    s = re.sub(r'#[^#\s]+', '', s).strip()
    return s[:limit] or '未命名作品'


def ensure_layout(folder):
    folder = Path(folder).expanduser().resolve()
    for sub in ['视频', '逐字稿', '.workbuddy_cache']:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    return folder


def cache_path(folder):
    return Path(folder) / '.workbuddy_cache'


def known_map(folder):
    p = cache_path(folder) / 'known_id_title.json'
    return json.load(open(p, encoding='utf-8')) if p.is_file() else {}


def save_known(folder, mapping):
    p = cache_path(folder) / 'known_id_title.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    json.dump(mapping, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def read_existing_csv(folder):
    """读取已有清单，返回 {id: row_dict} 与文件名。"""
    files = sorted(Path(folder).glob('*_作品清单-*.csv'), key=lambda p: -p.stat().st_mtime)
    if not files:
        return {}, None
    out = {}
    with open(files[0], encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            if row.get('作品ID'):
                out[row['作品ID']] = row
    return out, files[0]


def collect_items(folder, source_json=None):
    """合并 catalog.json、已有 CSV、known_id_title 与目录中的视频/Word 文件。"""
    folder = Path(folder)
    items = {}
    known = known_map(folder)
    old, _ = read_existing_csv(folder)

    if source_json and Path(source_json).is_file():
        cat = json.load(open(source_json, encoding='utf-8'))
        for p in cat.get('pinned', []):
            kind = 'note' if p.get('type') == 'note' else 'video'
            items[str(p['id'])] = {'id': str(p['id']), 'title': p.get('title', ''),
                                   'pinned': True, 'type': kind}
        for v in cat.get('videos', []):
            if str(v['id']) in items:
                continue
            items[str(v['id'])] = {'id': str(v['id']), 'title': v.get('title', ''),
                                   'pinned': False, 'type': v.get('type', 'video')}
    for i, row in old.items():
        if i not in items:
            items[i] = {'id': i, 'title': row.get('标题', ''), 'pinned': row.get('标记') == '置顶',
                        'type': 'note' if '/note/' in row.get('作品链接', '') else 'video'}
        elif not items[i]['title']:
            items[i]['title'] = row.get('标题', '')
        if i not in known and row.get('标题'):
            known[i] = row['标题']

    # 从目录中的已有文件反推作品（无 catalog.json 时也能刷新状态）
    docs = list((folder / '逐字稿').glob('*.docx')) + list((folder / '视频').glob('*.mp4'))
    for p in docs:
        stem = p.stem
        tgt = stem.replace('_逐字稿与声画拆解', '')
        tgt = re.sub(r'^' + re.escape(folder.name) + r'_', '', tgt)
        tgt = re.sub(r'-[^-]*生成$', '', tgt).strip('_')
        if not tgt:
            continue
        nt = norm_text(tgt)
        best, score = None, 0
        for i, row in old.items():
            cand = norm_text(row.get('标题', '')) or norm_text(known.get(i, ''))
            if cand and (cand in nt or nt in cand):
                sc = difflib.SequenceMatcher(None, cand, nt).ratio()
                if sc > score:
                    best, score = i, sc
        if best is None:
            for i, title in known.items():
                cand = norm_text(title)
                if cand and (cand in nt or nt in cand):
                    sc = difflib.SequenceMatcher(None, cand, nt).ratio()
                    if sc > score:
                        best, score = i, sc
        if best and score >= 0.55 and best not in items:
            items[best] = {'id': best, 'title': old.get(best, {}).get('标题') or known.get(best, tgt),
                           'pinned': False, 'type': 'video'}

    save_known(folder, known)
    return items


def detect_done(folder, item_id, title, old_row=None):
    """按磁盘实际文件判定状态与对应 Word 文件。"""
    stem = safe_title(title)
    variants = {norm_text(stem)}
    if old_row and old_row.get('标题'):
        variants.add(norm_text(old_row['标题']))
    if old_row and old_row.get('已有拆解文件'):
        p = Path(old_row['已有拆解文件']).stem.replace('_逐字稿与声画拆解', '')
        p = re.sub(r'^' + re.escape(folder.name) + r'_', '', p)
        p = re.sub(r'-[^-]*生成$', '', p)
        variants.add(norm_text(p))
    variants = {v for v in variants if len(v) >= 3}

    def hit(p):
        name = p.stem.replace('_逐字稿与声画拆解', '')
        name = re.sub(r'^' + re.escape(folder.name) + r'_', '', name)
        name = re.sub(r'-[^-]*生成$', '', name)
        nn = norm_text(name)
        return any(v in nn or nn in v for v in variants)

    docs = [p for p in (folder / '逐字稿').glob('*.docx') if hit(p) and '~$' not in p.name]
    if docs:
        p = max(docs, key=lambda x: x.stat().st_mtime)
        return suffix_from_name(p.name) or '已拆解', p.name
    vids = [p for p in (folder / '视频').glob('*.mp4') if hit(p)]
    if vids:
        p = max(vids, key=lambda x: x.stat().st_mtime)
        return '仅视频', p.name
    if old_row and old_row.get('状态') not in ('', '未拆解', '图文(跳过)'):
        return old_row['状态'], old_row.get('已有拆解文件', '')
    return '未拆解', ''


def write_catalog(folder, agent, source_json=None, match_existing_case=False):
    folder = ensure_layout(folder)
    items = collect_items(folder, source_json)
    old, _ = read_existing_csv(folder)
    sfx = suffix(agent)
    rows = []
    for i, (vid, it) in enumerate(items.items(), 1):
        kind = it.get('type', 'video')
        url = f"https://www.douyin.com/{kind}/{vid}"
        status, doc = detect_done(folder, vid, it['title'], old.get(vid))
        if status == '仅视频':
            status, doc = '未拆解', ''
        if kind == 'note' and status == '未拆解':
            status = '图文(跳过)'
        if status == '未拆解':
            status = '未拆解'
        elif match_existing_case and doc:
            found = suffix_from_name(doc)
            if found:
                status = found
        elif status.endswith('生成'):
            status = status  # 保留磁盘上实际生成方后缀
        rows.append([i, vid, url, '置顶' if it.get('pinned') else '', it['title'], status, doc])

    author = folder.name
    if source_json and Path(source_json).is_file():
        try:
            author = json.load(open(source_json, encoding='utf-8')).get('author') or author
        except Exception:
            pass
    author = BAD_CHARS.sub('_', str(author))
    csv_path = folder / f'{author}_作品清单-{sfx}.csv'
    with open(csv_path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['序号', '作品ID', '作品链接', '标记', '标题', '状态', '已有拆解文件'])
        w.writerows(rows)

    todo = [r for r in rows if r[5] == '未拆解']
    txt_path = folder / f'{author}_未拆解作品链接-{sfx}.txt'
    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write(f'{author} 未拆解作品链接清单（共 {len(todo)} 条）\n')
        f.write('可直接说「把清单里剩下的抖音作品拆解成 Word」\n\n')
        for r in todo:
            f.write(f'{r[0]:02d}  {r[2]}  {r[4]}\n')

    skipped = sum(row[5] == '图文(跳过)' for row in rows)
    done = len(rows) - len(todo) - skipped
    print(f'CATALOG total={len(rows)} done={done} skipped={skipped} todo={len(todo)} '
          f'csv={csv_path} txt={txt_path}', flush=True)
    return {'total': len(rows), 'done': done, 'skipped': skipped, 'todo': len(todo),
            'csv': str(csv_path), 'txt': str(txt_path)}
