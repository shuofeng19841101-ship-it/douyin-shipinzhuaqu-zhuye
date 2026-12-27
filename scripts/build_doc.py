#!/usr/bin/env python3
"""按导读 / 动画分镜 / 语音风格 / 逐字稿四段版式生成拆解 Word。"""
import argparse, difflib, json, os, re, sys
from pathlib import Path
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import WATERMARK


def main(v, out, author):
    v, out = Path(v), Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = json.load(open(v / 'meta.json', encoding='utf-8'))
    voice = json.load(open(v / 'voice.json', encoding='utf-8'))
    dur = voice['duration']
    def tc(t): return '%02d:%02d' % divmod(int(t), 60)
    mm, ss = divmod(int(round(dur)), 60)

    d = Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2.15)
    s.top_margin = s.bottom_margin = Cm(2.25)
    blue, teal, rust = '163355', '00756F', 'AC492D'

    def line(t, size=11, color=blue, b=False, gap=7, p=None):
        if p is None: p = d.add_paragraph()
        f = p.paragraph_format
        f.space_after = Pt(gap); f.line_spacing = Pt(size * 1.55)
        r = p.add_run(t)
        r.font.size = Pt(size); r.bold = b; r.font.color.rgb = RGBColor.from_string(color)
        r.font.name = 'Calibri'
        r._element.rPr.rFonts.set(qn('w:eastAsia'), 'Microsoft YaHei')
        return p

    line('讲课研究     /     ' + author + '     ' + ' ' * 12 + f'{meta["short"]}      •      {mm:02d}′{ss:02d}″',
         9, teal, True, p=s.header.paragraphs[0])
    p = line('声画拆解版      /      逐字稿 · 动画分镜 · 语音风格                                  ',
             9, teal, p=s.footer.paragraphs[0])
    e = OxmlElement('w:fldSimple'); e.set(qn('w:instr'), 'PAGE'); p._p.append(e)

    def page(n, title, sub):
        if n != 1: d.add_page_break()
        line('%02d     /     ' % n + sub, 11, teal, True)
        line(title, 21, blue, True, 13)

    def h(t): line(t, 13, teal, True, 4)
    def block(a, b): h(a); line(b, gap=11)

    def table(rows, widths):
        t = d.add_table(rows=0, cols=len(widths)); t.autofit = False
        for c, w in zip(t.columns, widths): c.width = Cm(w)
        for i, row in enumerate(rows):
            cells = t.add_row().cells
            for j, (c, val) in enumerate(zip(cells, row)):
                c.width = Cm(widths[j])
                shd = OxmlElement('w:shd')
                shd.set(qn('w:fill'), blue if not i else ('E7F4F2' if i % 2 else 'F2F5F8'))
                c._tc.get_or_add_tcPr().append(shd)
                p = line(val, 10, 'FFFFFF' if not i else (teal if not j else blue),
                         not i or not j, 5, c.paragraphs[0])
                p.paragraph_format.space_before = Pt(5)
        line('', 4, gap=3)

    def still(t): return str(v / 'shots' / f'{t:04d}.jpg')

    def strip(times):
        p = d.add_paragraph(); p.paragraph_format.space_after = Pt(0)
        for i, t in enumerate(times):
            if i: p.add_run('  ').font.size = Pt(6)
            p.add_run().add_picture(still(t), width=Cm(5.25))
        q = line('      ' + ('                     '.join(tc(t) + '    ↓' for t in times)), 9, teal, True, 3)
        q.clear()
        for pos in [2.65, 8.15, 13.65]:
            q.paragraph_format.tab_stops.add_tab_stop(Cm(pos), WD_TAB_ALIGNMENT.CENTER)
        line('\t' + '\t'.join(map(tc, times)), 9, teal, True, 3, p=q)

    def story(label, times, body):
        line(label, 11, teal, True, 3)
        strip(times)
        line(body, 10, blue, False, 9)

    # 导读
    page(1, meta['intro_title'], f'{author}  /  {meta["short"]}')
    strip(meta['intro_stills'])
    line('《' + meta['title'] + '》', 12, teal, True)
    line(meta['intro_lead'], 11)
    table(meta['intro_table'], [3.1, 5.7, 7.9])
    h('怎么读这份文档')
    line(meta['howto'], 10, rust)
    line('来源    ' + meta['source'], 10, teal)

    # 动画分镜
    n = 2
    for spage in meta['story_pages']:
        page(n, spage['page_title'], spage['sub'])
        for label, times, body in spage['stories']:
            story(label, times, body)
        n += 1

    # 语音风格
    page(n, '声音里的标点，落在画面切换处', '语音风格  /  原片抽样')
    cpm = round(voice['total_chars'] / (dur / 60))
    f0, f10, f90 = voice['f0_p50'], voice['f0_p10'], voice['f0_p90']
    block('整体语速与声线',
          f'全片 {mm} 分 {ss:02d} 秒，识别语音约 {voice["total_chars"]} 个计字单位，折合每分钟约 {cpm} 字；'
          f'中位音量约 {voice["db_p50"]} dBFS，基频中位数约 {f0} Hz（10–90 分位 {f10}–{f90} Hz）。'
          + meta['voice_overall'])
    for a, b in meta['voice_blocks']:
        block(a, b)
    h('一分钟口播密度抽样')
    labels = meta['voice_minute_labels']
    rows = [['原片时间', '识别计字单位', '对应的画面任务']]
    for m in range(min(len(labels), len(voice['minute']))):
        r = voice['minute'][m]
        rows.append([f'{m:02d}:00–{m+1:02d}:00', str(r['chars']), labels[m]])
    table(rows, [3.8, 3.4, 9.5])
    line(meta.get('voice_note',
        '计字按汉字逐字、连续英文或数字按一项统计；低电平指 40 毫秒窗口均方根低于 −36 dBFS，基频由自相关估算。'
        '音轨含背景音乐与音效，基频与停顿不能等同于人声换气或真实情绪，仅作节奏参考。'), 9, rust)

    # 逐字稿
    n += 1
    SUBS = v / 'subs_ocr.json'
    extra = meta.get('transcript_extra', [])
    FIX = sorted([(a, b) for a, b in meta.get('transcript_fix', []) if a], key=lambda x: -len(x[0]))
    if SUBS.is_file():
        raw = json.load(open(SUBS, encoding='utf-8'))
        def norm(z):
            z = WATERMARK.sub('', z)
            z = re.sub(r'32571643812', '', z).replace('：', '').replace('  ', ' ').strip()
            for a, b in FIX: z = z.replace(a, b)
            return z.strip(' .。·-│|')
        merged = []
        for t, txt in raw:
            z = norm(txt)
            if len(z) < 2: continue
            if re.search(r'营号|抖音号|科音号|料音号|抖[普管警]号', z): continue
            if z.strip() in ('抖音', '抖音号'): continue
            if len(z) > 12 and sum(c.isdigit() for c in z) / len(z) > 0.42: continue
            if merged and difflib.SequenceMatcher(None, merged[-1][1], z).ratio() > 0.72:
                if len(z) > len(merged[-1][1]): merged[-1] = [merged[-1][0], z]
                continue
            merged.append([t, z])
        data = [(t, t + 2, z) for t, z in merged if t < dur]
        src_note = '逐字稿  /  原片内嵌字幕识别整理'
    else:
        arr = json.load(open(v / 'asr.json', encoding='utf-8'))
        data = [(o['start'], o['end'], o['text']) for o in arr if o['text']]
        src_note = '逐字稿  /  机器转写 · 抽样校对'
    for t, z in extra: data.append((t, t + 2, z))
    data.sort(key=lambda r: r[0])

    pages, lines, height = [], [], 0
    for a, b, z in data:
        w = sum(1 if ord(c) > 127 else 0.58 for c in z)
        cost = (int(w / 38) + 1) * 16 + 10
        if height + cost > (496 if not pages else 557):
            pages.append(lines); lines = []; height = 0
        lines.append((a, b, z)); height += cost
    if lines: pages.append(lines)

    for i, g in enumerate(pages):
        page(n + i, tc(g[0][0]) + '   –   ' + tc(min(g[-1][1], dur)), src_note)
        if not i: line(meta['transcript_intro'], 9, rust)
        for a, b, z in g:
            p = line(tc(a) + '    ', 10, teal, True, 5)
            line(z, 10, blue, False, 5, p=p)
            p.paragraph_format.left_indent = Cm(1.45)
            p.paragraph_format.first_line_indent = Cm(-1.45)

    d.save(out)
    print('SAVED', out, 'pages', n + len(pages) - 1, 'segments', len(data), 'source', src_note, flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--work-dir', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--author', default='')
    a = ap.parse_args()
    main(a.work_dir, a.out, a.author or Path(a.out).parent.parent.name)
