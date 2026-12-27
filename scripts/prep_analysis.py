#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""抖音视频声画拆解的本地预处理工具集。

子命令：
  probe   探测规格、提取 16k 单声道音频、计算 EBU R128 响度与 silencedetect 静音段
  sheets  按固定间隔抽取总览 contact sheets（3x4 网格 + 时间标签）
  subs    按指定时间点裁剪底部硬字幕区域并竖向拼成校对条（支持自定义裁剪框）
  asr     调用 mediakit-cli asr-subtitles 并轮询（或直接 --asr-json 归一化已有结果），输出语速统计
  merge   按精确 start_time / 唯一子串应用校对修正，合并成带无口播说明行的逐字稿时间线并做字符守恒校验
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')


def ensure_ascii_video(video_path, work_dir):
    """Windows 下 OpenCV/ffmpeg 遇到非 ASCII 路径偶发打开失败，优先在同卷建硬链接。"""
    video_path = Path(video_path).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    s = str(video_path)
    if os.name == 'nt' and not s.isascii():
        alias = work_dir / '_video_ascii.mp4'
        if not alias.exists():
            try:
                os.link(video_path, alias)
            except OSError:
                shutil.copy2(str(video_path), str(alias))
        return alias
    return video_path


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


def run_cmd(argv, timeout=600):
    return subprocess.run([str(a) for a in argv], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=timeout)


def ffprobe_info(vpath):
    fp = find_tool('ffprobe')
    if fp:
        r = run_cmd([fp, '-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', vpath], 120)
        if r.returncode == 0 and r.stdout.strip():
            j = json.loads(r.stdout)
            v = next((s for s in j.get('streams', []) if s.get('codec_type') == 'video'), {})
            fps_s = v.get('avg_frame_rate') or v.get('r_frame_rate') or '0/1'
            try:
                n, d = fps_s.split('/')
                fps = round(float(n) / float(d), 3) if float(d) else 0.0
            except Exception:
                fps = 0.0
            return {
                'duration_sec': float(j.get('format', {}).get('duration', 0) or 0),
                'width': v.get('width'), 'height': v.get('height'), 'fps': fps,
                'has_audio': any(s.get('codec_type') == 'audio' for s in j.get('streams', [])),
            }
    import cv2
    cap = cv2.VideoCapture(str(vpath))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cnt = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    return {'duration_sec': cnt / fps if fps else 0, 'width': w, 'height': h, 'fps': fps, 'has_audio': True}


def mmss(t):
    m, s = divmod(int(max(0, float(t))), 60)
    return f'{m:02d}:{s:02d}'


def load_font(size):
    from PIL import ImageFont
    candidates = []
    if os.name == 'nt':
        windir = os.environ.get('WINDIR', r'C:\Windows')
        candidates += [str(Path(windir) / 'Fonts' / 'arialbd.ttf'), str(Path(windir) / 'Fonts' / 'msyh.ttc')]
    else:
        candidates += ['/System/Library/Fonts/Supplemental/Arial Bold.ttf',
                       '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf']
    for c in candidates:
        if Path(c).exists():
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                pass
    return ImageFont.load_default()


def cmd_probe(args):
    wdir = Path(args.work_dir).expanduser().resolve()
    wdir.mkdir(parents=True, exist_ok=True)
    vp = ensure_ascii_video(args.video, wdir)
    info = ffprobe_info(vp)
    (wdir / 'probe.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
    ff = find_tool('ffmpeg')
    if not ff:
        raise RuntimeError('未找到 ffmpeg，请先运行 `python -m pip install imageio-ffmpeg`（自带二进制）或安装 ffmpeg。')

    audio = wdir / 'audio.mp3'
    if not audio.exists() or audio.stat().st_size == 0:
        r = run_cmd([ff, '-y', '-i', vp, '-vn', '-ac', '1', '-ar', '16000', '-b:a', '64k', audio], 600)
        if r.returncode != 0:
            raise RuntimeError(f'提取音频失败: {r.stderr[-400:]}')

    metrics = dict(info, audio_mp3=str(audio))
    if info.get('has_audio', True):
        r = run_cmd([ff, '-nostats', '-i', vp, '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-'], 900)
        err = r.stderr or ''
        idx = err.rfind('Summary:')
        tail = err[idx:] if idx >= 0 else err
        m_i = re.search(r'I:\s+([-\d.]+)\s+LUFS', tail)
        m_lra = re.search(r'LRA:\s+([-\d.]+)\s+LU', tail)
        m_p = re.search(r'Peak:\s+([-\d.]+)\s+dBFS', tail)
        metrics.update({
            'integrated_lufs': float(m_i.group(1)) if m_i else None,
            'loudness_range_lu': float(m_lra.group(1)) if m_lra else None,
            'true_peak_dbfs': float(m_p.group(1)) if m_p else None,
        })
        r2 = run_cmd([ff, '-nostats', '-i', vp, '-vn', '-af',
                      f'silencedetect=noise={args.silence_db}dB:d={args.silence_dur}', '-f', 'null', '-'], 900)
        starts = [float(x) for x in re.findall(r'silence_start:\s*([\d.]+)', r2.stderr or '')]
        ends = [(float(a), float(b)) for a, b in re.findall(r'silence_end:\s*([\d.]+)\s*\|\s*silence_duration:\s*([\d.]+)', r2.stderr or '')]
        events = []
        for i, st in enumerate(starts):
            if i < len(ends):
                events.append({'start': st, 'end': ends[i][0], 'duration': round(ends[i][1], 3)})
        metrics['silence_threshold'] = {'db': args.silence_db, 'min_dur': args.silence_dur}
        metrics['silence_events'] = events
        metrics['silence_count'] = len(events)
        metrics['max_silence_sec'] = max((e['duration'] for e in events), default=0)

    (wdir / 'audio_metrics.json').write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


def open_cap(vpath):
    import cv2
    cap = cv2.VideoCapture(str(vpath))
    if not cap.isOpened():
        raise RuntimeError(f'OpenCV 无法打开视频: {vpath}')
    return cap, cv2


def cmd_sheets(args):
    import math
    from PIL import Image, ImageDraw
    wdir = Path(args.work_dir).expanduser().resolve()
    out_dir = wdir / 'sheets'
    out_dir.mkdir(parents=True, exist_ok=True)
    vp = ensure_ascii_video(args.video, wdir)
    info = ffprobe_info(vp)
    dur = info['duration_sec']
    cap, cv2 = open_cap(vp)
    font = load_font(20)
    times = []
    t = float(args.start_offset)
    while t < dur:
        times.append(round(t, 2))
        t += args.step
    paths = []
    per = args.cols * args.rows
    for s_idx in range(math.ceil(len(times) / per)):
        batch = times[s_idx * per:(s_idx + 1) * per]
        ch, cw = args.cell_h, args.cell_w
        bar = 30
        canvas = Image.new('RGB', (cw * args.cols, (ch + bar) * args.rows), (18, 18, 24))
        d = ImageDraw.Draw(canvas)
        for k, ts in enumerate(batch):
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
            ok, fr = cap.read()
            if not ok:
                continue
            im = Image.fromarray(cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)).resize((cw, ch))
            col, row = k % args.cols, k // args.cols
            x0, y0 = col * cw, row * (ch + bar)
            canvas.paste(im, (x0, y0 + bar))
            d.text((x0 + 8, y0 + 3), mmss(ts) + f'  ({ts:.0f}s)', fill=(206, 255, 0), font=font)
        p = out_dir / f'sheet_{s_idx + 1:02d}.jpg'
        canvas.save(str(p), quality=88)
        paths.append(str(p))
    cap.release()
    print(json.dumps({'count': len(paths), 'sheets': paths, 'duration_sec': dur}, ensure_ascii=False, indent=2))


def cmd_subs(args):
    from PIL import Image, ImageDraw
    wdir = Path(args.work_dir).expanduser().resolve()
    out_dir = wdir / 'subs_check'
    out_dir.mkdir(parents=True, exist_ok=True)
    vp = ensure_ascii_video(args.video, wdir)
    if args.times_file:
        ts_list = json.loads(Path(args.times_file).read_text(encoding='utf-8'))
    else:
        ts_list = [float(x) for x in args.times.split(',') if x.strip()]
    x1, y1, x2, y2 = [float(v) for v in args.crop.split(',')]
    cap, cv2 = open_cap(vp)
    font = load_font(20)
    strips = []
    for i in range(0, len(ts_list), args.max_per_image):
        batch = ts_list[i:i + args.max_per_image]
        crops = []
        for ts in batch:
            cap.set(cv2.CAP_PROP_POS_MSEC, ts * 1000)
            ok, fr = cap.read()
            if not ok:
                continue
            h, w = fr.shape[:2]
            sub = fr[int(y1 * h):int(y2 * h), int(x1 * w):int(x2 * w)]
            rgb = cv2.cvtColor(sub, cv2.COLOR_BGR2RGB)
            im = Image.fromarray(rgb)
            nw = args.target_w - 150
            nh = max(1, int(im.height * nw / im.width))
            im = im.resize((nw, nh))
            row_im = Image.new('RGB', (args.target_w, nh + 8), (15, 15, 20))
            d = ImageDraw.Draw(row_im)
            label = f'{mmss(ts)}.{int(round((ts - int(ts)) * 10))}'
            d.text((8, nh // 2 - 10), label, fill=(206, 255, 0), font=font)
            row_im.paste(im, (145, 4))
            crops.append(row_im)
        if not crops:
            continue
        H = sum(c.height for c in crops)
        canvas = Image.new('RGB', (args.target_w, H), (15, 15, 20))
        y = 0
        for c in crops:
            canvas.paste(c, (0, y))
            y += c.height
        p = out_dir / f'check_{i // args.max_per_image + 1:02d}.jpg'
        canvas.save(str(p), quality=92)
        strips.append(str(p))
    cap.release()
    print(json.dumps({'count': len(strips), 'strips': strips}, ensure_ascii=False, indent=2))


def parse_cli_json(text):
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        a, b = text.find('{'), text.rfind('}')
        if a >= 0 and b > a:
            return json.loads(text[a:b + 1])
        raise


def find_subtitle_list(node):
    if isinstance(node, dict):
        if isinstance(node.get('subtitles'), list) and node['subtitles'] and isinstance(node['subtitles'][0], dict):
            return node['subtitles']
        for v in node.values():
            r = find_subtitle_list(v)
            if r:
                return r
    elif isinstance(node, list):
        for v in node:
            r = find_subtitle_list(v)
            if r:
                return r
    return None


def compute_stats(subs):
    dur_end = max(float(s['end_time']) for s in subs)
    n_min = int(dur_end // 60) + (1 if dur_end % 60 > 0 else 0)
    density = []
    for m in range(n_min):
        a, b = m * 60.0, (m + 1) * 60.0
        zh = en = pauses = 0
        max_gap = 0.0
        for i, s in enumerate(subs):
            t0 = float(s['start_time'])
            txt = s['subtitle_text']
            # 按片段重叠时间比例或起点归属统计字数，这里按起点归属所在自然分钟
            if a <= t0 < b:
                zh += len(re.findall(r'[\u4e00-\u9fff]', txt))
                en += len(re.findall(r'[A-Za-z]+(?:[.\-][A-Za-z]+)*|\d+(?:\.\d+)?', txt))
            if i > 0:
                gap = t0 - float(subs[i - 1]['end_time'])
                if a <= t0 < b:
                    if gap >= 0.5:
                        pauses += 1
                    max_gap = max(max_gap, round(gap, 2))
        density.append({'range': f'{mmss(a)}–{mmss(b)}', 'zh': zh, 'en_tokens': en,
                        'units': zh + en, 'pauses_ge_05s': pauses, 'max_gap': round(max_gap, 2)})
    gaps = []
    for i in range(1, len(subs)):
        e0 = float(subs[i - 1]['end_time'])
        s1 = float(subs[i]['start_time'])
        if s1 - e0 >= 5.0:
            gaps.append([round(s1 - e0, 2), e0, s1])
    gaps.sort(reverse=True, key=lambda x: x[0])
    return density, gaps


def cmd_asr(args):
    wdir = Path(args.work_dir).expanduser().resolve()
    wdir.mkdir(parents=True, exist_ok=True)
    if args.asr_json:
        raw = json.loads(Path(args.asr_json).read_text(encoding='utf-8'))
        if isinstance(raw, str):
            raw = json.loads(raw)
        (wdir / 'asr_result.json').write_text(json.dumps(raw, ensure_ascii=False, indent=2), encoding='utf-8')
        segs = find_subtitle_list(raw)
    else:
        audio = wdir / 'audio.mp3'
        if not audio.exists():
            raise RuntimeError(f'未找到 {audio}，请先运行 probe 子命令提取音频。')
        cli = shutil.which('mediakit-cli') or 'mediakit-cli'
        # 参数名与枚举来自已核实的 asr-subtitles reference；提交前核对本机 --help
        submit = [cli, 'video', 'asr-subtitles', '--audio-url', str(audio), '--content-type', 'speech']
        if args.language:
            submit += ['--language', args.language]
        r_help = run_cmd([cli, 'video', 'asr-subtitles', '--help'], 60)
        help_txt = (r_help.stdout or '') + (r_help.stderr or '')
        if '--audio-url' not in help_txt:
            raise RuntimeError('当前 mediakit-cli 的 asr-subtitles 不支持 --audio-url，请先阅读其 --help 核对参数。')
        r = run_cmd(submit, 240)
        if r.returncode != 0:
            raise RuntimeError(f'MediaKit ASR 提交失败 rc={r.returncode}: {(r.stderr or r.stdout)[-600:]}')
        sub_j = parse_cli_json(r.stdout)
        task_id = sub_j.get('task_id') or (sub_j.get('data') or {}).get('task_id')
        if not task_id:
            raise RuntimeError(f'未从提交响应取得 task_id: {str(sub_j)[:400]}')
        (wdir / 'asr_task.json').write_text(json.dumps({'task_id': task_id}, ensure_ascii=False), encoding='utf-8')
        raw = None
        for rnd in range(args.poll_rounds):
            rp = run_cmd([cli, 'shared', 'query-task', '--task-id', task_id, '--poll-complete'], 600)
            try:
                cand = parse_cli_json(rp.stdout)
            except Exception:
                cand = {}
            raw = cand
            (wdir / 'asr_result.json').write_text(json.dumps(cand, ensure_ascii=False, indent=2), encoding='utf-8')
            segs = find_subtitle_list(cand)
            if segs:
                break
            import time
            time.sleep(10)
        if not segs:
            raise RuntimeError(f'轮询 {args.poll_rounds} 轮后仍未取得字幕，请用 mediakit-cli shared query-task 继续查询 task_id={task_id}')

    clean = sorted(
        [{'start_time': float(s.get('start_time', s.get('start', 0))),
          'end_time': float(s.get('end_time', s.get('end', 0))),
          'subtitle_text': str(s.get('subtitle_text', s.get('text', ''))).strip()}
         for s in segs if str(s.get('subtitle_text', s.get('text', ''))).strip()],
        key=lambda x: x['start_time'])
    (wdir / 'subtitles_clean.json').write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding='utf-8')
    (wdir / 'asr_lines.txt').write_text('\n'.join(
        f'{mmss(s["start_time"])} ({s["start_time"]:.2f}s) {s["subtitle_text"]}' for s in clean), encoding='utf-8')
    density, gaps = compute_stats(clean)
    (wdir / 'density_stats.json').write_text(json.dumps(density, ensure_ascii=False, indent=2), encoding='utf-8')
    (wdir / 'top_gaps.json').write_text(json.dumps(gaps[:30], ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'segments': len(clean), 'minutes': len(density),
                      'top_gaps_preview': gaps[:10]}, ensure_ascii=False, indent=2))


def cmd_merge(args):
    wdir = Path(args.work_dir).expanduser().resolve()
    subs = json.loads((wdir / 'subtitles_clean.json').read_text(encoding='utf-8'))
    fx = json.loads(Path(args.fixes).read_text(encoding='utf-8')) if args.fixes else {}
    by_time = {round(float(k), 2): v for k, v in (fx.get('by_time') or {}).items()}
    by_substr = fx.get('by_substr') or []
    sep_override = {round(float(k), 2): v for k, v in (fx.get('sep_override') or {}).items()}
    pronoun_rules = fx.get('pronoun_rules') or []
    prefix_by_time = {round(float(k), 2): v for k, v in (fx.get('prefix_by_time') or {}).items()}
    gap_notes = {int(k): v for k, v in (fx.get('gap_notes') or {}).items()}
    gap_threshold = float(fx.get('gap_threshold', args.gap_threshold))
    max_line_dur = float(fx.get('max_line_dur', 15.5))
    max_line_chars = int(fx.get('max_line_chars', 66))

    for entry in by_substr:
        key, new_text = (entry.get('contains'), entry.get('text')) if isinstance(entry, dict) else (entry[0], entry[1])
        matched = [s for s in subs if key in s['subtitle_text']]
        if len(matched) == 1:
            by_time[round(float(matched[0]['start_time']), 2)] = new_text
        else:
            print(f'WARN 子串 {key!r} 匹配到 {len(matched)} 段，未自动应用')

    items, applied = [], 0
    for s in subs:
        t0 = float(s['start_time'])
        t1 = float(s['end_time'])
        key = round(t0, 2)
        txt = by_time.get(key, s['subtitle_text'])
        if key in by_time:
            applied += 1
        for old, new in pronoun_rules:
            if old in txt:
                txt = txt.replace(old, new)
        items.append({'start': t0, 'end': t1, 'text': txt.strip()})

    groups, pending_notes, cur = [], [], None
    for it in items:
        if cur is None:
            cur = {'start': it['start'], 'last_end': it['end'], 'parts': [(it['start'], it['text'])]}
            continue
        gap = it['start'] - cur['last_end']
        dur = it['end'] - cur['start']
        chars = sum(len(x[1]) for x in cur['parts'])
        split = False
        if gap >= gap_threshold:
            split = True
            desc = gap_notes.get(int(cur['last_end']), '无口播停顿，画面与配乐推进')
            note = f'【{mmss(cur["last_end"])}–{mmss(it["start"])} 无口播：{desc}】'
            pending_notes.append((len(groups), note, round(cur['last_end'], 2)))
        elif dur >= max_line_dur or chars >= max_line_chars:
            split = True
        if split:
            groups.append(cur)
            cur = {'start': it['start'], 'last_end': it['end'], 'parts': [(it['start'], it['text'])]}
        else:
            cur['parts'].append((it['start'], it['text']))
            cur['last_end'] = it['end']
    if cur is not None:
        groups.append(cur)

    timeline = []
    note_map = {}
    for gi, note, st in pending_notes:
        note_map.setdefault(gi, []).append({'type': 'note', 'start': st, 'text': note})
    for gi, g in enumerate(groups):
        timeline.extend(note_map.get(gi, []))
        buf = ''
        for idx, (st, txt) in enumerate(g['parts']):
            if idx == 0:
                buf += txt
            else:
                if round(st, 2) in sep_override:
                    sep = sep_override[round(st, 2)]
                elif buf.rstrip().endswith(('，', '。', '！', '？', '：', '；', '、', '—')):
                    sep = ''
                else:
                    sep = '，'
                left, right = buf.rstrip(), txt.lstrip()
                if sep == '' and left and right and left[-1].isascii() and left[-1].isalnum() and right[0].isascii() and right[0].isalnum():
                    sep = ' '
                buf = left + sep + right
        buf = buf.strip()
        buf = re.sub(r'[，,]{2,}', '，', buf)
        buf = re.sub(r'([。！？])，', r'\1', buf)
        # 注意：不做中英文之间强制插空格，避免拆散被断开的英文单词；如需空格请在 by_time 精确修正
        buf = re.sub(r' {2,}', ' ', buf)
        if not buf.endswith(('。', '！', '？', '】')):
            buf += '。'
        pf = prefix_by_time.get(round(g['start'], 2))
        if pf:
            buf = pf + buf
        timeline.append({'type': 'text', 'start': g['start'], 'mmss': mmss(g['start']), 'text': buf})

    src_chars = sum(len(re.sub(r'[^0-9A-Za-z\u4e00-\u9fff]', '', s['subtitle_text'])) for s in subs)
    body_only = ''.join(x['text'] for x in timeline if x['type'] == 'text')
    dst_chars = len(re.sub(r'[^0-9A-Za-z\u4e00-\u9fff]', '', body_only))
    ratio = dst_chars / src_chars if src_chars else 1.0
    conservation_ok = 0.90 <= ratio <= 1.12

    (wdir / 'transcript_timeline.json').write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding='utf-8')
    (wdir / 'transcript_body.txt').write_text(body_only, encoding='utf-8')
    filler_candidates = ['这个', '那', '啊', '呢', '吧', '嘛', '好', '就是', '然后', '其实', '真的', '我们', '大家', '细节', '案例']
    freq = {w: body_only.count(w) for w in filler_candidates}
    stats = {'segments': len(subs), 'merged_lines': len(groups), 'notes': len(pending_notes),
             'applied_fixes': applied, 'src_chars': src_chars, 'dst_chars': dst_chars,
             'ratio': round(ratio, 4), 'conservation_ok': conservation_ok, 'filler_freq': freq}
    (wdir / 'transcript_stats.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    if not conservation_ok:
        raise RuntimeError(f'逐字稿字符数偏离过大（源 {src_chars} vs 合并后 {dst_chars}），请检查修正规则是否误删片段！')


def main():
    ap = argparse.ArgumentParser(description='Douyin video sound & visual analysis preprocessing.')
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('probe')
    p.add_argument('--video', required=True)
    p.add_argument('--work-dir', required=True)
    p.add_argument('--silence-db', type=float, default=-38.0)
    p.add_argument('--silence-dur', type=float, default=0.6)
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser('sheets')
    p.add_argument('--video', required=True)
    p.add_argument('--work-dir', required=True)
    p.add_argument('--step', type=float, default=6.0)
    p.add_argument('--start-offset', type=float, default=0.0)
    p.add_argument('--cols', type=int, default=3)
    p.add_argument('--rows', type=int, default=4)
    p.add_argument('--cell-w', type=int, default=640)
    p.add_argument('--cell-h', type=int, default=360)
    p.set_defaults(func=cmd_sheets)

    p = sub.add_parser('subs')
    p.add_argument('--video', required=True)
    p.add_argument('--work-dir', required=True)
    p.add_argument('--times', default='')
    p.add_argument('--times-file', default=None)
    p.add_argument('--crop', default='0.18,0.915,0.82,0.972', help='x1,y1,x2,y2 底部硬字幕区域比例')
    p.add_argument('--max-per-image', type=int, default=12)
    p.add_argument('--target-w', type=int, default=1300)
    p.set_defaults(func=cmd_subs)

    p = sub.add_parser('asr')
    p.add_argument('--work-dir', required=True)
    p.add_argument('--asr-json', default=None, help='直接归一化已有的 MediaKit ASR 结果 JSON，不发起网络请求')
    p.add_argument('--language', default=None, help='中英混读默认不指定；纯外语口播可显式传参')
    p.add_argument('--poll-rounds', type=int, default=5)
    p.set_defaults(func=cmd_asr)

    p = sub.add_parser('merge')
    p.add_argument('--work-dir', required=True)
    p.add_argument('--fixes', default=None, help='校对修正 JSON（by_time/by_substr/sep_override/pronoun_rules/prefix_by_time/gap_notes）')
    p.add_argument('--gap-threshold', type=float, default=5.0)
    p.set_defaults(func=cmd_merge)

    args = ap.parse_args()
    args.func(args)


if __name__ == '__main__':
    main()
