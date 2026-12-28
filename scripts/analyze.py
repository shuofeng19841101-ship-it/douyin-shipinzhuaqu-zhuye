#!/usr/bin/env python3
"""抽帧/音频、SenseVoice 转写、字幕与全画幅 OCR、语音风格量化、生成 meta.json。"""
import argparse, difflib, glob, json, os, re, subprocess as sp, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
import imageio_ffmpeg as ff

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import WATERMARK, norm_text, safe_title

SKILL_DIR = Path(__file__).resolve().parent.parent


def find_model(explicit=None):
    cands = []
    if explicit:
        cands.append(Path(explicit))
    if os.environ.get('SENSEVOICE_MODEL_DIR'):
        cands.append(Path(os.environ['SENSEVOICE_MODEL_DIR']))
    cands.extend(sorted((SKILL_DIR / 'models').glob('sherpa-onnx-sense-voice*')))
    home = Path.home()
    patterns = ['Documents/Codex/**/sherpa-onnx-sense-voice*',
                'WorkBuddy/**/sherpa-onnx-sense-voice*',
                '.agents/skills/*/models/sherpa-onnx-sense-voice*']
    for pat in patterns:
        cands.extend(sorted(home.glob(pat)))
    for c in cands:
        if (c / 'model.int8.onnx').is_file() and (c / 'tokens.txt').is_file():
            return str(c)
    raise RuntimeError('未找到 SenseVoice 模型（需 model.int8.onnx + tokens.txt）；请用 --model-dir 或 SENSEVOICE_MODEL_DIR 指定')


def prepare(video, v):
    F = ff.get_ffmpeg_exe()
    (v / 'shots').mkdir(parents=True, exist_ok=True)
    sp.run([F, '-y', '-loglevel', 'error', '-i', str(video), '-vf', 'fps=1,scale=480:-2',
            '-start_number', '0', '-q:v', '3', str(v / 'shots/%04d.jpg')], check=True)
    sp.run([F, '-y', '-loglevel', 'error', '-i', str(video), '-vn', '-ar', '16000', '-ac', '1',
            '-f', 's16le', str(v / 'audio.pcm')], check=True)
    p = sp.run([F, '-i', str(video)], stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
               encoding='utf-8', errors='ignore')
    meta = [l.strip() for l in p.stdout.splitlines() if 'Duration:' in l or 'Video:' in l]
    print('PREPARE', ' | '.join(meta), 'shots', len(os.listdir(v / 'shots')), flush=True)


def asr(v, model_dir, threads=4):
    import sherpa_onnx as so
    out_file = v / 'asr.json'
    if out_file.is_file():
        print('ASR EXISTS', flush=True)
        return
    x = np.fromfile(str(v / 'audio.pcm'), dtype='<i2').astype('float32') / 32768
    sr = 16000
    r = so.OfflineRecognizer.from_sense_voice(
        model=f'{model_dir}/model.int8.onnx', tokens=f'{model_dir}/tokens.txt',
        use_itn=True, language='zh', num_threads=threads)
    y = x[:len(x) // 160 * 160].reshape(-1, 160)
    energy = np.convolve((y ** 2).mean(axis=1), np.ones(10) / 10, 'same')
    i, out = 0, []
    while i < len(y):
        lo, hi = i + 750, min(i + 1370, len(y))
        j = lo + int(energy[lo:hi].argmin()) if len(y) - i > 1450 else len(y)
        seg = np.pad(x[i * 160:j * 160], (3200, 3200))
        s = r.create_stream(); s.accept_waveform(sr, seg); r.decode_stream(s)
        out.append({'start': round(i / 100, 2), 'end': round(j / 100, 2),
                    'text': (s.result.text or '').strip()})
        i = j
    json.dump(out, open(out_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('ASR segments', len(out), 'chars', sum(len(o['text']) for o in out), flush=True)


def ocr_subs(v):
    from rapidocr_onnxruntime import RapidOCR
    out_file = v / 'subs_ocr.json'
    if out_file.is_file():
        print('SUBS OCR EXISTS', flush=True)
        return
    ocr = RapidOCR()
    files = sorted(glob.glob(str(v / 'shots/*.jpg')))
    rows, last = [], ''
    for i, p in enumerate(files):
        im = Image.open(p).convert('RGB').crop((70, 222, 410, 270)).resize((1020, 144))
        res, _ = ocr(np.asarray(im))
        txt = ''.join(r[1] for r in (res or [])).strip()
        txt = WATERMARK.sub('', txt).replace('32571643812', '').strip()
        if txt and txt != last:
            rows.append([i, txt])
            last = txt
        if i % 120 == 0:
            print('  sub ocr', i, flush=True)
    json.dump(rows, open(out_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('SUBS OCR unique', len(rows), flush=True)


def frame_ocr(v, step):
    from rapidocr_onnxruntime import RapidOCR
    out_file = v / 'frame_ocr.json'
    if out_file.is_file():
        print('FRAME OCR EXISTS', flush=True)
        return
    ocr = RapidOCR()
    files = sorted(glob.glob(str(v / 'shots/*.jpg')))
    anchors = sorted(set(min(len(files) - 1, t + k * 2)
                         for t in range(0, max(1, len(files) - 5), step) for k in range(3)))
    out = {}
    for i in anchors:
        im = Image.open(files[i]).convert('RGB').resize((960, 540))
        res, _ = ocr(np.asarray(im))
        keep = []
        for r in (res or []):
            box, txt = r[0], r[1].strip()
            ys = [p[1] for p in box]; xs = [p[0] for p in box]
            if min(ys) > 420 and max(ys) < 550 and min(xs) < 860:
                continue
            if '抖音号' in txt or re.fullmatch(r'[\d\W]{6,}', txt):
                continue
            if len(txt) >= 2:
                keep.append(txt)
        out[str(i)] = ' / '.join(keep[:8])
    json.dump(out, open(out_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('FRAME OCR', len(out), flush=True)


def voice(v):
    out_file = v / 'voice.json'
    if out_file.is_file():
        print('VOICE EXISTS', flush=True)
        return json.load(open(out_file, encoding='utf-8'))
    x = np.fromfile(str(v / 'audio.pcm'), dtype='<i2').astype('float32') / 32768
    f = np.lib.stride_tricks.sliding_window_view(x, 640)[::320]
    t = np.arange(len(f)) * 0.02
    power = 20 * np.log10(np.maximum((f ** 2).mean(1) ** .5, 1e-6))
    pitch = []
    for b in np.array_split(f, max(1, len(f) // 80)):
        b = b - b.mean(1, keepdims=True)
        c = np.fft.irfft(abs(np.fft.rfft(b, n=2048)) ** 2)[:, :200]
        k = c[:, 40:200].argmax(1) + 40
        q = c[np.arange(len(k)), k] / (c[:, 0] + 1e-12)
        pitch.extend(np.where(q > 0.56, 16000 / k, 0))
    pitch = np.array(pitch)
    quiet = np.flatnonzero(power < -36)
    pauses = []
    for g in np.split(quiet, np.flatnonzero(np.diff(quiet) > 1) + 1):
        if len(g) >= 15:
            pauses.append([round(float(t[g[0]]), 2), round(len(g) * 0.02, 2)])

    asr = json.load(open(v / 'asr.json', encoding='utf-8'))
    def count(z):
        return sum(1 if ord(c) > 127 else 0.55 for c in z if not c.isspace())
    minute = []
    for m in range(int(np.ceil(t[-1] / 60))):
        a, b = m * 60, min((m + 1) * 60, t[-1])
        seg = [o for o in asr if a <= o['start'] < b]
        y = power[(t >= a) & (t < b)]
        p = pitch[(t >= a) & (t < b)]
        pv = p[(p > 0) & (y > -32)]
        minute.append({'minute': m, 'chars': round(sum(count(o['text']) for o in seg)),
                       'db_p10': round(float(np.percentile(y, 10)), 1),
                       'db_p50': round(float(np.percentile(y, 50)), 1),
                       'db_p90': round(float(np.percentile(y, 90)), 1),
                       'f0_p50': round(float(np.percentile(pv, 50))) if len(pv) else 0,
                       'f0_p90': round(float(np.percentile(pv, 90))) if len(pv) else 0})
    summary = {'duration': round(float(t[-1]), 2), 'pauses_over_0_3s': pauses, 'minute': minute,
               'total_chars': sum(count(o['text']) for o in asr),
               'db_p50': round(float(np.percentile(power, 50)), 1),
               'f0_p10': round(float(np.percentile(pitch[(pitch > 0) & (power > -32)], 10))),
               'f0_p50': round(float(np.percentile(pitch[(pitch > 0) & (power > -32)], 50))),
               'f0_p90': round(float(np.percentile(pitch[(pitch > 0) & (power > -32)], 90)))}
    json.dump(summary, open(out_file, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('VOICE cpm', round(summary['total_chars'] / (t[-1] / 60), 1),
          'db', summary['db_p50'], 'f0', summary['f0_p50'], 'pauses', len(pauses), flush=True)
    return summary


def norm_sub(z):
    z = WATERMARK.sub('', z)
    z = re.sub(r'32571643812', '', z).replace('：', '').replace('  ', ' ').strip()
    return z.strip(' .。·-│|')


def dedup(seq):
    out = []
    for z in seq:
        z = z.strip()
        if len(z) < 2:
            continue
        if out and difflib.SequenceMatcher(None, out[-1], z).ratio() > 0.72:
            if len(z) > len(out[-1]):
                out[-1] = z
            continue
        out.append(z)
    return out


def build_meta(v, title, source, voice, step):
    subs = [[t, norm_sub(z)] for t, z in json.load(open(v / 'subs_ocr.json', encoding='utf-8'))]
    subs = [[t, z] for t, z in subs if len(z) >= 2]
    asr = json.load(open(v / 'asr.json', encoding='utf-8'))
    focr = json.load(open(v / 'frame_ocr.json', encoding='utf-8'))
    files = sorted(glob.glob(str(v / 'shots/*.jpg')))
    n, dur = len(files), voice['duration']
    def tc(t): return '%02d:%02d' % divmod(int(t), 60)
    def sub_range(a, b, limit=110):
        s = '；'.join(dedup([z for t, z in subs if a <= t < b]))
        return s[:limit] + ('…' if len(s) > limit else '')
    def spoken_range(a, b, limit=100):
        s = ''.join(o['text'].strip() for o in asr if a <= o['start'] < b).replace(' ', '')
        return s[:limit] + ('…' if len(s) > limit else '')
    NOISE = re.compile(r'抖音|秋芝2046|抖[音普]|Q秋芝|[鱼色]炉子|\d{6,}')
    def frame_text(times, limit=66):
        parts = []
        for t in times:
            z = focr.get(str(min(n - 1, t)), '')
            if not z:
                continue
            items = [WATERMARK.sub('', x).strip(' .。·-│|') for x in z.split(' / ')]
            items = [x[:26] for x in items if 3 <= len(x) <= 32 and not NOISE.search(x)]
            z = ' / '.join(items[:2])
            if z and z not in parts:
                parts.append(z)
        s = ' / '.join(parts)
        return s[:limit] + ('…' if len(s) > limit else '')

    bands = max(5, min(8, int(dur // 150)))
    intro_table = [['回看位置', '这一段的任务', '画面与声音怎么配合']]
    for b in range(bands):
        a, z = int(dur * b / bands), int(dur * (b + 1) / bands)
        anchor = min(n - 1, a + min(6, (z - a) // 3))
        ft = frame_text([anchor], 60)
        visual = ('画面文字：' + ft + '；' if ft else '') + '字幕/口播：' + sub_range(a, a + min(12, z - a), 52)
        intro_table.append([f'{tc(a)}–{tc(z)}', sub_range(a, z, 34), visual])

    anchors = list(range(0, max(1, n - 5), step))
    stories = []
    for k, t in enumerate(anchors, 1):
        times = [min(n - 1, t + j * 2) for j in range(3)]
        ft, cap = frame_text(times, 66), spoken_range(t, min(n, t + step), 100)
        lead = ft.split(' / ')[0][:24] if ft else (cap[:22] if cap else '画面段落')
        bits = []
        if ft: bits.append('画面文字：' + ft + '。')
        if cap: bits.append('同期口播：' + cap + '。')
        stories.append([f'{k:02d}  ' + lead, times,
                        ''.join(bits) if bits else '此段以实拍画面与音乐过渡为主，无密集字幕。'])

    per_page = 5
    story_pages = []
    for i in range(0, len(stories), per_page):
        chunk = stories[i:i + per_page]
        a = chunk[0][1][0]; b = min(n - 1, chunk[-1][1][-1] + step)
        story_pages.append({'page_title': f'动画分镜  {i // per_page + 1:02d}',
                            'sub': f'动画分镜  /  原片截帧 · {tc(a)}–{tc(b)}', 'stories': chunk})

    vb = max(4, min(6, int(dur // 180)))
    voice_blocks = []
    for b in range(vb):
        a, z = int(dur * b / vb), int(dur * (b + 1) / vb)
        seg = [r for r in voice['minute'] if a // 60 <= r['minute'] < z // 60]
        cpm = int(sum(r['chars'] for r in seg) / max(1, (z - a) / 60))
        db = round(sum(r['db_p50'] for r in seg) / max(1, len(seg)), 1)
        f0 = round(sum(r['f0_p50'] for r in seg) / max(1, len(seg)))
        voice_blocks.append([f'{tc(a)}–{tc(z)}   节奏与声线',
            f'本段识别约 {cpm} 字/分钟，中位音量约 {db} dBFS，基频中位约 {f0} Hz。'
            + ('口播密集，画面以连续演示与字幕提示为主。' if cpm >= 250 else
               '语速相对舒缓，给动画与操作演示留出观察时间。')
            + ('同期字幕：' + sub_range(a, a + min(20, z - a), 60) if subs else '')])

    minute_labels = [sub_range(m * 60, (m + 1) * 60, 24)[:22] or '画面演示 / 过渡'
                     for m in range(len(voice['minute']))]
    meta = {
        'title': title, 'short': safe_title(title), 'source': source,
        'intro_title': '《' + title + '》声画拆解',
        'intro_stills': [min(8, n - 1), min(int(dur * 0.42), n - 1), min(int(dur * 0.78), n - 1)],
        'intro_lead': sub_range(0, min(150, dur), 190),
        'intro_table': intro_table,
        'howto': f'第 2–{len(story_pages) + 1} 页按原片顺序选取 {len(stories)} 组动画分镜，每组三帧；随后拆解语音风格与节奏；最后为带时间戳的全片逐字稿。画面按秒采样，时间为本地文件标注，不是逐帧剪辑点。',
        'story_pages': story_pages,
        'voice_overall': f'全片 {tc(dur)}，识别语音约 {voice["total_chars"]} 个计字单位，折合每分钟约 {round(voice["total_chars"] / (dur / 60))} 字；中位音量 {voice["db_p50"]} dBFS，基频中位数 {voice["f0_p50"]} Hz，检测到 {len(voice["pauses_over_0_3s"])} 处 ≥0.3 秒停顿。',
        'voice_blocks': voice_blocks, 'voice_minute_labels': minute_labels,
        'transcript_intro': '主体按原片内嵌字幕逐秒识别并去重整理，保留口语与章节标题；时间是该句首次出现的秒数。字幕本身存在少量识别口误与漏字，英文产品名与参数数字请对照原片使用。',
        'transcript_fix': [], 'transcript_extra': [],
    }
    json.dump(meta, open(v / 'meta.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('META stories', len(stories), 'pages', len(story_pages), flush=True)
    return meta


def run(video, work_dir, title, source='', model_dir=None, threads=4, step=0):
    """供 run_one.py 直接调用的拆解入口；与命令行 main() 共用同一流程。"""
    v = Path(work_dir)
    v.mkdir(parents=True, exist_ok=True)
    prepare(video, v)
    model = find_model(model_dir)
    asr(v, model, threads)
    ocr_subs(v)
    frame_ocr(v, step or (30 if len(os.listdir(v / 'shots')) >= 900 else 20))
    voice_data = voice(v)
    step = step or (30 if voice_data['duration'] >= 900 else 20)
    build_meta(v, title, source, voice_data, step)
    print('ANALYZE DONE', v, flush=True)
    return v


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--video', required=True)
    ap.add_argument('--work-dir', required=True)
    ap.add_argument('--title', required=True)
    ap.add_argument('--source', default='')
    ap.add_argument('--model-dir', default=None)
    ap.add_argument('--threads', type=int, default=4)
    ap.add_argument('--step', type=int, default=0, help='分镜步长秒；0 自动（>=15分钟 30，否则 20）')
    args = ap.parse_args()
    run(args.video, args.work_dir, args.title, args.source,
        args.model_dir, args.threads, args.step)


if __name__ == '__main__':
    main()
