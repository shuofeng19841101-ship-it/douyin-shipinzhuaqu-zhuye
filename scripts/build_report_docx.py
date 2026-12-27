#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成拆解 Word 并按目标根目录现有子文件夹自动归集视频和文档。

用法：
  1) 先生成三联分镜图供 Agent 逐张 Read 目视核对：
       python build_report_docx.py --spec spec.json --strips-only
  2) Agent 核对/修正 spec 中画面描述后，正式生成 Word 并归集：
       python build_report_docx.py --spec spec.json
"""
import argparse
import json
import os
import re
import shutil
from pathlib import Path

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls


def clean_name(s, max_len=40):
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', ' ', str(s or ''))
    s = re.sub(r'\s+', ' ', s).strip(' .-_')
    return s[:max_len].strip(' .-_') or '作品'


def find_target_subdir(root_dir, kind):
    root = Path(root_dir).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    subs = [p for p in root.iterdir() if p.is_dir()]
    if kind == 'video':
        named = [p for p in subs if '视频' in p.name]
        ext = '*.mp4'
        fallback = '视频'
    else:
        named = [p for p in subs if '逐字稿' in p.name] or [p for p in subs if ('文案' in p.name or '报告' in p.name)]
        ext = '*.docx'
        fallback = '逐字稿'
    if named:
        return named[0]
    scored = sorted(subs, key=lambda p: len(list(p.glob(ext))), reverse=True)
    if scored and list(scored[0].glob(ext)):
        return scored[0]
    target = root / fallback
    target.mkdir(exist_ok=True)
    return target


def ensure_ascii_video(video_path, work_dir):
    video_path = Path(video_path).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt' and not str(video_path).isascii():
        alias = work_dir / '_video_ascii.mp4'
        if not alias.exists():
            try:
                os.link(video_path, alias)
            except OSError:
                shutil.copy2(str(video_path), str(alias))
        return alias
    return video_path


def mmss(t):
    m, s = divmod(int(round(float(t))), 60)
    return f'{m:02d}:{s:02d}'


def make_strips(spec, work_dir):
    import cv2
    from PIL import Image, ImageDraw, ImageFont
    vp = ensure_ascii_video(spec['video_source'], work_dir)
    cap = cv2.VideoCapture(str(vp))
    out_dir = work_dir / 'strips'
    out_dir.mkdir(parents=True, exist_ok=True)
    w0 = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or 1920
    h0 = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or 1080
    fw = 624
    fh = max(16, int(round(fw * h0 / w0)))

    font_paths = [
        r'C:\Windows\Fonts\arialbd.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
    ]
    font = ImageFont.load_default()
    for fp in font_paths:
        if Path(fp).exists():
            font = ImageFont.truetype(fp, 24)
            break

    paths = []
    n = 0
    for sec in spec['story_sections']:
        for g in sec['groups']:
            n += 1
            num = int(g.get('num', n))
            g['num'] = num
            out_p = out_dir / f'strip_{num:02d}.jpg'
            times = g.get('times') or []
            if times and (not out_p.exists() or g.get('regenerate', False)):
                bar_h, gap = 46, 12
                canvas = Image.new('RGB', (fw * 3 + gap * 2, bar_h + fh), (24, 20, 36))
                d = ImageDraw.Draw(canvas)
                for i, t in enumerate(times[:3]):
                    cap.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
                    ok, fr = cap.read()
                    if not ok:
                        continue
                    rgb = cv2.cvtColor(fr, cv2.COLOR_BGR2RGB)
                    im = Image.fromarray(rgb).resize((fw, fh))
                    x = i * (fw + gap)
                    canvas.paste(im, (x, bar_h))
                    # 荧光绿时间方块标记
                    d.rectangle([x + 8, 12, x + 24, 32], fill=(206, 255, 0))
                    d.text((x + 34, 9), mmss(t), fill=(235, 240, 245), font=font)
                canvas.save(str(out_p), quality=92)
            paths.append(str(out_p))
    cap.release()
    return paths


def clean_rfonts(rPr, ea):
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    for attr in ('w:asciiTheme', 'w:hAnsiTheme', 'w:eastAsiaTheme', 'w:cstheme'):
        if qn(attr) in rFonts.attrib:
            del rFonts.attrib[qn(attr)]
    rFonts.set(qn('w:ascii'), ea)
    rFonts.set(qn('w:hAnsi'), ea)
    rFonts.set(qn('w:eastAsia'), ea)


def set_style_font(st, ea, size_pt, bold=False, color='000000'):
    st.font.name = ea
    st.font.size = Pt(size_pt)
    st.font.bold = bold
    st.font.italic = False
    st.font.color.rgb = RGBColor.from_string(color)
    rPr = st._element.get_or_add_rPr()
    clean_rfonts(rPr, ea)
    c = rPr.find(qn('w:color'))
    if c is not None:
        for a in ('w:themeColor', 'w:themeShade', 'w:themeTint'):
            if qn(a) in c.attrib:
                del c.attrib[qn(a)]
        c.set(qn('w:val'), color)


def set_run_font(run, ea, size_pt, bold=False, color='000000'):
    run.font.name = ea
    run.font.size = Pt(size_pt)
    run.font.bold = bold
    run.font.italic = False
    run.font.color.rgb = RGBColor.from_string(color)
    clean_rfonts(run._element.get_or_add_rPr(), ea)


def strip_pborder(st):
    pPr = st.element.get_or_add_pPr()
    pBdr = pPr.find(qn('w:pBdr'))
    if pBdr is not None:
        pPr.remove(pBdr)


def build_docx(spec, work_dir, video_dest, docx_dest):
    doc = Document()

    def setup_section(sec):
        sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
        sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Cm(2.5)
        sec.header_distance = Cm(1.5)
        sec.footer_distance = Cm(1.5)

    setup_section(doc.sections[0])
    st_title = doc.styles['Title']
    set_style_font(st_title, '黑体', 18, bold=False)
    strip_pborder(st_title)
    st_title.paragraph_format.first_line_indent = Pt(0)
    st_title.paragraph_format.space_before = Pt(8)
    st_title.paragraph_format.space_after = Pt(12)
    st_title.paragraph_format.line_spacing = 1.25
    st_title.paragraph_format.keep_with_next = True

    for name, sz, b in [('Heading 1', 16, False), ('Heading 2', 14, False), ('Heading 3', 12, True)]:
        st = doc.styles[name]
        set_style_font(st, '黑体', sz, bold=b)
        strip_pborder(st)
        pf = st.paragraph_format
        pf.first_line_indent = Pt(0)
        pf.space_before = Pt(14 if name == 'Heading 1' else (12 if name == 'Heading 2' else 10))
        pf.space_after = Pt(8 if name == 'Heading 1' else 6)
        pf.line_spacing = 1.2
        pf.keep_with_next = pf.keep_together = True

    st_normal = doc.styles['Normal']
    set_style_font(st_normal, '宋体', 12)
    st_normal.paragraph_format.line_spacing = 1.5
    st_normal.paragraph_format.first_line_indent = Pt(24)
    st_normal.paragraph_format.space_before = st_normal.paragraph_format.space_after = Pt(0)
    st_normal.paragraph_format.widow_control = True

    st_cap = doc.styles['Caption']
    set_style_font(st_cap, '宋体', 10.5, color='333333')
    strip_pborder(st_cap)
    st_cap.paragraph_format.first_line_indent = Pt(0)
    st_cap.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    st_cap.paragraph_format.space_before = Pt(4)
    st_cap.paragraph_format.space_after = Pt(8)
    st_cap.paragraph_format.line_spacing = 1.0
    st_cap.paragraph_format.keep_with_next = True

    def add_label(text, keep=True, color='595959', space_before=0, space_after=6):
        p = doc.add_paragraph(style='Normal')
        pf = p.paragraph_format
        pf.first_line_indent = Pt(0); pf.line_spacing = 1.2
        pf.space_before = Pt(space_before); pf.space_after = Pt(space_after)
        pf.keep_with_next = keep
        set_run_font(p.add_run(text), '黑体', 10.5, color=color)
        return p

    def add_subtitle(text):
        p = doc.add_paragraph(style='Normal')
        pf = p.paragraph_format
        pf.first_line_indent = Pt(0); pf.line_spacing = 1.4; pf.space_after = Pt(10)
        pf.keep_with_next = True
        set_run_font(p.add_run(text), '楷体', 12, color='333333')

    def add_body(text_or_pair, keep_with_next=False, space_after=4):
        p = doc.add_paragraph(style='Normal')
        pf = p.paragraph_format
        pf.space_after = Pt(space_after)
        pf.keep_together = True
        pf.keep_with_next = keep_with_next
        if isinstance(text_or_pair, (tuple, list)) and len(text_or_pair) == 2:
            set_run_font(p.add_run(str(text_or_pair[0])), '黑体', 12)
            set_run_font(p.add_run(str(text_or_pair[1])), '宋体', 12)
        else:
            set_run_font(p.add_run(str(text_or_pair)), '宋体', 12)
        return p

    def add_h1(text, page_break=False):
        p = doc.add_paragraph(text, style='Heading 1')
        p.paragraph_format.page_break_before = page_break
        for r in p.runs:
            set_run_font(r, '黑体', 16)
        return p

    def add_h2(text):
        p = doc.add_paragraph(text, style='Heading 2')
        for r in p.runs:
            set_run_font(r, '黑体', 14)
        return p

    def add_h3(text):
        p = doc.add_paragraph(text, style='Heading 3')
        for r in p.runs:
            set_run_font(r, '黑体', 12, bold=True)
        return p

    def add_table(headers, rows, widths_cm):
        total_twips = int(round(sum(widths_cm) * 567))
        tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False
        tblPr = tbl._tbl.tblPr
        tblW = tblPr.find(qn('w:tblW'))
        if tblW is None:
            tblW = OxmlElement('w:tblW'); tblPr.append(tblW)
        tblW.set(qn('w:w'), str(total_twips)); tblW.set(qn('w:type'), 'dxa')
        old_layout = tblPr.find(qn('w:tblLayout'))
        if old_layout is not None:
            tblPr.remove(old_layout)
        layout = OxmlElement('w:tblLayout'); layout.set(qn('w:type'), 'fixed')
        tblPr.insert_element_before(layout, 'w:tblCellMar', 'w:tblLook')
        old_borders = tblPr.find(qn('w:tblBorders'))
        if old_borders is not None:
            tblPr.remove(old_borders)
        borders = parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            '<w:top w:val="single" w:sz="8" w:space="0" w:color="333333"/>'
            '<w:left w:val="none"/>'
            '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="333333"/>'
            '<w:right w:val="none"/>'
            '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
            '<w:insideV w:val="none"/>'
            '</w:tblBorders>'
        )
        tblPr.insert_element_before(borders, 'w:shd', 'w:tblLayout', 'w:tblCellMar', 'w:tblLook')
        for gc, wcm in zip(tbl._tbl.tblGrid.findall(qn('w:gridCol')), widths_cm):
            gc.set(qn('w:w'), str(int(round(wcm * 567))))

        for r_idx, row_data in enumerate([headers] + list(rows)):
            row = tbl.rows[r_idx]
            trPr = row._tr.get_or_add_trPr()
            trPr.append(OxmlElement('w:cantSplit'))
            if r_idx == 0:
                trPr.append(OxmlElement('w:tblHeader'))
            for c_idx, val in enumerate(row_data):
                cell = row.cells[c_idx]
                cell.width = Cm(widths_cm[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                tcPr = cell._tc.get_or_add_tcPr()
                tcW = tcPr.find(qn('w:tcW'))
                if tcW is not None:
                    tcW.set(qn('w:w'), str(int(round(widths_cm[c_idx] * 567))))
                    tcW.set(qn('w:type'), 'dxa')
                tcPr.insert_element_before(parse_xml(
                    f'<w:tcMar {nsdecls("w")}>'
                    '<w:top w:w="70" w:type="dxa"/><w:left w:w="95" w:type="dxa"/>'
                    '<w:bottom w:w="70" w:type="dxa"/><w:right w:w="95" w:type="dxa"/>'
                    '</w:tcMar>'), 'w:textDirection', 'w:tcFitText', 'w:vAlign', 'w:hideMark')
                if r_idx == 0:
                    tcPr.insert_element_before(
                        parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="F2F2F2"/>'),
                        'w:noWrap', 'w:tcMar', 'w:textDirection', 'w:tcFitText', 'w:vAlign', 'w:hideMark')
                p = cell.paragraphs[0]
                pf = p.paragraph_format
                pf.first_line_indent = Pt(0); pf.left_indent = Pt(0)
                pf.space_before = Pt(0); pf.space_after = Pt(0); pf.line_spacing = 1.2
                pf.keep_with_next = (r_idx == 0)
                set_run_font(p.add_run(str(val)), '黑体' if r_idx == 0 else '宋体', 10.5)
        sp = doc.add_paragraph(style='Normal')
        sp.paragraph_format.first_line_indent = Pt(0)
        sp.paragraph_format.space_after = Pt(2)
        sp.paragraph_format.line_spacing = 1.0
        set_run_font(sp.add_run(''), '宋体', 4)
        return tbl

    def clear_part(hf):
        hf.is_linked_to_previous = False
        for p in hf.paragraphs:
            p.text = ''

    def append_field_run(p, fld_type):
        r = p.add_run()
        set_run_font(r, '宋体', 12)
        fc = OxmlElement('w:fldChar')
        fc.set(qn('w:fldCharType'), fld_type)
        if fld_type == 'begin':
            fc.set(qn('w:dirty'), 'true')
        r._r.append(fc)

    # 读取辅助统计
    probe = json.loads((work_dir / 'probe.json').read_text(encoding='utf-8')) if (work_dir / 'probe.json').exists() else {}
    metrics = json.loads((work_dir / 'audio_metrics.json').read_text(encoding='utf-8')) if (work_dir / 'audio_metrics.json').exists() else {}
    subs = json.loads((work_dir / 'subtitles_clean.json').read_text(encoding='utf-8')) if (work_dir / 'subtitles_clean.json').exists() else []
    timeline = json.loads((work_dir / 'transcript_timeline.json').read_text(encoding='utf-8')) if (work_dir / 'transcript_timeline.json').exists() else []
    tstats = json.loads((work_dir / 'transcript_stats.json').read_text(encoding='utf-8')) if (work_dir / 'transcript_stats.json').exists() else {}
    density_all = json.loads((work_dir / 'density_stats.json').read_text(encoding='utf-8')) if (work_dir / 'density_stats.json').exists() else []

    total_groups = sum(len(s['groups']) for s in spec['story_sections'])
    dur_s = probe.get('duration_sec') or 0
    dur_label = f"{int(dur_s // 60)} 分 {int(round(dur_s % 60)):02d} 秒" if dur_s else (spec.get('duration_label') or '')
    lufs = metrics.get('integrated_lufs')
    lra = metrics.get('loudness_range_lu')
    res_label = f"{probe.get('width')}×{probe.get('height')}" if probe.get('width') else ''

    # Cover
    sec0 = doc.sections[0]
    clear_part(sec0.header); clear_part(sec0.footer)
    add_label(spec.get('kicker') or f"01  /  {spec['author']}  /  作品声画拆解", space_before=2, space_after=10)
    p = doc.add_paragraph(style='Title')
    set_run_font(p.add_run(spec['title_main']), '黑体', 18)
    p.add_run().add_break()
    set_run_font(p.add_run(spec.get('title_sub') or '逐字稿与声画拆解'), '黑体', 18)
    add_subtitle(spec.get('subtitle_line') or
                 f"作者：{spec['author']}  |  原片 {dur_label}  |  {total_groups} 组分镜 · 语音风格 · 全片逐字稿")

    cover_rows = spec.get('cover_rows') or [
        ('原视频标题', spec.get('video_title_full') or spec['title_main']),
        ('原视频来源', spec.get('source_line') or spec.get('source_url', '')),
        ('本地视频位置', str(video_dest)),
        ('文档归集位置', str(docx_dest)),
        ('原片技术规格', f"时长 {dur_s:.2f} 秒（{dur_label}），{res_label}；综合响度 {lufs} LUFS，响度范围 {lra} LU"),
        ('拆解依据', f'全片抽帧目视审片 + {len(subs)} 段语音转写及硬字幕校对 + 多模态听音分析 + 全片音频指标实测'),
    ]
    add_table(['项目', '说明'], cover_rows, [3.4, 12.6])

    p = doc.add_paragraph(style='Normal')
    p.paragraph_format.first_line_indent = Pt(24); p.paragraph_format.space_after = Pt(8)
    set_run_font(p.add_run('核心结论：'), '黑体', 12)
    set_run_font(p.add_run(spec['takeaway']), '宋体', 12)

    add_label('怎么读这份文档', color='000000', space_before=4, space_after=4)
    for line in spec.get('how_to_read', []):
        p = doc.add_paragraph(style='Normal')
        pf = p.paragraph_format
        pf.left_indent = Pt(24); pf.first_line_indent = Pt(0); pf.line_spacing = 1.35; pf.space_after = Pt(2)
        set_run_font(p.add_run(line), '宋体', 11, color='222222')

    # TOC
    sec1 = doc.add_section(WD_SECTION.NEW_PAGE)
    setup_section(sec1)
    clear_part(sec1.header); clear_part(sec1.footer)
    p_toc_title = doc.add_paragraph(style='Normal')
    p_toc_title.paragraph_format.first_line_indent = Pt(0)
    p_toc_title.paragraph_format.space_before = Pt(4)
    p_toc_title.paragraph_format.space_after = Pt(14)
    set_run_font(p_toc_title.add_run('目  录'), '黑体', 16)
    p_toc = doc.add_paragraph(style='Normal')
    p_toc.paragraph_format.first_line_indent = Pt(0)
    p_toc.paragraph_format.line_spacing = 1.25
    append_field_run(p_toc, 'begin')
    r_instr = p_toc.add_run()
    set_run_font(r_instr, '宋体', 12)
    instr = OxmlElement('w:instrText'); instr.set(qn('xml:space'), 'preserve')
    instr.text = ' TOC \\o "1-2" \\h \\z \\u '
    r_instr._r.append(instr)
    append_field_run(p_toc, 'separate')
    set_run_font(p_toc.add_run('（目录将在打开文档时自动更新；若未刷新，请右键此处选择“更新域”。）'), '宋体', 10.5, color='595959')
    append_field_run(p_toc, 'end')
    settings_el = doc.settings.element
    upd = settings_el.find(qn('w:updateFields'))
    if upd is None:
        upd = OxmlElement('w:updateFields'); settings_el.append(upd)
    upd.set(qn('w:val'), 'true')

    # Body
    sec2 = doc.add_section(WD_SECTION.NEW_PAGE)
    setup_section(sec2)
    clear_part(sec2.header); clear_part(sec2.footer)
    fp = sec2.footer.paragraphs[0]
    fp.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fp.paragraph_format.first_line_indent = Pt(0)
    append_field_run(fp, 'begin')
    r_pi = fp.add_run()
    set_run_font(r_pi, '宋体', 10.5)
    pi = OxmlElement('w:instrText'); pi.set(qn('xml:space'), 'preserve'); pi.text = ' PAGE '
    r_pi._r.append(pi)
    append_field_run(fp, 'separate')
    set_run_font(fp.add_run('1'), '宋体', 10.5)
    append_field_run(fp, 'end')
    pgNumType = sec2._sectPr.find(qn('w:pgNumType'))
    if pgNumType is None:
        pgNumType = OxmlElement('w:pgNumType')
        sec2._sectPr.insert_element_before(pgNumType, 'w:cols', 'w:formProt', 'w:vAlign', 'w:titlePg', 'w:docGrid')
    pgNumType.set(qn('w:start'), '1')

    # Ch 1
    add_h1(spec.get('ch1_title') or '1  作品概览与全片结构')
    add_h2('1.1  整体叙事结构与声画分工方法论')
    for lead, rest in spec.get('overview_paras', []):
        add_body((lead, rest))
    if spec.get('chapter_rows'):
        add_h2('1.2  全片章节与分镜定位表')
        add_body(spec.get('chapter_intro') or f"原片全长 {dur_label}，下表给出各叙事段落的回看位置、表达任务与画面看点，并与第 2 章分镜对应。")
        add_table(['时间段', '段落任务', '画面与声画看点', '对应分镜'], spec['chapter_rows'], [2.4, 4.0, 7.4, 2.2])
    if spec.get('visual_rules'):
        add_h2(spec.get('visual_heading') or '1.3  视觉系统与标志性组件')
        for lead, rest in spec['visual_rules']:
            add_body((lead, rest))

    # Ch 2
    add_h1(spec.get('ch2_title') or f'2  动画分镜拆解（{total_groups} 组原片截帧）', page_break=True)
    add_body(spec.get('story_intro') or
             f'以下 {total_groups} 组分镜按叙事推进排序，每组选取 3 个关键时刻的原片高清截帧（保持原始比例，顶部色条标注精确时间码），并分别拆解画面与动效设计、以及它们在表达中的作用和可复用价值。')
    for sec in spec['story_sections']:
        add_h2(sec['heading'])
        for g in sec['groups']:
            num = int(g['num'])
            add_h3(g['title'])
            ts_label = ' / '.join(mmss(t) for t in (g.get('times') or [])[:3])
            add_label(f"原片时间点：{g.get('time_label') or ts_label}    |    分镜编号：{num:02d} / {total_groups}", space_after=2)
            p_img = doc.add_paragraph(style='Normal')
            pf = p_img.paragraph_format
            pf.first_line_indent = Pt(0); pf.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pf.space_before = Pt(0); pf.space_after = Pt(0)
            pf.keep_with_next = pf.keep_together = True
            p_img.add_run().add_picture(str(work_dir / 'strips' / f'strip_{num:02d}.jpg'), width=Cm(16.0))
            p_cap = doc.add_paragraph(f"图 {num}　{g['caption']}（原片截帧）", style='Caption')
            for r in p_cap.runs:
                set_run_font(r, '宋体', 10.5, color='333333')
            add_body(('画面与动效：', g['desc']), keep_with_next=True, space_after=4)
            add_body(('表达作用与复用：', g['value']), keep_with_next=False, space_after=10)

    # Ch 3
    add_h1(spec.get('ch3_title') or '3  语音风格拆解', page_break=True)
    for vs in spec['voice_sections']:
        add_h2(vs['heading'])
        for blk in vs.get('blocks', []):
            bt = blk['type']
            if bt == 'paras':
                for lead, rest in blk['items']:
                    add_body((lead, rest))
            elif bt == 'text':
                add_body(blk['text'])
            elif bt == 'note':
                p_m = doc.add_paragraph(style='Normal')
                pf = p_m.paragraph_format
                pf.first_line_indent = Pt(0); pf.space_before = Pt(6); pf.space_after = Pt(6); pf.keep_together = True
                set_run_font(p_m.add_run(blk['text']), '楷体', 11, color='333333')
            elif bt == 'table':
                add_table(blk['headers'], blk['rows'], blk['widths'])
            elif bt == 'auto_density_table':
                if density_all:
                    idxs = blk.get('sample_indices')
                    if not idxs:
                        step = max(1, len(density_all) // 14)
                        idxs = sorted(set(list(range(0, len(density_all), step)) + [0, len(density_all) - 1]))[:16]
                    rows = []
                    for idx in idxs:
                        if 0 <= idx < len(density_all):
                            d = density_all[idx]
                            u, p = d.get('units', 0), d.get('pauses_ge_05s', 0)
                            note = '密集输出，无 ≥0.5s 长停顿' if (p == 0 and u > 280) else ('展示与留白多，语速密度被摊低' if u < 175 else '讲解与展示交替')
                            rows.append([d['range'], str(d['zh']), str(d['en_tokens']), str(u), str(p), note])
                    add_table(['分钟区间', '汉字数', '英文/数字串词数', '语速单位数/分钟', '≥0.5s 停顿次数', '节奏特征'],
                              rows, [2.2, 1.4, 2.2, 2.6, 2.2, 5.4])
            elif bt == 'auto_gaps_table':
                min_gap = float(blk.get('min_gap', 7.0))
                notes = {int(k): v for k, v in (spec.get('gap_notes') or {}).items()}
                g_rows = []
                for i in range(1, len(subs)):
                    e0, s1 = float(subs[i - 1]['end_time']), float(subs[i]['start_time'])
                    if s1 - e0 >= min_gap:
                        g_rows.append((f'{mmss(e0)}–{mmss(s1)}', s1 - e0, notes.get(int(e0), '纯画面展示与配乐推进')))
                g_rows.sort(key=lambda x: -x[1])
                add_table(['无口播区间', '持续时长', '画面任务（此时音乐或作品内声音仍在继续）'],
                          [(a, f'{d:.2f} 秒', c) for a, d, c in g_rows[:int(blk.get('top_n', 8))]], [3.0, 2.4, 10.6])
            elif bt == 'auto_freq_table':
                freq = tstats.get('filler_freq') or {}
                notes_map = blk.get('notes') or {}
                top = sorted([(k, v) for k, v in freq.items() if v > 0], key=lambda kv: -kv[1])[:int(blk.get('top_n', 10))]
                add_table(['高频词 / 语气词', '出现次数', '在话术中的作用'],
                          [(f'“{w}”', str(cnt), notes_map.get(w, '口语衔接与情绪表达')) for w, cnt in top], [3.6, 2.4, 10.0])

    # Ch 4
    add_h1(spec.get('ch4_title') or '4  全片逐字稿（硬字幕校对版）', page_break=True)
    for intro in spec.get('transcript_intro', []):
        add_body(intro)
    trans_subs = sorted(spec.get('transcript_sections', []), key=lambda x: x['min_start'])
    cur_sec = -1
    for item in timeline:
        tsec = float(item.get('start', 0))
        while cur_sec + 1 < len(trans_subs) and tsec >= trans_subs[cur_sec + 1]['min_start']:
            cur_sec += 1
            add_h2(trans_subs[cur_sec]['heading'])
        if item['type'] == 'note':
            p = doc.add_paragraph(style='Normal')
            pf = p.paragraph_format
            pf.left_indent = Cm(1.6); pf.first_line_indent = Pt(0)
            pf.space_before = Pt(4); pf.space_after = Pt(4); pf.line_spacing = 1.3; pf.keep_together = True
            set_run_font(p.add_run(item['text']), '楷体', 10.5, color='595959')
        else:
            p = doc.add_paragraph(style='Normal')
            pf = p.paragraph_format
            pf.left_indent = Cm(1.6); pf.first_line_indent = Cm(-1.6)
            pf.tab_stops.add_tab_stop(Cm(1.6))
            pf.space_before = Pt(0); pf.space_after = Pt(3); pf.line_spacing = 1.35; pf.keep_together = True
            set_run_font(p.add_run(item['mmss'] + '\t'), '黑体', 10.5)
            set_run_font(p.add_run(item['text']), '宋体', 12)

    doc.save(str(docx_dest))


def main():
    import sys
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='Build breakdown docx and auto-organize into subfolders.')
    ap.add_argument('--spec', required=True, help='spec.json 路径')
    ap.add_argument('--strips-only', action='store_true', help='仅生成三联分镜图供目视核对，不写 Word、不归集文件')
    ap.add_argument('--regenerate-strips', action='store_true', help='强制按 spec 中 times 重新生成所有三联图')
    args = ap.parse_args()

    spec = json.loads(Path(args.spec).read_text(encoding='utf-8'))
    if args.regenerate_strips:
        for sec in spec['story_sections']:
            for g in sec['groups']:
                g['regenerate'] = True
    work_dir = Path(spec['work_dir']).expanduser().resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    strip_paths = make_strips(spec, work_dir)
    if args.strips_only:
        print(json.dumps({'strips_only': True, 'count': len(strip_paths), 'strips': strip_paths}, ensure_ascii=False, indent=2))
        return

    root_dir = Path(spec['root_dir']).expanduser().resolve()
    video_sub = find_target_subdir(root_dir, 'video')
    docx_sub = find_target_subdir(root_dir, 'docx')
    author = clean_name(spec['author'], 20)
    slug = clean_name(spec['slug'], 40)
    docx_slug = clean_name(spec.get('docx_slug') or slug, 40)
    file_tag = spec.get('file_tag', '')
    video_dest = video_sub / f'{author}_{slug}{file_tag}.mp4'
    docx_suffix = spec.get('docx_suffix', '逐字稿与声画拆解')
    docx_dest = docx_sub / f'{author}_{docx_slug}{docx_suffix}{file_tag}.docx'

    overwrite = bool(spec.get('overwrite_existing', False))
    src_video = Path(spec['video_source']).expanduser().resolve()
    if src_video != video_dest.resolve() and video_dest.exists():
        if video_dest.stat().st_size == src_video.stat().st_size:
            pass  # 同大小视为已复制过的同一视频，复用
        elif not overwrite:
            k = 1
            while (video_sub / f'{author}_{slug}{file_tag}_{k}.mp4').exists():
                k += 1
            video_dest = video_sub / f'{author}_{slug}{file_tag}_{k}.mp4'
            shutil.copy2(str(src_video), str(video_dest))
        else:
            shutil.copy2(str(src_video), str(video_dest))
    elif src_video != video_dest.resolve():
        shutil.copy2(str(src_video), str(video_dest))

    if docx_dest.exists() and not overwrite:
        raise FileExistsError(
            f'目标 Word 已存在（可能被用户打开）：{docx_dest}。请勿直接覆盖；'
            f'如确认要更新同一作品文档，请在 spec 中设 "overwrite_existing": true 或更换 slug，或换一个新的输出目录。')

    # Word skill 规范：写前先落 outline.md
    outline_lines = [f"# {spec['author']} - {spec['title_main']} 拆解文档大纲", '',
                     f'- 视频归集：`{video_dest}`', f'- 文档归集：`{docx_dest}`', '',
                     '- 封面：元信息表、核心结论、阅读指引', '- 目录：动态 TOC（打开自动更新）',
                     f"- {spec.get('ch1_title') or '1  作品概览与全片结构'}：叙事方法论 / 章节表 / 视觉规律"]
    for s in spec['story_sections']:
        outline_lines.append(f"  - 分镜小节：{s['heading']}（{len(s['groups'])} 组）")
    outline_lines.append(f"- {spec.get('ch3_title') or '3  语音风格拆解'}")
    for s in spec['voice_sections']:
        outline_lines.append(f"  - {s['heading']}")
    outline_lines.append(f"- {spec.get('ch4_title') or '4  全片逐字稿（硬字幕校对版）'}")
    for s in spec.get('transcript_sections', []):
        outline_lines.append(f"  - {s['heading']}")
    outline_path = work_dir / 'outline.md'
    outline_path.write_text('\n'.join(outline_lines), encoding='utf-8')

    build_docx(spec, work_dir, video_dest, docx_dest)
    print(json.dumps({
        'docx_path': str(docx_dest),
        'video_path': str(video_dest),
        'outline_path': str(outline_path),
        'video_subdir': str(video_sub),
        'docx_subdir': str(docx_sub),
        'docx_bytes': docx_dest.stat().st_size,
    }, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
