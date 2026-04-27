import os
import base64
from io import BytesIO
from flask import Flask, render_template, request, send_file
from reportlab.lib.pagesizes import A4, landscape as RL_LANDSCAPE
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle, Paragraph
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.utils import ImageReader

# Company logo path (used in PDF header)
LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'project_files', 'logo.png')

app = Flask(__name__)

W_P, H_P = A4
W_L, H_L = RL_LANDSCAPE(A4)
# Portrait margins
ML = 20*mm; MR = 20*mm
MT   = 32*mm   # portrait top margin
MB   = 14*mm   # portrait bottom margin
# Landscape margins — smaller to maximise content area
ML_L = 8*mm; MR_L = 8*mm
MT_L = 25*mm   # landscape top margin (tighter = taller content)
MB_L = 10*mm   # landscape bottom margin
CW_P = W_P - ML - MR
CW_L = W_L - ML_L - MR_L   # landscape content width uses smaller margins

PURPLE   = colors.HexColor('#7030A0')
ORANGE   = colors.HexColor('#C55A11')
SKY_BLUE = colors.HexColor('#5B9BD5')   # sky blue for headings
BLUE_B   = colors.HexColor('#4472C4')
BLUE_L   = colors.HexColor('#BDD7EE')
AB_BLUE  = colors.HexColor('#9DC3E6')   # As-Built column colour
BLACK    = colors.black
WHITE    = colors.white


LIGHT_SKY  = colors.HexColor('#87BEEA')   # lighter sky blue for tables
SEC_BLUE   = colors.HexColor('#2E75B6')   # section heading blue (kept for tables only)


def _dims(ls=False):
    if ls:
        return (W_L, H_L, CW_L)
    return (W_P, H_P, CW_P)

def _ml(ls=False):
    """Return left margin for portrait or landscape."""
    return ML_L if ls else ML

def _mr(ls=False):
    """Return right margin for portrait or landscape."""
    return MR_L if ls else MR


def _ps(size=10, bold=False, col=BLACK, align=TA_LEFT):
    return ParagraphStyle('_', fontName='Helvetica-Bold' if bold else 'Helvetica',
                          fontSize=size, leading=size+2, textColor=col, alignment=align)


# HEADER
def _header(c, ls=False, H_override=None):
    W, H, CW = _dims(ls)
    ml = _ml(ls); mr = _mr(ls)
    if H_override: H = H_override
    
    # This is the bottom line for the purple "SIMBA"
    base_y = H - 7*mm 

    # --- LEFT SIDE: SIMBA ---
    # Purple SIMBA (Large font)
    c.setFillColor(colors.HexColor('#702082')) 
    c.setFont('Helvetica-Bold', 14)
    c.drawString(ml, base_y, 'SIMBA')
    
    simba_w = c.stringWidth('SIMBA', 'Helvetica-Bold', 14)
    text_x = ml + simba_w + 2*mm

    # MOVE UPWARD: We add 1.2mm to the y-coordinate for the smaller black text
    # This makes the TOP of the black text level with the TOP of the purple text
    black_y = base_y + 1.2*mm

    # SIMBA Telecom Pte Ltd
    c.setFillColor(BLACK)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(text_x, black_y, 'SIMBA Telecom Pte Ltd')

    # Address lines: Tighter 2.8mm spacing to keep them "up"
    c.setFont('Helvetica', 6.5)
    c.drawString(text_x, black_y - 2.8*mm, '1 Kaki Bukit View, Techview #02-10')
    c.drawString(text_x, black_y - 5.6*mm, 'Singapore 415941')

    # --- RIGHT SIDE: DYNAMIC COMMUNICATION (logo + text) ---
    NAVY = colors.HexColor('#1a1466')

    # Logo: square, sized to span the full 3-line text block height (~10mm)
    logo_h = 9 * mm
    logo_w = logo_h  # square logo

    # Text block starts right of the logo with a small gap
    logo_gap = 2 * mm
    # Total block width = logo + gap + text; anchor at right margin
    text_block_w = 50 * mm
    block_right  = W - mr
    text_x       = block_right - text_block_w
    logo_x       = text_x - logo_gap - logo_w

    # Vertically centre logo against the 3-line text block
    # text runs from black_y (top line) down to black_y - 5.6mm (bottom address)
    block_top    = black_y + 2 * mm   # a little above the first text line
    logo_y       = block_top - logo_h + 1*mm  # ReportLab y = bottom-left corner

    if os.path.exists(LOGO_PATH):
        c.drawImage(LOGO_PATH, logo_x, logo_y, width=logo_w, height=logo_h,
                    preserveAspectRatio=True, mask='auto')

    # Company name in navy bold
    c.setFillColor(NAVY)
    c.setFont('Helvetica-Bold', 8.5)
    c.drawString(text_x, black_y, 'Dynamic Communication Pte. Ltd.')

    # Address lines in navy regular
    c.setFont('Helvetica', 6.5)
    c.drawString(text_x, black_y - 2.8*mm, '51 Bukit Batok Crescent #06-02')
    c.drawString(text_x, black_y - 5.6*mm, 'Singapore 658077')


def _pg(c, n, tot, ls=False):
    W, H, CW = _dims(ls)
    mb = MB_L if ls else MB
    mr = _mr(ls)
    c.setFont('Helvetica', 10); c.setFillColor(BLACK)
    c.drawRightString(W - mr, mb - 3*mm, f'Page {n} of {tot}')


def _box_label(c, text, ls=False):
    W, H, CW = _dims(ls)
    mb = MB_L if ls else MB
    ml = _ml(ls)
    by = mb + 2*mm
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.8)
    c.rect(ml, by, CW, 9*mm, fill=1, stroke=1)
    c.setFont('Helvetica-Bold', 11); c.setFillColor(BLACK)
    c.drawCentredString(ml + CW/2, by + 2.5*mm, text)


def _place_table(c, tbl, x, y, avail_w=None):
    w = avail_w or CW_P
    tbl.wrapOn(c, w, 2000); h = tbl._height; tbl.drawOn(c, x, y - h); return h


def _underline_heading(c, text, x, y, size=13, col=BLACK):
    c.setFont('Helvetica-Bold', size); c.setFillColor(col)
    c.drawString(x, y, text)
    w = c.stringWidth(text, 'Helvetica-Bold', size)
    c.setStrokeColor(col); c.setLineWidth(0.6)
    c.line(x, y - 1.5*mm, x + w, y - 1.5*mm)
    c.setFillColor(BLACK); c.setStrokeColor(BLACK)


def _photo_box(c, b64, x, y, w, h, default_text='[ Image ]'):
    c.setStrokeColor(BLUE_B); c.setFillColor(WHITE); c.setLineWidth(1.2)
    c.rect(x, y, w, h, fill=1, stroke=1)
    if b64:
        try:
            raw = b64.split(',')[1] if ',' in b64 else b64
            ir  = ImageReader(BytesIO(base64.b64decode(raw)))
            # Preserve aspect ratio — no stretching, centred inside box
            c.drawImage(ir, x+1, y+1, width=w-2, height=h-2,
                        preserveAspectRatio=True, mask='auto', anchor='c')
        except Exception:
            pass
    else:
        c.setFont('Helvetica', 9); c.setFillColor(colors.HexColor('#888888'))
        words = default_text.split(); lines = []; line = ''
        for word in words:
            test = (line + ' ' + word).strip()
            if c.stringWidth(test, 'Helvetica', 9) < w - 6*mm:
                line = test
            else:
                if line: lines.append(line)
                line = word
        if line: lines.append(line)
        total_h = len(lines) * 5*mm
        start_y = y + h/2 + total_h/2
        for i, ln in enumerate(lines):
            c.drawCentredString(x + w/2, start_y - i*5*mm, ln)
        c.setFillColor(BLACK)


def _divider_page(c, label, pg, tot):
    c.setPageSize(A4)
    _header(c)
    c.setFont('Helvetica-Bold', 22); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, H_P/2, label)
    _pg(c, pg, tot)


def _vert_label_strip(c, label, vy, vh, ls=False):
    """Draw a sky-blue vertical strip with text stacked character-by-character, auto-scaled to fit."""
    lm = _ml(ls)
    vx = lm + 2*mm
    vw = 9*mm

    c.setFillColor(BLUE_L); c.setStrokeColor(BLACK); c.setLineWidth(0.3)
    c.rect(vx, vy, vw, vh, fill=1, stroke=1)

    char_seq = []
    lines = label.split('\n')
    for idx, line in enumerate(lines):
        if idx > 0: char_seq.append('')
        for ch in line: char_seq.append(ch)

    if not char_seq: return

    FONT_SIZE  = 7.0
    CHAR_STEP  = 4.2*mm
    BLANK_STEP = 2.5*mm

    # Auto-scale: shrink step if text would overflow the strip height
    num_chars  = sum(1 for ch in char_seq if ch != '')
    num_blanks = sum(1 for ch in char_seq if ch == '')
    max_usable = vh * 0.90   # use 90% of strip height
    needed = num_chars * CHAR_STEP + num_blanks * BLANK_STEP
    if needed > max_usable and num_chars > 0:
        scale     = max_usable / needed
        CHAR_STEP  = CHAR_STEP  * scale
        BLANK_STEP = BLANK_STEP * scale
        FONT_SIZE  = max(5.0, FONT_SIZE * scale)

    total_h = num_chars * CHAR_STEP + num_blanks * BLANK_STEP
    cx  = vx + vw / 2
    cur_y = vy + vh/2 + total_h/2

    c.setFont('Helvetica-Bold', FONT_SIZE); c.setFillColor(BLACK)
    for ch in char_seq:
        if ch == '': cur_y -= BLANK_STEP
        else:
            cur_y -= CHAR_STEP
            c.drawCentredString(cx, cur_y, ch)


# PAGE 1 – COVER
def page1_cover(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm
    c.setFont('Helvetica-Bold', 28); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, d.get('cover_title','AS-BUILT')); y -= 10*mm
    c.setFont('Helvetica', 14)
    c.drawCentredString(W_P/2, y, d.get('cover_subtitle','OF SIMBA INBUILDING COVERAGE PROJECT')); y -= 10*mm

    ih = 95*mm; iy = y - ih
    _photo_box(c, d.get('cover_image',''), ML, iy, CW_P, ih)
    y = iy - 18*mm   # more space after image

    # Content below image: moved right (+8mm indent)
    lx = ML + 12*mm; cx = ML + 62*mm; vx = ML + 66*mm
    for label, key in [('eNodeB ID','enodeb_id'),('Site Code','site_code'),
                       ('Site Name','site_name'),('Site Address','site_address')]:
        c.setFont('Helvetica-Bold', 14); c.setFillColor(BLACK)
        c.drawString(lx, y, label); c.drawString(cx, y, ':')
        c.setFont('Helvetica-Bold', 13); c.drawString(vx, y, str(d.get(key,''))); y -= 10*mm

    for label, key in [('Revision','revision'),('Prepared By','prepared_by'),
                       ('Checked By','checked_by'),('Approved By','approved_by')]:
        c.setFont('Helvetica', 11); c.setFillColor(BLACK)
        c.drawString(lx, y, label); c.drawString(cx, y, ':')
        c.drawString(vx, y, str(d.get(key,''))); y -= 9*mm
    _pg(c, pg, tot)


# PAGE 2 – DOCUMENT CHANGE RECORD
def page2_change(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm
    # Heading flush left, only 8mm gap before table
    _underline_heading(c, 'DOCUMENT CHANGE RECORD', ML, y, 13); y -= 8*mm

    records = d.get('change_records',[])
    rows = [[Paragraph('Revision', _ps(11,True,BLACK,TA_CENTER)),
             Paragraph('Release Date', _ps(11,True,BLACK,TA_CENTER)),
             Paragraph('Changes', _ps(11,True,BLACK,TA_CENTER))]]
    for r in records:
        rows.append([r.get('revision',''), r.get('release_date',''),
                     Paragraph(r.get('changes',''), _ps(11))])
    while len(rows) < 7:
        rows.append(['','',''])

    tbl = Table(rows, colWidths=[24*mm,30*mm,CW_P-54*mm],
                rowHeights=[10*mm]+[13*mm]*(len(rows)-1))
    tbl.setStyle(TableStyle([
        ('BACKGROUND',(0,0),(-1,0), BLUE_L),
        ('TEXTCOLOR',(0,0),(-1,0), BLACK),
        ('FONT',(0,0),(-1,0),'Helvetica-Bold',11),
        ('FONT',(0,1),(-1,-1),'Helvetica',11),
        ('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),4),
    ]))
    th = _place_table(c, tbl, ML, y); y -= th + 14*mm

    slx = ML
    for sig in d.get('prepared_signatures',[{'role':'Dynamic Communication.Pte.Ltd','name':'','date':''}]):
        c.setFont('Helvetica-Bold',12); c.setFillColor(BLACK)
        c.drawString(slx, y, f"Prepared by:  {sig.get('role','')}"); y -= 7*mm
        c.setFont('Helvetica',11)
        c.drawString(slx, y, f"Name:   {sig.get('name','')}"); c.drawString(slx+115*mm, y, 'Signature:'); y -= 6*mm
        c.drawString(slx, y, f"Date:    {sig.get('date','')}"); y -= 11*mm
    for sig in d.get('checked_signatures',[{'role':'SIMBA Telecom Pte.Ltd.','name':'','date':''}]):
        c.setFont('Helvetica-Bold',12); c.setFillColor(BLACK)
        c.drawString(slx, y, f"Checked by:  {sig.get('role','')}"); y -= 7*mm
        c.setFont('Helvetica',11)
        c.drawString(slx, y, f"Name:   {sig.get('name','')}"); c.drawString(slx+115*mm, y, 'Signature:'); y -= 6*mm
        c.drawString(slx, y, f"Date:    {sig.get('date','')}"); y -= 11*mm
    _pg(c, pg, tot)


# PAGE 3 – CONTENT
DEFAULT_CONTENT = [
    'GENERAL INFORMATION','BUILDING LOCATION MAP','CPRI CONNECTION SUMMARY',
    'SYSTEM DIAGRAM','EQUIPMENT AREA','ACCESS POINT / ANTENNA / EXTENDER',
    'ELECTRICAL TAPPING SOURCE','TRANSMISSION TAPPING SOURCE',
    'INSTALLED MATERIAL LIST','ANNEX',
]

def page3_content(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 16*mm
    _underline_heading(c, 'CONTENT', ML, y, 15); y -= 20*mm
    for i, item in enumerate(d.get('content_items', DEFAULT_CONTENT)[:10], 1):
        c.setFont('Helvetica-Bold', 14); c.setFillColor(BLACK)  # font +1
        c.drawString(ML + 6*mm, y, f'{i:02d})    {item}'); y -= 15*mm
    _pg(c, pg, tot)


# PAGE 5 – GENERAL INFORMATION  (sky blue section headings)
def page5_geninfo(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 10*mm   # start slightly higher
    title = 'GENERAL INFORMATION'
    _underline_heading(c, title, ML, y, 14); y -= 10*mm

    gi = d.get('gen_info',{}); si = gi.get('site_info',{})
    ai = gi.get('access_info',{}); pi = gi.get('power_info',{}); ti = gi.get('trans_info',{})

    c.setFont('Helvetica-Bold',11); c.setFillColor(BLACK)
    c.drawString(ML, y, '1. SITE INFORMATION'); y -= 4*mm

    cw5 = [44*mm, 30*mm, 28*mm, 28*mm, 36*mm]
    si_rows = [
        [Paragraph('eNodeB ID',_ps(10,bold=True)), Paragraph(str(si.get('enodeb_id','')),_ps(10)), '',
         Paragraph('Site Code',_ps(10,bold=True)), Paragraph(str(si.get('site_code','')),_ps(10))],
        [Paragraph('Site Name',_ps(10,bold=True)), Paragraph(str(si.get('site_name','')),_ps(10)),'','',''],
        [Paragraph('Site Address',_ps(10,bold=True)), Paragraph(str(si.get('site_address','')),_ps(10)),'','',''],
        [Paragraph('Cluster Name',_ps(10,bold=True)), Paragraph(str(si.get('cluster_name','')),_ps(10)),'','',''],
        [Paragraph('Number of floors',_ps(10,bold=True)), Paragraph(str(si.get('num_floors','')),_ps(10)),'','',''],
        [Paragraph('GPS Coordinates',_ps(10,bold=True)),
         Paragraph('<b>Latitude</b>',_ps(10)), Paragraph(str(si.get('latitude','')),_ps(10)),
         Paragraph('<b>Longitude</b>',_ps(10)), Paragraph(str(si.get('longitude','')),_ps(10))],
    ]
    tbl = Table(si_rows, colWidths=cw5, rowHeights=[9*mm,9*mm,9*mm,9*mm,9*mm,9*mm])
    tbl.setStyle(TableStyle([
        ('FONT',(0,0),(-1,-1),'Helvetica',10),
        ('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),4),
        ('BACKGROUND',(0,0),(0,-1), BLUE_L),
        ('BACKGROUND',(3,0),(3,0), BLUE_L),
        ('BACKGROUND',(1,5),(1,5), BLUE_L),
        ('BACKGROUND',(3,5),(3,5), BLUE_L),
        ('SPAN',(1,0),(2,0)),
        ('SPAN',(1,1),(4,1)),('SPAN',(1,2),(4,2)),
        ('SPAN',(1,3),(4,3)),('SPAN',(1,4),(4,4)),
    ]))
    y -= _place_table(c, tbl, ML, y); y -= 8*mm  # extra spacing after site info table

    # 2. SITE ACCESS INFORMATION
    c.setFont('Helvetica-Bold',11); c.setFillColor(BLACK)
    c.drawString(ML, y, '2. SITE ACCESS INFORMATION'); y -= 4*mm

    # col widths matching reference image 4 exactly
    cw_a = [36*mm, 22*mm, 45*mm, 22*mm, CW_P - 125*mm]

    bo_name  = ai.get('bo_pic_name','')
    bo_tel   = ai.get('bo_pic_tel','')
    bo_email = ai.get('bo_pic_email','')
    fcc_loc  = ai.get('fcc_location','')
    fcc_ef   = ai.get('fcc_email','N/A')
    fcc_tel  = ai.get('fcc_tel','N/A')

    acc_rows = [
        [Paragraph('<b>BO PIC Contact</b>',_ps(10)),
         Paragraph('Name:',_ps(10)),
         Paragraph(bo_name,_ps(10)),
         Paragraph('<b>Email/Fax:</b>',_ps(10)),
         Paragraph('',_ps(10))],
        ['',
         Paragraph('Tel:',_ps(10)),
         Paragraph(bo_tel,_ps(10)),
         Paragraph(bo_email,_ps(10)),
         ''],
        [Paragraph('<b>FCC Info.</b>',_ps(10)),
         Paragraph('Location:',_ps(10)),
         Paragraph(fcc_loc,_ps(10)),
         Paragraph('<b>Email/Fax:</b>',_ps(10)),
         Paragraph(fcc_ef,_ps(10))],
        ['', '', '',
         Paragraph('<b>Tel:</b>',_ps(10)),
         Paragraph(fcc_tel,_ps(10))],
    ]
    tbl2 = Table(acc_rows, colWidths=cw_a,
                 rowHeights=[10*mm, 10*mm, 14*mm, 9*mm])
    tbl2.setStyle(TableStyle([
        ('FONT',(0,0),(-1,-1),'Helvetica',10),
        ('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('LEFTPADDING',(0,0),(-1,-1),4),('RIGHTPADDING',(0,0),(-1,-1),3),
        # col0 light blue
        ('BACKGROUND',(0,0),(0,-1), BLUE_L),
        ('SPAN',(0,0),(0,1)),      # BO PIC Contact spans rows 0-1
        ('SPAN',(0,2),(0,3)),      # FCC Info spans rows 2-3
        # Row 0: Email/Fax: label spans cols 3+4
        ('SPAN',(3,0),(4,0)),
        # Row 1: email value spans cols 3+4
        ('SPAN',(3,1),(4,1)),
        # FCC Location: label spans rows 2+3 (col 1) — no blank row 3 cells left
        ('SPAN',(1,2),(1,3)),
        # FCC Location value spans rows 2+3 (col 2) — eliminates the silver-line hack
        ('SPAN',(2,2),(2,3)),
    ]))
    y -= _place_table(c, tbl2, ML, y); y -= 8*mm  # more spacing after table 2

    # 3. MAIN AC POWER SOURCE INFORMATION
    c.setFont('Helvetica-Bold',11); c.setFillColor(BLACK)
    c.drawString(ML, y, '3. MAIN AC POWER SOURCE INFORMATION'); y -= 4*mm
    cw2 = [60*mm, CW_P-60*mm]
    tbl3 = Table([
        [Paragraph('Switch Room\nLocation/Tapping\nSource',_ps(10,bold=True)),
         Paragraph(pi.get('switch_room',''),_ps(10))],
        [Paragraph('Power Requirement',_ps(10,bold=True)),
         Paragraph(pi.get('power_req',''),_ps(10))],
    ], colWidths=cw2, rowHeights=[20*mm, 9*mm])
    tbl3.setStyle(TableStyle([
        ('FONT',(0,0),(-1,-1),'Helvetica',10),('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),4),
        ('BACKGROUND',(0,0),(0,-1), BLUE_L)]))
    y -= _place_table(c, tbl3, ML, y); y -= 8*mm  # spacing between tables

    # 4. TRANSMISSION SOURCE INFORMATION — row heights reduced (-1) to avoid touching footer
    c.setFont('Helvetica-Bold',11); c.setFillColor(BLACK)
    c.drawString(ML, y, '4. TRANSMISSION SOURCE INFORMATION'); y -= 4*mm
    tbl4 = Table([
        [Paragraph('MDF room or\nNLT/OpenNet FTB\nLocation',_ps(10,bold=True)),
         Paragraph(ti.get('mdf_ftb',''),_ps(10))],
        [Paragraph('Installed Fiber\nTermination Box\nFTB Location',_ps(10,bold=True)),
         Paragraph(ti.get('installed_ftb',''),_ps(10))],
    ], colWidths=cw2, rowHeights=[19*mm, 19*mm])   # was 22mm each, now 19mm
    tbl4.setStyle(TableStyle([
        ('FONT',(0,0),(-1,-1),'Helvetica',10),('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),4),
        ('BACKGROUND',(0,0),(0,-1), BLUE_L)]))
    _place_table(c, tbl4, ML, y)
    _box_label(c,'01 GENERAL INFORMATION'); _pg(c, pg, tot)


# PAGE 7 – BUILDING LOCATION MAP  
def page7_map(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    n_label = d.get('map_n_label','N')   # editable N indicator

    # Image box – smaller than full page so the N arrow is clearly outside
    ix = ML; iw = CW_P
    ih = H_P - MT - MB - 42*mm; iy = MB + 28*mm
    c.setStrokeColor(BLUE_B); c.setFillColor(WHITE); c.setLineWidth(1)
    c.rect(ix, iy, iw, ih, fill=1, stroke=1)
    if d.get('map_image'):
        try:
            raw = d['map_image'].split(',')[1] if ',' in d['map_image'] else d['map_image']
            ir  = ImageReader(BytesIO(base64.b64decode(raw)))
            c.drawImage(ir, ix+1, iy+1, width=iw-2, height=ih-2,
                        preserveAspectRatio=True, mask='auto', anchor='c')
        except Exception:
            pass
    else:
        c.setFont('Helvetica',10); c.setFillColor(colors.HexColor('#aaa'))
        c.drawCentredString(ix+iw/2, iy+ih/2, '[ Map Image ]'); c.setFillColor(BLACK)

    # N indicator — arrow pointing up with N label above inside a white box (Image 2 reference)
    if n_label:
        bw2 = 12*mm; bh2 = 14*mm
        nx = ix + iw - bw2 - 2*mm; ny = iy + ih - bh2 - 2*mm
        # White box with black border
        c.setFillColor(WHITE); c.setStrokeColor(BLACK); c.setLineWidth(0.8)
        c.rect(nx, ny, bw2, bh2, fill=1, stroke=1)
        # Arrow shaft
        ax = nx + bw2/2; ay_base = ny + 3*mm; ay_tip = ny + bh2 - 3*mm
        c.setStrokeColor(BLACK); c.setLineWidth(1.2)
        c.line(ax, ay_base + 3*mm, ax, ay_tip)
        # Arrowhead (filled triangle)
        path = c.beginPath()
        path.moveTo(ax, ay_tip)
        path.lineTo(ax - 2*mm, ay_tip - 3*mm)
        path.lineTo(ax + 2*mm, ay_tip - 3*mm)
        path.close()
        c.setFillColor(BLACK); c.drawPath(path, fill=1, stroke=0)
        # N label below the arrow shaft
        c.setFont('Helvetica-Bold', 10); c.setFillColor(BLACK)
        c.drawCentredString(ax, ny + 1.5*mm, n_label)

    _box_label(c,'02 BUILDING LOCATION MAP'); _pg(c, pg, tot)


# PAGE 9 – CPRI CONNECTION SUMMARY 
def page9_cpri(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm   # space after header
    
    # Heading "Summary of CPRI Link Connection"
    c.setFont('Helvetica-Bold', 12); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, 'Summary of CPRI Link Connection'); y -= 10*mm
    
    hdr = [Paragraph(t,_ps(10,True,BLACK,TA_CENTER)) for t in
           ['BBU\n(slot-port)','rHUB\nID','rHUB\nPort','pRRU\nID','pRRU\nSRN',
            'pRRU\nModel','Serial number of pRRU','pRRu Location']]
    
    rows = [hdr]
    for r in d.get('cpri_records',[]):
        rows.append([r.get('bbu',''),r.get('rhub_id',''),r.get('rhub_port',''),
                     r.get('prru_id',''),r.get('prru_srn',''),r.get('prru_model',''),
                     r.get('serial',''), Paragraph(r.get('location',''),_ps(8))])
                     
    cw = [16*mm,14*mm,14*mm,13*mm,13*mm,20*mm,40*mm,CW_P-130*mm]
    tbl = Table(rows, colWidths=cw, rowHeights=[14*mm]+[12*mm]*(len(rows)-1))
    
    tbl.setStyle(TableStyle([
        # CHANGED: Using a hex code for the darker blue seen in image 2
        ('BACKGROUND',(0,0),(-1,0), colors.HexColor('#A9D0F5')), 
        ('TEXTCOLOR',(0,0),(-1,0), BLACK),
        ('FONT',(0,0),(-1,0),'Helvetica-Bold',9),
        ('FONT',(0,1),(-1,-1),'Helvetica',9),
        ('GRID',(0,0),(-1,-1),0.5,BLACK),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('LEFTPADDING',(0,0),(-1,-1),3),('RIGHTPADDING',(0,0),(-1,-1),2),
        ('ALIGN',(0,0),(-1,0),'CENTER'),
    ]))
    
    _place_table(c, tbl, ML, y)
    _box_label(c,'03 CPRI CONNECTION SUMMARY'); _pg(c, pg, tot)


# PAGE 11 – SYSTEM DIAGRAM  (full page image)
def page11_sysdiag(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 3*mm
    ih = H_P - MT - MB - 20*mm; iy = y - ih
    _photo_box(c, d.get('system_diagram',''), ML, iy, CW_P, ih)
    desc = d.get('system_diagram_desc','')
    if desc:
        c.setFont('Helvetica',9); c.setFillColor(BLACK)
        c.drawString(ML, iy - 5*mm, str(desc)[:120])
    _box_label(c,'04 SYSTEM DIAGRAM'); _pg(c, pg, tot)


# PAGE 13 – EQUIPMENT AREA
def page13_equip_area(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 8*mm   # moved up
    ea = d.get('equipment_area',{})
    c.setFont('Helvetica-Bold',14); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, 'Equipment Area'); y -= 10*mm

    ph = 90*mm
    _photo_box(c, ea.get('site_photo',''), ML, y-ph, CW_P, ph)
    img_name = ea.get('site_photo_name','')
    if img_name:
        c.setFont('Helvetica',9); c.setFillColor(BLACK)
        c.drawCentredString(W_P/2, y-ph-4*mm, img_name)
    y -= ph + 6*mm

    # Description box with heading label
    desc = ea.get('location_desc','')
    c.setFont('Helvetica',10); c.setFillColor(BLACK)
    c.drawString(ML, y, 'Equipment location description:'); y -= 5*mm
    desc_h = max(10*mm, 6*mm * (1 + len(str(desc))//80))
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(ML, y-desc_h, CW_P, desc_h, fill=1, stroke=1)
    p = Paragraph(str(desc), _ps(9))
    p.wrapOn(c, CW_P-4*mm, desc_h); p.drawOn(c, ML+2*mm, y-desc_h+2*mm)
    y -= desc_h + 10*mm   # increased spacing between description and tables

    def _acc_tbl(rows_data, section_label):
        nonlocal y
        c.setFont('Helvetica', 10); c.setFillColor(BLACK)
        c.drawString(ML, y, f'{section_label}:'); y -= 4*mm
        col_w = [26*mm, 32*mm, 22*mm, 28*mm, CW_P-108*mm]
        # Header row — first col is blank (no box, no background)
        col_hdr = [
            '',
            Paragraph('Contact Person', _ps(9, True, BLACK, TA_CENTER)),
            Paragraph('Contact', _ps(9, True, BLACK, TA_CENTER)),
            Paragraph('Any key required?', _ps(9, True, BLACK, TA_CENTER)),
            Paragraph('Where to draw the keys?', _ps(9, True, BLACK, TA_CENTER)),
        ]
        all_rows = [col_hdr] + rows_data
        row_heights = [8*mm] + [8*mm] * len(rows_data)
        tbl = Table(all_rows, colWidths=col_w, rowHeights=row_heights)
        tbl.setStyle(TableStyle([
            # Header: blue only on cols 1-4 (not col 0)
            ('BACKGROUND', (1,0), (-1,0), BLUE_L),
            # Office hour & After office hour cells: BLUE_L
            ('BACKGROUND', (0,1), (0,1), BLUE_L),
            ('BACKGROUND', (0,2), (0,2), BLUE_L),
            ('FONT', (1,0), (-1,0), 'Helvetica-Bold', 9),
            ('FONT', (0,1), (-1,-1), 'Helvetica', 9),
            # Full grid on cols 1-4 (all rows including header)
            ('GRID', (1,0), (-1,-1), 0.5, BLACK),
            # Grid on col 0 data rows only (NOT header row)
            ('GRID', (0,1), (0,-1), 0.5, BLACK),
            # Col 0 header cell: completely invisible — no borders, no fill
            ('LINEABOVE',  (0,0), (0,0), 0, WHITE),
            ('LINEBELOW',  (0,0), (0,0), 0, WHITE),
            ('LINEBEFORE', (0,0), (0,0), 0, WHITE),
            ('LINEAFTER',  (0,0), (0,0), 0, WHITE),
            # Force left border on col1 header (Contact Person)
            ('LINEBEFORE', (1,0), (1,0), 0.5, BLACK),
            # Force top border on Office hour row col0 (LINEBELOW of header col0 suppressed it)
            ('LINEABOVE',  (0,1), (0,1), 0.5, BLACK),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('LEFTPADDING', (0,0), (-1,-1), 3),
            ('ALIGN', (0,1), (0,-1), 'CENTER'),
            ('TOPPADDING', (0,0), (-1,-1), 1),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1),
        ]))
        y -= _place_table(c, tbl, ML, y); y -= 8*mm  # spacing between tables

    ai = ea.get('access_info',{})
    _acc_tbl([
        [Paragraph('Office hour',_ps(9,align=TA_CENTER)),
         Paragraph(ai.get('office_contact',''),_ps(9)), Paragraph(ai.get('office_tel',''),_ps(9)),
         Paragraph(ai.get('office_key',''),_ps(9)), Paragraph(ai.get('office_where',''),_ps(9))],
        [Paragraph('After office hour',_ps(9,align=TA_CENTER)),
         Paragraph(ai.get('after_contact',''),_ps(9)), Paragraph(ai.get('after_tel',''),_ps(9)),
         Paragraph(ai.get('after_key',''),_ps(9)), Paragraph(ai.get('after_where',''),_ps(9))],
    ], 'Equipment area access info.')

    mdf = ea.get('mdf_info',{})
    _acc_tbl([
        [Paragraph('Office hour',_ps(9,align=TA_CENTER)),
         Paragraph(mdf.get('office_contact',''),_ps(9)), Paragraph(mdf.get('office_tel',''),_ps(9)),
         Paragraph(mdf.get('office_key',''),_ps(9)), Paragraph(mdf.get('office_where',''),_ps(9))],
        [Paragraph('After office hour',_ps(9,align=TA_CENTER)),
         Paragraph(mdf.get('after_contact',''),_ps(9)), Paragraph(mdf.get('after_tel',''),_ps(9)),
         Paragraph(mdf.get('after_key',''),_ps(9)), Paragraph(mdf.get('after_where',''),_ps(9))],
    ], 'MDF room access info.')
    _box_label(c,'05 EQUIPMENT LOCATION'); _pg(c, pg, tot)


# DUAL PHOTO PAGE  
def _dual_photo_page(c, title, img_left, lbl_left, desc_left,
                     img_right, lbl_right, desc_right,
                     location_label, location_text, box_footer, pg, tot, ls=False):
    W, H, CW = _dims(ls)
    _header(c, ls)
    y = H - MT - 14*mm
    c.setFont('Helvetica-Bold', 14); c.setFillColor(BLACK)
    c.drawCentredString(W/2, y, title); y -= 13*mm

    bw = (CW - 4*mm)/2; bh = 117*mm   # +2mm on image boxes

    _photo_box(c, img_left,  ML,         y-bh, bw, bh)
    _photo_box(c, img_right, ML+bw+4*mm, y-bh, bw, bh)

    # Captions sit 8mm below photo boxes (was 4mm)
    if lbl_left:
        c.setFont('Helvetica',11); c.setFillColor(BLACK)
        c.drawCentredString(ML+bw/2, y-bh-8*mm, lbl_left)
    if lbl_right:
        c.setFont('Helvetica',11); c.setFillColor(BLACK)
        c.drawCentredString(ML+bw+4*mm+bw/2, y-bh-8*mm, lbl_right)

    y -= bh + 26*mm   # increased gap so description box sits well below captions

    # Description heading +1 font size
    c.setFont('Helvetica',11); c.setFillColor(BLACK)
    c.drawString(ML, y, f'{location_label}:'); y -= 6*mm
    loc_text = str(location_text) if location_text else ''
    est_lines = max(1, (len(loc_text) // 80) + 1)
    loc_h = max(10*mm, est_lines * 7*mm)
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(ML, y-loc_h, CW, loc_h, fill=1, stroke=1)
    p = Paragraph(loc_text, _ps(10))
    p.wrapOn(c, CW-4*mm, loc_h); p.drawOn(c, ML+2*mm, y-loc_h+2*mm)
    _box_label(c, box_footer, ls); _pg(c, pg, tot, ls)


def page14_apm(c, d, pg, tot):
    c.setPageSize(A4); ea = d.get('equipment_area',{})
    _dual_photo_page(c,'APM',
        ea.get('apm_outside',''), ea.get('apm_outside_name',''), ea.get('apm_outside_desc',''),
        ea.get('apm_inside',''),  ea.get('apm_inside_name',''),  ea.get('apm_inside_desc',''),
        'Installed OMB location description', ea.get('apm_location',''),
        '05 EQUIPMENT LOCATION', pg, tot)

def page15_meter(c, d, pg, tot):
    c.setPageSize(A4); ea = d.get('equipment_area',{})
    _header(c)
    y = H_P - MT - 14*mm
    c.setFont('Helvetica-Bold',14); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, 'METER BOX'); y -= 13*mm
    bw = (CW_P-4*mm)/2; bh = 117*mm   # +2mm
    _photo_box(c, ea.get('meter_outside',''), ML,         y-bh, bw, bh)
    _photo_box(c, ea.get('meter_inside',''),  ML+bw+4*mm, y-bh, bw, bh)
    lbl_out = ea.get('meter_outside_name','Meter Box with outside view')
    lbl_in  = ea.get('meter_inside_name','Meter Box with inside view')
    c.setFont('Helvetica',11); c.setFillColor(BLACK)
    c.drawCentredString(ML+bw/2, y-bh-8*mm, lbl_out)
    c.drawCentredString(ML+bw+4*mm+bw/2, y-bh-8*mm, lbl_in)
    y -= bh + 22*mm   # space before description
    c.setFont('Helvetica',9)
    c.drawString(ML, y, 'Location info.:'); c.drawString(ML+CW_P*0.52, y, 'Meter type:'); y -= 5*mm
    lw = CW_P*0.47
    loc_txt = ea.get('meter_location',''); meter_txt = ea.get('meter_type','')
    loc_lines = max(1, (len(loc_txt) // 35) + 1); box_h = max(12*mm, loc_lines * 6*mm)
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(ML, y-box_h, lw, box_h, fill=1, stroke=1)
    c.rect(ML+CW_P*0.52, y-box_h, lw, box_h, fill=1, stroke=1)
    p1 = Paragraph(loc_txt, _ps(9)); p1.wrapOn(c, lw-4*mm, box_h); p1.drawOn(c, ML+2*mm, y-box_h+2*mm)
    p2 = Paragraph(meter_txt, _ps(9)); p2.wrapOn(c, lw-4*mm, box_h); p2.drawOn(c, ML+CW_P*0.52+2*mm, y-box_h+2*mm)
    _box_label(c,'05 EQUIPMENT LOCATION'); _pg(c, pg, tot)

def page16_acdb(c, d, pg, tot):
    c.setPageSize(A4); ea = d.get('equipment_area',{})
    _dual_photo_page(c,'ACDB',
        ea.get('acdb_outside',''), ea.get('acdb_outside_name',''), ea.get('acdb_outside_desc',''),
        ea.get('acdb_inside',''),  ea.get('acdb_inside_name',''),  ea.get('acdb_inside_desc',''),
        'Installed ACDB location description', ea.get('acdb_location',''),
        '05 EQUIPMENT LOCATION', pg, tot)


# FLOOR PLAN PAGE  –  LANDSCAPE, editable vertical label
def _floor_plan_page(c, image_b64, v_label, desc_text, footer_label, pg, tot,
                     ls=True, img_name=''):
    if ls:
        c.setPageSize(RL_LANDSCAPE(A4))
        W, H, CW = W_L, H_L, CW_L
        _header(c, ls=True)
        mb = MB_L; mt = MT_L; lm = ML_L
    else:
        c.setPageSize(A4)
        W, H, CW = _dims(False)
        _header(c, False); mb = MB; mt = MT; lm = ML

    footer_h = (11*mm + 2*mm) if footer_label else 0
    pg_h = 6*mm
    vy = mb + pg_h + footer_h
    vh = H - mt - vy

    # Draw the vertical label strip (now uses the fixed version above)
    _vert_label_strip(c, v_label, vy, vh, ls)

    # Offset the image start by 15mm to leave a gap after the 9mm blue strip
    strip_offset = 15*mm 
    ix = lm + strip_offset
    iw = CW - strip_offset - 5*mm 
    iy = vy
    ih = vh

    if image_b64:
        try:
            raw = image_b64.split(',')[1] if ',' in image_b64 else image_b64
            ir  = ImageReader(BytesIO(base64.b64decode(raw)))
            c.drawImage(ir, ix, iy, width=iw, height=ih,
                        preserveAspectRatio=True, mask='auto', anchor='c')
        except Exception: pass
    else:
        c.setFont('Helvetica', 10); c.setFillColor(colors.HexColor('#aaa'))
        c.drawCentredString(ix+iw/2, iy+ih/2, '[ Floor Plan Image ]'); c.setFillColor(BLACK)

    if footer_label:
        by = mb + pg_h
        c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.8)
        c.rect(ix, by, iw, 11*mm, fill=1, stroke=1)
        
        # FIX: Using Paragraph for the footer to ensure text stays INSIDE the box
        p = Paragraph(footer_label, _ps(10, bold=True, align=TA_CENTER))
        p.wrapOn(c, iw - 4*mm, 10*mm)
        p.drawOn(c, ix + 2*mm, by + 3.5*mm)

    _pg(c, pg, tot, ls)


# rHUB PAGE  
def _rhub_page(c, rhub_id, data, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 5*mm
    heading = data.get('heading_label', f'rHUB:    {rhub_id}')
    c.setFont('Helvetica-Bold',13); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, heading); y -= 12*mm

    bw = (CW_P-4*mm)/3; bh = 115*mm; gap = 2*mm   # +2mm
    default_captions = ['rHUB with outside view', 'rHUB with Inside view', '']
    keys_captions = [
        ('outside', data.get('outside_name', 'rHUB with outside view')),
        ('inside',  data.get('inside_name',  'rHUB with Inside view')),
        ('serial_scan', None),
    ]
    for i,(key,lbl) in enumerate(keys_captions):
        bx = ML + i*(bw+gap)
        _photo_box(c, data.get(key,''), bx, y-bh, bw, bh)
        c.setFont('Helvetica',11); c.setFillColor(BLACK)
        if i < 2 and lbl:
            c.drawCentredString(bx+bw/2, y-bh-6*mm, lbl)   # always show sub-heading
        if i == 2:
            c.drawString(bx+2*mm, y-bh-6*mm, 'Serial number')
            c.setFont('Helvetica-Bold',11)
            c.drawString(bx+2*mm, y-bh-12*mm, data.get('serial',''))
    y -= bh + 28*mm   # more space after image — description box moves lower

    c.setFont('Helvetica',11); c.drawString(ML, y, 'Installed rHUB location description:'); y -= 5*mm
    loc_txt = str(data.get('location',''))
    est_lines = max(1, (len(loc_txt)//60)+1); loc_h = max(10*mm, est_lines*6*mm)
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(ML, y-loc_h, CW_P*0.8, loc_h, fill=1, stroke=1)
    p = Paragraph(loc_txt, _ps(11))
    p.wrapOn(c, CW_P*0.8-4*mm, loc_h); p.drawOn(c, ML+2*mm, y-loc_h+2*mm)
    _box_label(c,'05 EQUIPMENT LOCATION'); _pg(c, pg, tot)


# SSO / ACDB-sub / Meter-sub pages
def _sso_page(c, rhub_id, sso_data, pg, tot):
    c.setPageSize(A4)
    heading = sso_data.get('heading_label', f'SSO of rHUB: {rhub_id}')
    _dual_photo_page(c, heading,
        sso_data.get('outside',''), sso_data.get('outside_name',''), sso_data.get('outside_desc',''),
        sso_data.get('near',''),    sso_data.get('near_name',''),    sso_data.get('near_desc',''),
        'Installed SSO location description', sso_data.get('location',''),
        '05 EQUIPMENT LOCATION', pg, tot)

def _acdb_sub_page(c, rhub_id, sub_data, pg, tot):
    c.setPageSize(A4)
    heading = sub_data.get('heading_label', f'ACDB of rHUB: {rhub_id}')
    _dual_photo_page(c, heading,
        sub_data.get('outside',''), sub_data.get('outside_name',''), sub_data.get('outside_desc',''),
        sub_data.get('inside',''),  sub_data.get('inside_name',''),  sub_data.get('inside_desc',''),
        'Installed ACDB location description', sub_data.get('location',''),
        '05 EQUIPMENT LOCATION', pg, tot)

def _meter_sub_page(c, rhub_id, sub_data, pg, tot):
    c.setPageSize(A4)
    heading = sub_data.get('heading_label', f'Meter Box of rHUB: {rhub_id}')
    _header(c)
    y = H_P - MT - 14*mm
    c.setFont('Helvetica-Bold',14); c.setFillColor(BLACK)
    c.drawCentredString(W_P/2, y, heading); y -= 13*mm
    bw = (CW_P-4*mm)/2; bh = 117*mm   # +2mm
    _photo_box(c, sub_data.get('outside',''), ML,         y-bh, bw, bh)
    _photo_box(c, sub_data.get('inside',''),  ML+bw+4*mm, y-bh, bw, bh)
    lo = sub_data.get('outside_name','Meter Box with outside view')
    li = sub_data.get('inside_name','Meter Box with inside view')
    c.setFont('Helvetica',11); c.setFillColor(BLACK)
    c.drawCentredString(ML+bw/2, y-bh-4*mm, lo)
    c.drawCentredString(ML+bw+4*mm+bw/2, y-bh-4*mm, li)
    y -= bh + 14*mm   # space before description
    c.setFont('Helvetica',9)
    c.drawString(ML, y, 'Location info.:'); c.drawString(ML+CW_P*0.52, y, 'Meter type:'); y -= 5*mm
    lw = CW_P*0.47
    loc_txt = str(sub_data.get('location',''))
    meter_txt = str(sub_data.get('meter_type',''))
    loc_lines = max(1, (len(loc_txt) // 35) + 1)
    box_h = max(12*mm, loc_lines * 6*mm)
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(ML, y-box_h, lw, box_h, fill=1, stroke=1)
    c.rect(ML+CW_P*0.52, y-box_h, lw, box_h, fill=1, stroke=1)
    p1 = Paragraph(loc_txt, _ps(9)); p1.wrapOn(c, lw-4*mm, box_h); p1.drawOn(c, ML+2*mm, y-box_h+2*mm)
    p2 = Paragraph(meter_txt, _ps(9)); p2.wrapOn(c, lw-4*mm, box_h); p2.drawOn(c, ML+CW_P*0.52+2*mm, y-box_h+2*mm)
    _box_label(c,'05 EQUIPMENT LOCATION'); _pg(c, pg, tot)


# PAGE 26 – ACCESS POINT SUMMARY  (sky blue headers, auto-calc subtotal)
def page26_ap_table(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm

    ap_rows = d.get('ap_summary', [])

    # Use explicitly saved column list from frontend (apActiveColumns); fall back to value detection
    COL_LABELS = {'rhub':'rHUB','prru':'pRRU','mimo':'MIMO Antenna','siso':'SISO','rru':'RRU'}
    all_keys = ['rhub','prru','mimo','siso','rru']
    active_keys = [k for k in d.get('ap_active_columns', []) if k in all_keys]
    if not active_keys:
        # Fallback: detect from non-zero values (older saves without ap_active_columns)
        for k in all_keys:
            if any(str(r.get(f'{k}_tp','0') or '0') != '0' or
                   str(r.get(f'{k}_ab','0') or '0') != '0' for r in ap_rows):
                active_keys.append(k)
    if not active_keys:
        # Final default if truly nothing found
        active_keys = ['rhub','prru','mimo']

    # Build header rows: Level spans rows 0-1; each equipment col spans 2 sub-cols (TP, As-Built)
    hdr1 = [Paragraph('Level',_ps(10,True,BLACK,TA_CENTER))]
    hdr2 = ['']
    span_cmds = [('SPAN',(0,0),(0,1))]
    col_idx = 1
    for k in active_keys:
        lbl = COL_LABELS.get(k, k.upper())
        hdr1 += [Paragraph(lbl,_ps(10,True,BLACK,TA_CENTER)), '']
        hdr2 += [Paragraph('TP',_ps(10,True,BLACK,TA_CENTER)),
                 Paragraph('As-Built',_ps(10,True,BLACK,TA_CENTER))]
        span_cmds.append(('SPAN',(col_idx,0),(col_idx+1,0)))
        col_idx += 2

    # Build data rows — only what user entered, no padding
    data_rows = []
    for r in ap_rows:
        row = [r.get('level','')]
        for k in active_keys:
            row += [r.get(f'{k}_tp','0'), r.get(f'{k}_ab','0')]
        data_rows.append(row)

    def _sum(key):
        total = 0
        for r in ap_rows:
            try: total += int(r.get(key, 0) or 0)
            except: pass
        return str(total)
    sub_row = [Paragraph('Subtotal',_ps(9,True,BLACK))]
    for k in active_keys:
        sub_row += [_sum(f'{k}_tp'), _sum(f'{k}_ab')]

    rows = [hdr1, hdr2] + data_rows + [sub_row]
    n_cols = 1 + len(active_keys) * 2
    cw = [22*mm] + [26*mm] * (len(active_keys) * 2)
    row_heights = [11*mm, 11*mm] + [11*mm]*len(data_rows) + [11*mm]
    tbl = Table(rows, colWidths=cw, rowHeights=row_heights)
    style_cmds = [
        ('BACKGROUND',(0,0),(-1,1), BLUE_L),
        ('BACKGROUND',(0,-1),(-1,-1), BLUE_L),
        ('FONT',(0,0),(-1,1),'Helvetica-Bold',9),
        ('FONT',(0,2),(-1,-2),'Helvetica',9),
        ('FONT',(0,-1),(-1,-1),'Helvetica-Bold',9),
        ('GRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
        ('ALIGN',(0,0),(-1,-1),'CENTER'),
    ] + span_cmds
    tbl.setStyle(TableStyle(style_cmds))
    _place_table(c, tbl, ML, y)
    _box_label(c,'06 ACCESS POINT / ANTENNA / EXTENDER'); _pg(c, pg, tot)


# pRRU PAGE  –  LANDSCAPE, larger boxes, sky blue heading
def _prru_page(c, unit_id, data, pg, tot):
    c.setPageSize(RL_LANDSCAPE(A4))
    _header(c, ls=True)

    # Layout constants
    FOOTER_H   = 13*mm
    FOOTER_GAP =  2*mm
    PG_H       =  5*mm
    CAPTION_H  = 14*mm   # total space below image for caption text
    DESC_BOX   = 12*mm
    LIFT       =  2*mm
    LM = ML_L; RM = MR_L; CW = CW_L

    # Anchor description box and footer from bottom up
    desc_box_y   = MB_L + PG_H + FOOTER_GAP + FOOTER_H + LIFT
    desc_label_y = desc_box_y + DESC_BOX   # top edge of desc box

    # bottom_y: lowest point the images reach; leave 16mm gap above desc label
    bottom_y = desc_label_y + 16*mm        # captions sit in this 16mm gap

    # Start images from near top
    top_y = H_L - 22*mm
    heading = data.get('heading_label', f'pRRU/Antenna:  {unit_id}')
    c.setFont('Helvetica-Bold', 12); c.setFillColor(BLACK)
    c.drawCentredString(W_L/2, top_y, heading)

    img_start_y = top_y - 8*mm
    img_bottom  = bottom_y            # images end here; captions drawn below
    bh = img_start_y - img_bottom
    bh = max(bh, 80*mm)
    bw = (CW - 6*mm) / 4; gap = 2*mm

    photo_items = [
        (data.get('far1',''),  data.get('far1_name','pRRU/Antenna with far view (Angle 1)')),
        (data.get('far2',''),  data.get('far2_name','pRRU/Antenna with far view (Angle 2)')),
        (data.get('near',''),  data.get('near_name','pRRU/Antenna with near view with Lable info.')),
        (data.get('qr',''),    None),
    ]
    for i, (img, lbl) in enumerate(photo_items):
        bx = LM + i * (bw + gap)
        _photo_box(c, img, bx, img_bottom, bw, bh)
        c.setFont('Helvetica', 9); c.setFillColor(BLACK)
        if i < 3 and lbl:
            c.drawCentredString(bx + bw/2, img_bottom - 5*mm, lbl)
        if i == 3:
            c.drawString(bx + 2*mm, img_bottom - 5*mm, 'Serial Number')
            c.setFont('Helvetica-Bold', 9)
            c.drawString(bx + 2*mm, img_bottom - 10*mm, data.get('serial',''))

    # Description label drawn immediately above the box (1.5mm gap)
    loc_txt = str(data.get('location',''))
    c.setFont('Helvetica', 11); c.setFillColor(BLACK)
    c.drawString(LM, desc_label_y + 1.5*mm, 'Location identification info.(shop no., car park lot no., etc):')

    # Description box
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.5)
    c.rect(LM, desc_box_y, CW * 0.65, DESC_BOX, fill=1, stroke=1)
    p = Paragraph(loc_txt, _ps(10))
    p.wrapOn(c, CW * 0.65 - 4*mm, DESC_BOX)
    p.drawOn(c, LM + 2*mm, desc_box_y + 2*mm)

    # Footer box
    by = MB_L + PG_H + FOOTER_GAP
    c.setStrokeColor(BLACK); c.setFillColor(WHITE); c.setLineWidth(0.8)
    c.rect(LM, by, CW, FOOTER_H, fill=1, stroke=1)
    c.setFont('Helvetica-Bold', 11); c.setFillColor(BLACK)
    c.drawCentredString(LM + CW/2, by + 3.5*mm, '06 ACCESS POINT / ANTENNA / EXTENDER')

    _pg(c, pg, tot, ls=True)



# ELECTRICAL TAPPING (pg 45) + FTB pages (49-50) with editable default text
def page45_elec(c, d, pg, tot):
    c.setPageSize(A4); et = d.get('elec_tapping',{})
    power_tappings = et.get('power_tappings', [])
    if not power_tappings:
        power_tappings = [{
            'heading': 'Power Tapping Source',
            'outside': et.get('outside',''), 'outside_name': et.get('outside_name','Outside view'),
            'outside_desc': et.get('outside_desc',''),
            'inside':  et.get('inside',''),  'inside_name':  et.get('inside_name','Inside view'),
            'inside_desc': et.get('inside_desc',''),
            'location': et.get('location',''),
        }]
    pt = power_tappings[0]
    _dual_photo_page(c, pt.get('heading','Power Tapping Source'),
        pt.get('outside',''), pt.get('outside_name','Outside view'), pt.get('outside_desc',''),
        pt.get('inside',''),  pt.get('inside_name','Inside view'),   pt.get('inside_desc',''),
        'Power tapping source location description', pt.get('location',''),
        '07 ELECTRICAL TAPPING SOURCE', pg, tot)
    return len(power_tappings) - 1, power_tappings[1:]

def _extra_power_tapping_pages(c, extra_pts, pg, tot):
    for pt in extra_pts:
        c.showPage(); pg += 1
        _dual_photo_page(c, pt.get('heading','Power Tapping Source'),
            pt.get('outside',''), pt.get('outside_name','Outside view'), pt.get('outside_desc',''),
            pt.get('inside',''),  pt.get('inside_name','Inside view'),   pt.get('inside_desc',''),
            'Power tapping source location description', pt.get('location',''),
            '07 ELECTRICAL TAPPING SOURCE', pg, tot)
    return pg

def page49_ftb_mdf(c, d, pg, tot):
    c.setPageSize(A4); tt = d.get('trans_tapping',{})
    ftb_mdfs = tt.get('ftb_mdfs', [])
    if not ftb_mdfs:
        default_txt = tt.get('mdf_default_text','Please refer to Outdoor As-Built')
        ftb_mdfs = [{
            'heading': 'FTB in MDF Room',
            'outside': tt.get('mdf_outside',''), 'outside_name': tt.get('mdf_outside_name','Outside view'),
            'outside_desc': tt.get('mdf_outside_desc',''),
            'inside':  tt.get('mdf_inside',''),  'inside_name':  tt.get('mdf_inside_name','Inside view'),
            'inside_desc': tt.get('mdf_inside_desc',''),
            'location': tt.get('mdf_location', default_txt), 'default_text': default_txt,
        }]
    ftb = ftb_mdfs[0]
    _dual_photo_page(c, ftb.get('heading','FTB in MDF Room'),
        ftb.get('outside',''), ftb.get('outside_name','Outside view'), ftb.get('outside_desc',''),
        ftb.get('inside',''),  ftb.get('inside_name','Inside view'),   ftb.get('inside_desc',''),
        'Location description',
        ftb.get('location', ftb.get('default_text','Please refer to Outdoor As-Built')),
        '08 TRANSMISSION TAPPING SOURCE (FTB)', pg, tot)
    return len(ftb_mdfs) - 1, ftb_mdfs[1:]

def page50_ftb_equip(c, d, pg, tot):
    c.setPageSize(A4); tt = d.get('trans_tapping',{})
    ftb_equips = tt.get('ftb_equips', [])
    if not ftb_equips:
        ftb_equips = [{
            'heading': 'FTB in Equipment Area',
            'outside': tt.get('equip_outside',''), 'outside_name': tt.get('equip_outside_name','Outside view'),
            'outside_desc': tt.get('equip_outside_desc',''),
            'inside':  tt.get('equip_inside',''),  'inside_name':  tt.get('equip_inside_name','Inside view'),
            'inside_desc': tt.get('equip_inside_desc',''),
            'location': tt.get('equip_location',''),
        }]
    ftb = ftb_equips[0]
    _dual_photo_page(c, ftb.get('heading','FTB in Equipment Area'),
        ftb.get('outside',''), ftb.get('outside_name','Outside view'), ftb.get('outside_desc',''),
        ftb.get('inside',''),  ftb.get('inside_name','Inside view'),   ftb.get('inside_desc',''),
        'Location description', ftb.get('location',''),
        '08 TRANSMISSION TAPPING SOURCE (FTB)', pg, tot)
    return len(ftb_equips) - 1, ftb_equips[1:]


# PAGE 53 – INSTALLED MATERIAL LIST  (sky blue section headers, overflow note)
LIGHT_BLUE_HDR = colors.HexColor('#C5DCEF')   # lighter blue for material headers

def page53_material(c, d, pg, tot):
    from reportlab.platypus import SimpleDocTemplate, Spacer, KeepTogether
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm   # space after header
    mat = d.get('material_list',{})
    hdr = [Paragraph(t,_ps(9,True,col=BLACK,align=TA_CENTER)) for t in
           ['Item Description','Brand','Model','Unit','Qty TP','Qty Installed']]

    sec_labels = ['Enclosures','Lampsite Equipment','pRRU/Antenna/Extender',
                  'LAN Cables','Fiber Cables','Power Cables',
                  'Coaxial Cables/Jumpers and Connectors','Passive Components','CME']
    sec_keys   = ['enclosures','lampsite','prru','lan','fiber','power','coaxial','passive','cme']

    cw = [CW_P-96*mm, 20*mm, 26*mm, 12*mm, 17*mm, 21*mm]
    MIN_ROW_H = 8*mm

    def _draw_hdr_row():
        nonlocal y
        tbl = Table([hdr], colWidths=cw, rowHeights=MIN_ROW_H)
        tbl.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0), BLUE_L),      # light sky blue matching gen info
            ('FONT',(0,0),(-1,-1),'Helvetica-Bold',9),
            ('GRID',(0,0),(-1,-1),0.4,BLACK),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
            ('LEFTPADDING',(0,0),(-1,-1),3),('ALIGN',(1,0),(-1,-1),'CENTER'),
            ('TEXTCOLOR',(0,0),(-1,-1),BLACK),         # black text on light blue
        ]))
        h = _place_table(c, tbl, ML, y); y -= h

    def _new_page():
        nonlocal y, pg
        _box_label(c,'09 INSTALLED MATERIAL LIST'); _pg(c, pg, tot)
        c.showPage(); pg += 1
        c.setPageSize(A4); _header(c)
        y = H_P - MT - 14*mm
        _draw_hdr_row()

    _draw_hdr_row()

    for label, key in zip(sec_labels, sec_keys):
        items = mat.get(key, [])
        if not items:   # skip empty sections
            continue
        # Section header row
        sec_h = MIN_ROW_H
        if y - sec_h < MB + 28*mm: _new_page()
        sec_tbl = Table([[Paragraph(label,_ps(9,True,col=BLACK,align=TA_CENTER)),'','','','','']],
                        colWidths=cw, rowHeights=sec_h)
        sec_tbl.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0), BLUE_L),      # light sky blue matching gen info
            ('SPAN',(0,0),(-1,0)),('GRID',(0,0),(-1,-1),0.4,BLACK),
            ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LEFTPADDING',(0,0),(-1,-1),3),
        ]))
        y -= _place_table(c, sec_tbl, ML, y)

        for r in items:
            desc_txt  = r.get('desc','')
            brand_txt = r.get('brand','')
            model_txt = r.get('model','')
            unit_txt  = r.get('unit','')
            qtp_txt   = r.get('qty_tp','')
            qin_txt   = r.get('qty_inst','')
            # Estimate row height - take max of all columns
            max_chars = max(len(desc_txt)//35, len(model_txt)//14, len(brand_txt)//10, 0)
            rh = max(8*mm, max_chars * 5*mm + 5*mm)
            if y - rh < MB + 28*mm: _new_page()
            ps8 = _ps(8); ps8c = _ps(8, align=TA_CENTER)
            row_tbl = Table([[
                Paragraph(desc_txt,  ps8),
                Paragraph(brand_txt, ps8),
                Paragraph(model_txt, ps8),
                Paragraph(unit_txt,  ps8c),
                Paragraph(qtp_txt,   ps8c),
                Paragraph(qin_txt,   ps8c),
            ]], colWidths=cw, rowHeights=rh)
            row_tbl.setStyle(TableStyle([
                ('FONT',(0,0),(-1,-1),'Helvetica',8),
                ('GRID',(0,0),(-1,-1),0.4,BLACK),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
                ('LEFTPADDING',(0,0),(-1,-1),3),('RIGHTPADDING',(0,0),(-1,-1),2),
                ('TOPPADDING',(0,0),(-1,-1),2),('BOTTOMPADDING',(0,0),(-1,-1),2),
            ]))
            y -= _place_table(c, row_tbl, ML, y)

    _box_label(c,'09 INSTALLED MATERIAL LIST'); _pg(c, pg, tot)
    return pg  # return updated page count


# ENDORSEMENT PAGES  –  LANDSCAPE, sky blue heading
def _endorsement_page(c, title_v, image_b64, pg, tot):
    c.setPageSize(RL_LANDSCAPE(A4))
    _header(c, ls=True)
    
    # 1. Setup dimensions for the vertical strip
    vy = MB_L + 10*mm
    vh = H_L - MT_L - vy - 5*mm

    # 2. RESTORED: Draw the sky blue vertical strip on the left
    # This matches your 2nd image reference
    _vert_label_strip(c, title_v, vy, vh, ls=True)

    # 3. Define the image area to start AFTER the strip
    # strip_offset (15mm) ensures the image doesn't cover the blue box
    strip_offset = 15*mm 
    ix = ML_L + strip_offset
    iw = CW_L - strip_offset
    iy = vy
    ih = vh

    # 4. Draw the Endorsement Image
    if image_b64:
        try:
            raw = image_b64.split(',')[1] if ',' in image_b64 else image_b64
            ir = ImageReader(BytesIO(base64.b64decode(raw)))
            c.drawImage(ir, ix, iy, width=iw, height=ih, 
                        preserveAspectRatio=True, mask='auto', anchor='c')
        except Exception:
            pass
    
    _pg(c, pg, tot, ls=True)

def page63_annex_table(c, d, pg, tot):
    c.setPageSize(A4); _header(c)
    y = H_P - MT - 14*mm   # space after header
    hdr = [Paragraph('S.No',_ps(10,True,WHITE,TA_CENTER)),
           Paragraph('Annex',_ps(10,True,WHITE,TA_CENTER)),
           Paragraph('Attachment',_ps(10,True,WHITE,TA_CENTER))]
    default_items = [
        ('1','Commission & Integration Report','Please refer to Annex A.'),
        ('2','Lampsite System Diagram Drawing (Typical Scenario)','Please refer to Annex B.'),
        ('3','Technical Specification','Please refer to Annex C.'),
        ('4','OTDR Test report','Please refer to Annex D.'),
        ('5','Fluke Test report & Sweep Test report','Please refer to Annex E.'),
        ('6','iBwave','Please refer to Annex F.'),
        ('7','PE Endorsement','Please refer to Annex G.'),
    ]
    ann_items = d.get('annex',{}).get('annex_items', default_items)
    sno_w = 12*mm
    rows = [hdr] + [[Paragraph(str(r[0]),_ps(10,align=TA_CENTER)),
                     Paragraph(str(r[1]),_ps(10,align=TA_CENTER)),
                     Paragraph(str(r[2]),_ps(10,align=TA_CENTER))] for r in ann_items]
    tbl = Table(rows, colWidths=[sno_w, CW_P*0.45, CW_P-sno_w-CW_P*0.45],
                rowHeights=[10*mm]+[18*mm]*len(ann_items))
    tbl.setStyle(TableStyle([
        ('BACKGROUND',(0,0),(-1,0), SKY_BLUE),
        ('FONT',(0,1),(-1,-1),'Helvetica',10),
        ('BOX',(0,0),(-1,-1),0.8,BLACK),('INNERGRID',(0,0),(-1,-1),0.5,BLACK),
        ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ALIGN',(0,0),(-1,-1),'CENTER'),
    ]))
    _place_table(c, tbl, ML, y)
    _box_label(c,'10 ANNEX'); _pg(c, pg, tot)


# BUILD PDF – FULLY DYNAMIC with sub-equipment type per rHUB
def build_pdf(data):
    buf = BytesIO()
    c   = canvas.Canvas(buf, pagesize=A4)

    ea  = data.get('equipment_area',{})
    et  = data.get('elec_tapping',{})
    tt  = data.get('trans_tapping',{})
    ann = data.get('annex',{})

    rhub_units      = data.get('rhub_units', ['B1H1','B1H2','B1H3'])
    prru_units_list = data.get('prru_units_list',
                               ['B2P1','B2P2','B2P3','B2P4','B2P5',
                                'B1P1','B1P2','B1P3','B1P4',
                                'L1P1','L1P2','L1P3','L1P4',
                                'L2P1','L3P1','L3P2','L3P3'])

    # Calculate total pages (rHUBs with sub-equipment get +1 each)
    rhubs_data = ea.get('rhubs', {})
    rhub_sub_pages = sum(1 for uid in rhub_units
                         if rhubs_data.get(uid, {}).get('sub_type','SSO') not in ('','None','none'))
    FIXED = 40 - 3  # 3 will be added back as rhub_sub_pages covers default SSO count
    tot = 37 + len(rhub_units) + rhub_sub_pages + len(prru_units_list)
    pg  = 1

    page1_cover(c, data, pg, tot);   c.showPage(); pg+=1
    page2_change(c, data, pg, tot);  c.showPage(); pg+=1
    page3_content(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'01 GENERAL INFORMATION',pg,tot); c.showPage(); pg+=1
    page5_geninfo(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'02 BUILDING LOCATION MAP',pg,tot); c.showPage(); pg+=1
    page7_map(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'03 CPRI CONNECTION SUMMARY',pg,tot); c.showPage(); pg+=1
    page9_cpri(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'04 SYSTEM DIAGRAM',pg,tot); c.showPage(); pg+=1
    page11_sysdiag(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'05 Equipment Area',pg,tot); c.showPage(); pg+=1
    page13_equip_area(c, data, pg, tot); c.showPage(); pg+=1
    page14_apm(c, data, pg, tot); c.showPage(); pg+=1
    page15_meter(c, data, pg, tot); c.showPage(); pg+=1
    page16_acdb(c, data, pg, tot); c.showPage(); pg+=1

    _floor_plan_page(c, ea.get('floor_plan_b2',''),
        ea.get('floor_plan_b2_label','FLOOR PLAN\nOF EQUIPMENT AREA\n(BASEMENT 2)'),
        ea.get('floor_plan_b2_desc',''), '05 EQUIPMENT LOCATION', pg, tot,
        ls=True, img_name=ea.get('floor_plan_b2_name',''))
    c.showPage(); pg+=1

    _floor_plan_page(c, ea.get('floor_plan_b1',''),
        ea.get('floor_plan_b1_label','FLOOR PLAN\nOF EQUIPMENT AREA\n(BASEMENT 1)'),
        ea.get('floor_plan_b1_desc',''), '05 EQUIPMENT LOCATION', pg, tot,
        ls=True, img_name=ea.get('floor_plan_b1_name',''))
    c.showPage(); pg+=1

    # Dynamic rHUB + sub-equipment pages (3 sub-types each)
    for rhub_id in rhub_units:
        rhub_data = rhubs_data.get(rhub_id, {})
        _rhub_page(c, rhub_id, rhub_data, pg, tot); c.showPage(); pg+=1
        for slot, st_key, sso_key, acdb_key, meter_key in [
            (1, 'sub_type_1', 'sso',   'acdb_sub',  'meter_sub'),
            (2, 'sub_type_2', 'sso2',  'acdb_sub2', 'meter_sub2'),
            (3, 'sub_type_3', 'sso3',  'acdb_sub3', 'meter_sub3'),
        ]:
            sub_type = rhub_data.get(st_key, 'None' if slot > 1 else rhub_data.get('sub_type','SSO'))
            if sub_type == 'SSO' and rhub_data.get(sso_key):
                _sso_page(c, rhub_id, rhub_data.get(sso_key,{}), pg, tot); c.showPage(); pg+=1
            elif sub_type == 'ACDB' and rhub_data.get(acdb_key):
                _acdb_sub_page(c, rhub_id, rhub_data.get(acdb_key,{}), pg, tot); c.showPage(); pg+=1
            elif sub_type == 'Meter' and rhub_data.get(meter_key):
                _meter_sub_page(c, rhub_id, rhub_data.get(meter_key,{}), pg, tot); c.showPage(); pg+=1

    _divider_page(c,'06 ACCESS POINT / ANTENNA / EXTENDER',pg,tot); c.showPage(); pg+=1
    page26_ap_table(c, data, pg, tot); c.showPage(); pg+=1

    prru_data_dict = data.get('prru_units',{})
    for uid in prru_units_list:
        _prru_page(c, uid, prru_data_dict.get(uid,{}), pg, tot); c.showPage(); pg+=1

    _divider_page(c,'07 ELECTRICAL TAPPING SOURCE',pg,tot); c.showPage(); pg+=1
    extra_count, extra_pts = page45_elec(c, data, pg, tot); c.showPage(); pg+=1
    pg = _extra_power_tapping_pages(c, extra_pts, pg, tot)

    # Dynamic electrical floor plans (from dropdown selection)
    for fp in et.get('floor_plans', []):
        if fp.get('img') or fp.get('label'):
            _floor_plan_page(c, fp.get('img',''), fp.get('label','FLOOR PLAN\nOF POWER TAPPING\nSOURCE'),
                fp.get('desc',''), '07 ELECTRICAL TAPPING SOURCE', pg, tot, ls=True)
            c.showPage(); pg+=1

    # Fallback: old static keys if no dynamic floor plans
    if not et.get('floor_plans'):
        _floor_plan_page(c, et.get('floor_plan_b2',''),
            et.get('floor_plan_b2_label','FLOOR PLAN\nOF POWER TAPPING\nSOURCE (BASEMENT 2)'),
            et.get('floor_plan_b2_desc',''), '07 ELECTRICAL TAPPING SOURCE', pg, tot, ls=True)
        c.showPage(); pg+=1
        _floor_plan_page(c, et.get('floor_plan_b1',''),
            et.get('floor_plan_b1_label','FLOOR PLAN\nOF POWER TAPPING\nSOURCE (BASEMENT 1)'),
            et.get('floor_plan_b1_desc',''), '07 ELECTRICAL TAPPING SOURCE', pg, tot, ls=True)
        c.showPage(); pg+=1

    _divider_page(c,'08 TRANSMISSION TAPPING SOURCE',pg,tot); c.showPage(); pg+=1
    # Multiple FTB MDF pages
    extra_mdf_count, extra_mdfs = page49_ftb_mdf(c, data, pg, tot); c.showPage(); pg+=1
    for ftb in extra_mdfs:
        _dual_photo_page(c, ftb.get('heading','FTB in MDF Room'),
            ftb.get('outside',''), ftb.get('outside_name','Outside view'), ftb.get('outside_desc',''),
            ftb.get('inside',''),  ftb.get('inside_name','Inside view'),   ftb.get('inside_desc',''),
            'Location description', ftb.get('location', ftb.get('default_text','Please refer to Outdoor As-Built')),
            '08 TRANSMISSION TAPPING SOURCE (FTB)', pg, tot)
        c.showPage(); pg+=1
    # Multiple FTB Equipment pages
    extra_eq_count, extra_eqs = page50_ftb_equip(c, data, pg, tot); c.showPage(); pg+=1
    for ftb in extra_eqs:
        _dual_photo_page(c, ftb.get('heading','FTB in Equipment Area'),
            ftb.get('outside',''), ftb.get('outside_name','Outside view'), ftb.get('outside_desc',''),
            ftb.get('inside',''),  ftb.get('inside_name','Inside view'),   ftb.get('inside_desc',''),
            'Location description', ftb.get('location',''),
            '08 TRANSMISSION TAPPING SOURCE (FTB)', pg, tot)
        c.showPage(); pg+=1

    # Dynamic MDF floor plan pages (new list) — with custom heading in vertical label
    mdf_fps = tt.get('mdf_floor_plans', [])
    if mdf_fps:
        for mfp in mdf_fps:
            _floor_plan_page(c, mfp.get('img',''), mfp.get('label','FLOOR PLAN\nOF MDF'),
                mfp.get('desc',''), '08 TRANSMISSION TAPPING SOURCE', pg, tot, ls=True)
            c.showPage(); pg+=1
    else:
        # Fallback: legacy single MDF floor plan
        _floor_plan_page(c, tt.get('floor_plan_mdf',''),
            tt.get('floor_plan_mdf_label','FLOOR PLAN\nOF MDF'),
            tt.get('floor_plan_mdf_desc',''), '08 TRANSMISSION TAPPING SOURCE', pg, tot,
            ls=True, img_name=tt.get('floor_plan_mdf_name',''))
        c.showPage(); pg+=1

    _divider_page(c,'09 INSTALLED MATERIAL LIST',pg,tot); c.showPage(); pg+=1
    pg = page53_material(c, data, pg, tot); c.showPage(); pg+=1
    _divider_page(c,'10 ANNEX',pg,tot); c.showPage(); pg+=1

    # Multiple PE endorsements — with custom headings
    pe_list = ann.get('pe_endorsements', [])
    if not pe_list:
        pe_list = [{'img': ann.get('pe_endorsement',''), 'heading': 'PE ENDORSEMENT'}]
    for pe in pe_list:
        img = pe.get('img','') if isinstance(pe, dict) else pe
        heading = pe.get('heading','PE ENDORSEMENT') if isinstance(pe, dict) else 'PE ENDORSEMENT'
        _endorsement_page(c, heading, img, pg, tot); c.showPage(); pg+=1

    # Multiple SLD endorsements — with custom headings
    sld_list = ann.get('sld_endorsements', [])
    if not sld_list:
        sld_list = [{'img': ann.get('sld_endorsement',''), 'heading': 'SLD ENDORSEMENT'}]
    for sld in sld_list:
        img = sld.get('img','') if isinstance(sld, dict) else sld
        heading = sld.get('heading','SLD ENDORSEMENT') if isinstance(sld, dict) else 'SLD ENDORSEMENT'
        _endorsement_page(c, heading, img, pg, tot); c.showPage(); pg+=1

    # Dynamic annex floor plans (new approach: list of {key, img, label, desc})
    for fp in ann.get('floor_plans', []):
        _floor_plan_page(c, fp.get('img',''),
            fp.get('label','FLOOR PLAN'),
            fp.get('desc',''), '', pg, tot,
            ls=True)
        c.showPage(); pg+=1

    # Fallback for old static keys
    if not ann.get('floor_plans'):
        for key,vlabel_default in [
            ('fp_b2','FLOOR PLAN\n(BASEMENT 2)'),('fp_b1','FLOOR PLAN\n(BASEMENT 1)'),
            ('fp_l1','FLOOR PLAN\n(LEVEL 1)'),   ('fp_l2','FLOOR PLAN\n(LEVEL 2)'),
            ('fp_l3','FLOOR PLAN\n(LEVEL 3)'),   ('fp_l4','FLOOR PLAN\n(LEVEL 4)'),
        ]:
            _floor_plan_page(c, ann.get(key,''),
                ann.get(key+'_label', vlabel_default),
                ann.get(key+'_desc',''), '', pg, tot,
                ls=True, img_name=ann.get(key+'_name',''))
            c.showPage(); pg+=1

    page63_annex_table(c, data, pg, tot); c.showPage()
    c.save(); buf.seek(0); return buf



# EXCEL EXPORT — exactly matches reference AsBuilt_Report_Esplanade_Mall.xlsx
def build_excel(data):
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.styles.colors import Color as OXColor
        from openpyxl.utils import get_column_letter
        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.drawing.spreadsheet_drawing import TwoCellAnchor, AnchorMarker
    except ImportError:
        return None

    # ── Column letter → 1-based index
    def CN(s):
        n = 0
        for c in str(s).upper():
            n = n * 26 + (ord(c) - 64)
        return n

    # ── Style constants 
    BG3  = PatternFill('solid', fgColor='BDD7EE')   # light blue fill (theme:3)
    THIN = Side(style='thin')
    NO   = Side(style=None)
    BD_ALL  = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

    # Blue medium border for image boxes — theme:3, tint:0.4 (steel blue)
    BLUE_TINT = OXColor(theme=3, tint=0.39994506668294322)
    BLUE_MED  = Side(style='thick', color=BLUE_TINT)   # THICK border for clear page frame
    BD_BLUE   = Border(left=BLUE_MED, right=BLUE_MED, top=BLUE_MED, bottom=BLUE_MED)
    # Footer border: top/left/right = thin black, bottom = thick blue (matches reference)
    BD_FOOTER = Border(left=THIN, right=THIN, top=THIN, bottom=BLUE_MED)

    def _f(bold=False, sz=10, color='FF000000'):
        return Font(name='Arial', bold=bold, size=sz, color=color)

    def _al(h='left', v='center', wrap=True):
        return Alignment(horizontal=h, vertical=v, wrap_text=wrap)

    def _cm(ws, r1, c1, r2, c2, val='', bold=False, sz=10, color='FF000000',
            fill=None, h='left', v='center', wrap=True, border=None):
        """Write → format → merge (correct order to avoid MergedCell errors).
        When border is supplied, applies each side to ALL edge cells BEFORE merging
        so that right/bottom edges render correctly on multi-row/column merges."""
        c1n = CN(c1) if isinstance(c1, str) else c1
        c2n = CN(c2) if isinstance(c2, str) else c2
        # Apply border to every edge cell before the merge is created
        if border:
            for r in range(r1, r2 + 1):
                for c in range(c1n, c2n + 1):
                    is_l = (c == c1n); is_r = (c == c2n)
                    is_t = (r == r1);  is_b = (r == r2)
                    if not (is_l or is_r or is_t or is_b):
                        continue
                    try:
                        ec = ws.cell(r, c)
                        ex = ec.border
                        ec.border = Border(
                            left   = border.left   if is_l else (ex.left   or NO),
                            right  = border.right  if is_r else (ex.right  or NO),
                            top    = border.top    if is_t else (ex.top    or NO),
                            bottom = border.bottom if is_b else (ex.bottom or NO),
                        )
                    except AttributeError:
                        pass
        try:
            cell = ws.cell(row=r1, column=c1n, value=val)
        except AttributeError:
            return None
        cell.font      = _f(bold, sz, color)
        cell.alignment = _al(h, v, wrap)
        if fill: cell.fill = fill
        if r2 > r1 or c2n > c1n:
            try:
                ws.merge_cells(start_row=r1, start_column=c1n, end_row=r2, end_column=c2n)
            except Exception:
                pass
        return cell

    def _c(ws, row, col, val='', bold=False, sz=10, fill=None, h='left', v='center',
           wrap=True, border=None):
        cn = CN(col) if isinstance(col, str) else col
        try:
            cell = ws.cell(row=row, column=cn, value=val)
        except AttributeError:
            return None
        cell.font      = _f(bold, sz)
        cell.alignment = _al(h, v, wrap)
        if fill:   cell.fill   = fill
        if border: cell.border = border
        return cell

    # ── Blue border rectangle around image boxes 
    def _blue_box(ws, r1, c1_l, r2, c2_l, skip_right=False, skip_left=False,
                  skip_top=False, skip_bottom=False):
        """Draw medium blue border outline.
        skip_right/left/top/bottom=True omits that edge."""
        c1 = CN(c1_l) if isinstance(c1_l, str) else c1_l
        c2 = CN(c2_l) if isinstance(c2_l, str) else c2_l
        for r in range(r1, r2 + 1):
            for c in range(c1, c2 + 1):
                is_l = (c == c1); is_r = (c == c2)
                is_t = (r == r1); is_b = (r == r2)
                if not (is_l or is_r or is_t or is_b):
                    continue
                try:
                    cell = ws.cell(r, c)
                    ex   = cell.border
                    cell.border = Border(
                        left   = (ex.left   or NO) if (is_l and skip_left)   else (BLUE_MED if is_l else (ex.left   or NO)),
                        right  = (ex.right  or NO) if (is_r and skip_right)  else (BLUE_MED if is_r else (ex.right  or NO)),
                        top    = (ex.top    or NO) if (is_t and skip_top)    else (BLUE_MED if is_t else (ex.top    or NO)),
                        bottom = (ex.bottom or NO) if (is_b and skip_bottom) else (BLUE_MED if is_b else (ex.bottom or NO)),
                    )
                except AttributeError:
                    pass

    # ── Page breaks + per-page blue frames 
    def _page_frames(ws, break_rows, max_row, c1='C', c2='BE', skip_left=False):
        """Draw blue border frames per page section. Page-break Break objects are NOT added
        so the user can drag page breaks manually in Page Break Preview."""
        all_brks = sorted(set(break_rows))
        # Draw frame (no right border, optionally no left border)
        prev = 1
        for brk in all_brks + [max_row]:
            end = min(brk, max_row)
            if end >= prev:
                _blue_box(ws, prev, c1, end, c2, skip_right=True, skip_left=skip_left)
            prev = brk + 1

    # ── Embed base64 photo into cell range ────────────────────────────────────
    def _embed_photo(ws, r1, c1, r2, c2, b64_str):
        """Embed base64 image with inset padding so it never touches the blue border.
        r1,c1,r2,c2 are 1-based cell indices of the bounding box.
        Uses editAs='twoCell' so the image scales correctly on zoom.
        """
        if not b64_str:
            return
        try:
            import base64 as _b64
            from io import BytesIO as _BIO
            img_str = b64_str.split(',', 1)[1] if ',' in b64_str else b64_str
            img_bytes = _b64.b64decode(img_str)
            xl_img = XLImage(_BIO(img_bytes))
            # Inner padding: ~25000 EMU ≈ 0.7mm — image stays inside blue border
            PAD = 25000
            anchor = TwoCellAnchor(
                editAs='twoCell',   # both corners scale on zoom → proper zoom behaviour
                _from=AnchorMarker(col=c1 - 1, colOff=PAD, row=r1 - 1, rowOff=PAD),
                to=AnchorMarker(   col=c2 - 1, colOff=-PAD, row=r2 - 1, rowOff=-PAD))
            xl_img.anchor = anchor
            ws.add_image(xl_img)
        except Exception:
            pass

    # ── Page setup (footer with page numbers, paper size, scale) 
    def _page_setup(ws, scale=95, orientation='portrait', landscape=False,
                    print_cols='BH', max_row=959, first_page=1, zoom=64,
                    set_print_area=True):
        ws.page_setup.paperSize   = ws.PAPERSIZE_A4
        ws.page_setup.orientation = 'landscape' if landscape else 'portrait'
        ws.page_setup.scale       = scale
        ws.oddFooter.right.text = '&"Arial,Regular"Page &P of &N'
        ws.page_margins.left   = 0.1181102362204724
        ws.page_margins.right  = 0.1181102362204724
        ws.page_margins.top    = 0.7086614173228347
        ws.page_margins.bottom = 0.3937007874015748
        ws.page_margins.header = 0.1181102362204724
        ws.page_margins.footer = 0.1968503937007874
        ws.print_options.horizontalCentered = True
        if set_print_area:
            ws.print_area = f'$A$1:${print_cols}${max_row}'
        # Consecutive page numbering: set firstPageNumber so &P continues from prior sheet
        if first_page > 1:
            ws.page_setup.firstPageNumber = first_page
            ws.page_setup.useFirstPageNumber = True
        try:
            sv = ws.sheet_view
            sv.view = 'pageBreakPreview'
            sv.zoomScale = zoom
            sv.zoomScaleNormal = 70
            sv.zoomScalePageLayoutView = 85
        except Exception:
            pass

    def _set_wide_cols(ws, last_col='BL'):
        """Set cols B through last_col to width 13.0 — matches reference portrait sheets."""
        for ci in range(CN('B'), CN(last_col) + 1):
            ws.column_dimensions[get_column_letter(ci)].width = 13.0

    def _set_landscape_cols(ws, last_col='W'):
        """Set col A=4.77, B=9.22 — matches reference landscape sheets (C-last_col use defaultColWidth)."""
        ws.column_dimensions['A'].width = 4.77734375
        ws.column_dimensions['B'].width = 9.21875

    def _apply_col_layout(ws, narrow_end_col=2, last_col=16384):
        """Mirror reference col structure: A-narrow_end collapsed, rest tiny-default.
        Columns 2-26 (B-Z) collapsed as outline group (hidden) — creates grey area
        to right of page boundary in Page Break Preview, exactly like the reference."""
        from openpyxl.worksheet.dimensions import ColumnDimension
        # Col A = 1.77 narrow
        ws.column_dimensions['A'].width = 1.77734375
        # Cols B-Z: 1.77 + collapsed (outline level 1 = hidden group)
        for ci in range(2, 27):           # B=2 … Z=26
            col_letter = get_column_letter(ci)
            cd = ws.column_dimensions[col_letter]
            cd.width = 1.77734375
            cd.collapsed = True
            cd.outlineLevel = 1
        # Col AA (27) = 1.77 narrow, visible
        ws.column_dimensions['AA'].width = 1.77734375
        # Col AB (28): 1.77 collapsed
        cd = ws.column_dimensions['AB']
        cd.width = 1.77734375
        cd.collapsed = True
        cd.outlineLevel = 1
        # Inject a catch-all col entry min=29 max=16384 width=1.77 — matches reference XML exactly
        # (openpyxl won't write this via column_dimensions so we patch it post-save via XML)
        # For now, setting defaultColWidth is equivalent
        ws.sheet_format.defaultColWidth = 1.77734375

    # ── Extract data 
    gi    = data.get('gen_info', {})
    si    = gi.get('site_info', {})
    ai_g  = gi.get('access_info', {})
    pi_d  = gi.get('power_info', {})
    ti    = gi.get('trans_info', {})
    ea    = data.get('equipment_area', {})
    ea_ai = ea.get('access_info', {})
    ea_mdf= ea.get('mdf_info', {})
    ann   = data.get('annex', {})
    et    = data.get('elec_tapping', {})
    tt    = data.get('trans_tapping', {})
    mat   = data.get('material_list', {})

    def _v(key, fb=''):
        return str(data.get(key) or si.get(key) or fb)

    wb = openpyxl.Workbook()

    # SHEET 01-04
    ws = wb.active
    ws.title = '01 - 04'
    ws.sheet_format.defaultColWidth = 1.77734375   # ← exact match reference
    for col in ['A','B','AA','AB','AC']: ws.column_dimensions[col].width = 1.77734375
    for i in range(1, 960): ws.row_dimensions[i].height = 9.0
    _page_setup(ws, scale=95, print_cols='BH', max_row=959)
    # _apply_col_layout removed — reference has no grouped/collapsed columns

    # Cover title — centred across full page width A→BG
    _cm(ws, 7,'C', 9,'BG', 'AS-BUILT', bold=True, sz=26, h='center', v='center')
    _cm(ws, 10,'C', 12,'BG', 'OF SIMBA INBUILDING COVERAGE PROJECT', sz=18, h='center', v='center')

    # Cover photo box — full page width (C to BG matches the page frame right border)
    _blue_box(ws, 19,'C', 55,'BG')
    _cm(ws, 19,'C', 55,'BG', '')
    _embed_photo(ws, 19, CN('C'), 55, CN('BG'), data.get('cover_image',''))

    # Cover fields — exact reference row numbers (verified against reference xlsx)
    for row, lbl, key in [(58,'eNodeB ID','enodeb_id'),(62,'Site Code','site_code'),
                           (66,'Site Name','site_name'),(70,'Site Address','site_address')]:
        _cm(ws, row,'I', row+2,'U', lbl, bold=True, sz=18, h='left',   v='center')
        _cm(ws, row,'V', row+2,'V', ':',  bold=True, sz=11, h='center', v='center')
        _cm(ws, row,'W', row+2,'BE',_v(key), bold=True, sz=14, h='left', v='center')

    # Meta fields — exact reference rows
    meta = [(74,'Revision','revision','AK'),(77,'Prepared By ','prepared_by','BE'),
            (80,'Checked By','checked_by','BE'),(83,'Approved By','approved_by','BE')]
    for row, lbl, key, ec in meta:
        _cm(ws, row,'I', row+1,'U', lbl, sz=16)
        _cm(ws, row,'V', row+1,'V', ':', bold=True, sz=10, h='center')
        _cm(ws, row,'W', row+1,ec,  str(data.get(key,'')), sz=14)

    # (grey area to the right of the page border is automatic via pageBreakPreview view)

    # Change Record
    _cm(ws, 95,'E', 96,'Z', 'DOCUMENT CHANGE RECORD', bold=True, sz=12)
    _cm(ws, 98,'E',100,'J',  'Revison ',      bold=True, sz=11, fill=BG3, border=BD_ALL)
    _cm(ws, 98,'K',100,'R',  'Release Date ', bold=True, sz=11, fill=BG3, border=BD_ALL)
    _cm(ws, 98,'S',100,'BC', 'Changes',       bold=True, sz=11, fill=BG3, border=BD_ALL)

    crs = data.get('change_records', [])
    for i in range(6):
        r  = 101 + i * 3
        rv = str(crs[i].get('revision',''))    if i < len(crs) else ''
        dt = str(crs[i].get('release_date',''))if i < len(crs) else ''
        ch = str(crs[i].get('changes',''))     if i < len(crs) else ''
        _cm(ws,r,'E',r+2,'J',  rv, sz=11, border=BD_ALL, wrap=True)
        _cm(ws,r,'K',r+2,'R',  dt, sz=11, border=BD_ALL, wrap=True)
        _cm(ws,r,'S',r+2,'BC', ch, sz=11, border=BD_ALL, wrap=True)

    # Signature blocks
    sigs  = data.get('prepared_signatures', [])
    cksigs= data.get('checked_signatures',  [])
    pname = sigs[0].get('name','')   if sigs   else str(data.get('prepared_by',''))
    pdate = sigs[0].get('date','')   if sigs   else ''
    # Verified by — first entry; fall back to simple checked_by field if no sig rows added
    vname  = cksigs[0].get('name','') if cksigs else str(data.get('checked_by',''))
    vdate  = cksigs[0].get('date','') if cksigs else ''
    # Verified by — second entry (if provided)
    vname2 = cksigs[1].get('name','') if len(cksigs) > 1 else ''
    vdate2 = cksigs[1].get('date','') if len(cksigs) > 1 else ''

    _cm(ws,126,'E',128,'BC','Prepared by: Dynamic Communication.Pte.Ltd',bold=True,sz=12)
    _cm(ws,129,'E',131,'J', 'Name: ',sz=12); _cm(ws,129,'K',131,'AD',pname,sz=12)
    _cm(ws,129,'AE',131,'AK','Signature:',sz=12)
    _cm(ws,132,'E',134,'J', 'Date:',sz=12);  _cm(ws,132,'K',134,'AD',pdate,sz=12)

    _cm(ws,136,'E',138,'AG','Verified by: Dynamic Communication.Pte.Ltd',bold=True,sz=12)
    _cm(ws,139,'E',141,'J', 'Name: ',sz=12); _cm(ws,139,'K',141,'AD',vname,sz=12)
    _cm(ws,139,'AE',141,'AK','Signature:',sz=12)
    _cm(ws,142,'E',144,'J', 'Date:',sz=12);  _cm(ws,142,'K',144,'AD',vdate,sz=12)
    # Second Verified by entry (if user added one)
    if vname2 or vdate2:
        _cm(ws,145,'E',147,'AG','Verified by (2): Dynamic Communication.Pte.Ltd',bold=True,sz=12)
        _cm(ws,148,'E',150,'J', 'Name: ',sz=12); _cm(ws,148,'K',150,'AD',vname2,sz=12)
        _cm(ws,148,'AE',150,'AK','Signature:',sz=12)
        _cm(ws,151,'E',153,'J', 'Date:',sz=12);  _cm(ws,151,'K',153,'AD',vdate2,sz=12)

    for base_r in [146, 156]:
        _cm(ws,base_r,'E',  base_r+2,'AG','Checked by:  SIMBA Telecom Pte.Ltd.',bold=True,sz=12)
        _cm(ws,base_r+3,'E',base_r+5,'J','Name: ',sz=12)
        _cm(ws,base_r+3,'K',base_r+5,'AD','',sz=12)
        _cm(ws,base_r+3,'AE',base_r+5,'AK','Signature:',sz=12)
        _cm(ws,base_r+6,'E',base_r+8,'J','Date:',sz=12)
        _cm(ws,base_r+6,'K',base_r+8,'AD','',sz=12)

    # Content / TOC — bigger boxes, wider text (E→BE), 7-row spacing
    _cm(ws,183,'E',185,'P','CONTENT',bold=True,sz=20)
    def_content = ['GENERAL INFORMATION','BUILDING LOCATION MAP','CPRI CONNECTION SUMMARY',
                   'SYSTEM DIAGRAM','EQUIPMENT AREA','ACCESS POINT / ANTENNA / EXTENDER',
                   'ELECTRICAL TAPPING SOURCE','TRANSMISSION TAPPING SOURCE',
                   'INSTALLED MATERIAL LIST','ANNEX']
    for idx, item in enumerate(data.get('content_items', def_content)):
        r = 188 + idx * 7                            # 7-row spacing (was 5)
        _cm(ws,r,'E',r+4,'H', f'{idx+1:02d})', bold=True, sz=16, h='center', v='center')
        _cm(ws,r,'I',r+4,'BE',item,            bold=True, sz=16, v='center')  # full width

    # ── Background page-number watermark helper 
    def _watermark(ws, row, col_start, col_end, number_text):
        """Large light-gray page number centered as watermark. Font 80, 14-row span."""
        GRAY = 'FFD0D0D0'
        cell = ws.cell(row=row, column=CN(col_start) if isinstance(col_start,str) else col_start,
                       value=number_text)
        cell.font      = Font(name='Arial', bold=True, size=80, color=GRAY)
        cell.alignment = Alignment(horizontal='center', vertical='center')
        try:
            ws.merge_cells(start_row=row, start_column=CN(col_start) if isinstance(col_start,str) else col_start,
                           end_row=row+13,  end_column=CN(col_end) if isinstance(col_end,str) else col_end)
        except Exception: pass

    # ── Page number watermarks REMOVED (grey watermarks removed per user request) ──
    # Only black section heading text remains on divider pages

    # ── PAGE 1: GENERAL INFORMATION (rows 305-440) 
    _cm(ws,305,'E',307,'BC','01 GENERAL INFORMATION',bold=True,sz=24,h='center',v='center')
    # (section watermark removed — page number watermark placed above)
    _cm(ws,359,'E',361,'AC','GENERAL INFORMATION',   bold=True,sz=17)
    _cm(ws,364,'E',366,'Z', '1. SITE INFORMATION',   bold=True,sz=14)

    enodeb=_v('enodeb_id'); scode=_v('site_code'); sname=_v('site_name'); saddr=_v('site_address')

    def _trow(r1,r2,lbl,val,lbl2=None,val2=None):
        _cm(ws,r1,'E',r2,'P', lbl,  sz=12, fill=BG3, border=BD_ALL, wrap=True)
        if lbl2 and val2 is not None:
            _cm(ws,r1,'Q',r2,'AH',val,  sz=12, border=BD_ALL, wrap=True)
            _cm(ws,r1,'AI',r2,'AP',lbl2,sz=12, fill=BG3, border=BD_ALL)
            _cm(ws,r1,'AQ',r2,'BC',val2,sz=12, border=BD_ALL, wrap=True)
        else:
            _cm(ws,r1,'Q',r2,'BC',val, sz=12, border=BD_ALL, wrap=True)

    _trow(367,369,'eNodeB ID',enodeb,'Site Code',scode)
    _trow(370,372,'Site Name', sname)
    _trow(373,375,'SiteAddress',saddr)
    _trow(376,378,'Cluster Name',str(si.get('cluster_name','')))
    _trow(379,381,'Number of floors',str(si.get('num_floors','')))
    _cm(ws,382,'E',384,'P',  'GPS Coordinates ',         sz=12,fill=BG3,border=BD_ALL)
    _cm(ws,382,'Q',384,'X',  'Latitude ',                sz=12,fill=BG3,border=BD_ALL)
    _cm(ws,382,'Y',384,'AH', str(si.get('latitude','')), sz=12,border=BD_ALL)
    _cm(ws,382,'AI',384,'AP','Longtitude',                sz=12,fill=BG3,border=BD_ALL)
    _cm(ws,382,'AQ',384,'BC',str(si.get('longitude','')),sz=12,border=BD_ALL)

    _cm(ws,387,'E',389,'AD','2. SITE ACCESS INFORMATION',bold=True,sz=14)
    bo_name  = str(ai_g.get('bo_pic_name',''))
    bo_tel   = str(ai_g.get('bo_pic_tel',''))
    bo_email = str(ai_g.get('bo_pic_email',''))
    fcc_loc  = str(ai_g.get('fcc_location',''))
    fcc_ef   = str(ai_g.get('fcc_email','N/A'))
    fcc_tel  = str(ai_g.get('fcc_tel','N/A'))

    _cm(ws,390,'E',395,'P',  'BO PIC Contact ',sz=12,fill=BG3,border=BD_ALL,v='center')
    _cm(ws,390,'Q',392,'X',  'Name:',   sz=12,border=BD_ALL)
    _cm(ws,390,'Y',392,'AH', bo_name,  sz=12,border=BD_ALL)
    _cm(ws,390,'AI',392,'BC','Email/Fax:',sz=12,border=BD_ALL)
    _cm(ws,393,'Q',395,'X',  'Tel:',    sz=12,border=BD_ALL)
    _cm(ws,393,'Y',395,'AH', bo_tel,   sz=11,border=BD_ALL)
    _cm(ws,393,'AI',395,'BC',bo_email, sz=11,border=BD_ALL,wrap=True)
    _cm(ws,396,'E',399,'P',  'FCC Info.',sz=12,fill=BG3,border=BD_ALL,v='center')
    _cm(ws,396,'Q',399,'X',  'Location:',sz=12,border=BD_ALL)
    _cm(ws,396,'Y',399,'AP', fcc_loc,  sz=10,border=BD_ALL,wrap=True)
    _cm(ws,396,'AQ',397,'AW','Email/Fax:',sz=12,border=BD_ALL)
    _cm(ws,396,'AX',397,'BC',fcc_ef,   sz=12,border=BD_ALL)
    _cm(ws,398,'AQ',399,'AW','Tel:',    sz=12,border=BD_ALL)
    _cm(ws,398,'AX',399,'BC',fcc_tel,  sz=12,border=BD_ALL)

    _cm(ws,402,'E',404,'AN','3. MAIN AC POWER SOURCE INFORMATION',bold=True,sz=14)
    _cm(ws,405,'E',409,'P', 'Switch Room Location/Tapping Source',sz=12,fill=BG3,border=BD_ALL,wrap=True)
    _cm(ws,405,'Q',409,'BC',str(pi_d.get('switch_room','')),      sz=12,border=BD_ALL,wrap=True)
    _cm(ws,410,'E',413,'P', 'Power Requirement ',                  sz=12,fill=BG3,border=BD_ALL)
    _cm(ws,410,'Q',413,'BC',str(pi_d.get('power_req','')),         sz=12,border=BD_ALL)

    _cm(ws,416,'E',418,'AN','4. TRANSMISSION SOURCE INFORMATION',bold=True,sz=14)
    _cm(ws,419,'E',423,'P', 'MDF room or NLT/OpenNet FTB Location',       sz=12,fill=BG3,border=BD_ALL,wrap=True)
    _cm(ws,419,'Q',423,'BC',str(ti.get('mdf_ftb','')),                    sz=12,border=BD_ALL,wrap=True)
    _cm(ws,424,'E',428,'P', 'Installed Fiber Termination Box FTB Location',sz=12,fill=BG3,border=BD_ALL,wrap=True)
    _cm(ws,424,'Q',428,'BC',str(ti.get('installed_ftb','')),               sz=12,border=BD_ALL,wrap=True)

    _cm(ws,438,'E',440,'BC','01 GENERAL INFORMATION',bold=True,sz=17,h='center',v='center',border=BD_FOOTER)

    # ── PAGE 2: BUILDING LOCATION MAP (rows 481-616) — exact reference layout ─
    _cm(ws,481,'E',483,'BC','02 BUILDING LOCATION MAP',bold=True,sz=24,h='center',v='center')
    # Image box: C545:BE575 (exact reference merged-cell range)
    _blue_box(ws,545,'C',575,'BE')
    _cm(ws,545,'C',575,'BE','')
    _embed_photo(ws,545,CN('C'),575,CN('BE'), data.get('map_image',''))
    _cm(ws,614,'E',616,'BC','02 BUILDING LOCATION MAP',bold=True,sz=17,h='center',v='center',border=BD_FOOTER)

    # ── PAGE 3: CPRI CONNECTION SUMMARY (rows 657-783) 
    _cm(ws,657,'E',659,'BC','03 CPRI CONNECTION SUMMARY',bold=True,sz=24,h='center',v='center')
    # (section watermark removed — page number watermark placed above)
    # CPRI remapped to E:BC — no page overflow
    _cm(ws,705,'E',707,'BC','Summary of CPRI Link Connection',sz=14,fill=BG3,border=BD_ALL,h='center')
    for sc,ec,lbl in [('E','J','BBU\n(slot-port)'),('K','N','rHUB\nID'),('O','R','rHUB\nPort'),
                       ('S','V','pRRU\nID'),('W','Z','pRRU\nSRN'),('AA','AF','pRRU\nModel'),
                       ('AG','AQ','Serial number of pRRU'),('AR','BC','pRRu Location')]:
        _cm(ws,708,sc,710,ec,lbl,sz=11,fill=BG3,border=BD_ALL,h='center',v='center',wrap=True)
    cpri_recs = data.get('cpri_records', [])
    for i,rec in enumerate(cpri_recs):
        r = 711 + i*3
        for sc,ec,key,center in [('E','J','bbu',True),('K','N','rhub_id',True),
                                   ('O','R','rhub_port',True),('S','V','prru_id',True),
                                   ('W','Z','prru_srn',True),('AA','AF','prru_model',True),
                                   ('AG','AQ','serial',False),('AR','BC','location',False)]:
            _cm(ws,r,sc,r+2,ec,str(rec.get(key,'')),sz=11,border=BD_ALL,
                h='center' if center else 'left',v='center',wrap=True)
    _cm(ws,781,'E',783,'BC','03 CPRI CONNECTION SUMMARY',bold=True,sz=17,h='center',v='center',border=BD_FOOTER)

    # ── PAGE 4: SYSTEM DIAGRAM (rows 826-959) 
    _cm(ws,826,'E',828,'BC','04 SYSTEM DIAGRAM',bold=True,sz=24,h='center',v='center')
    # (section watermark removed — page number watermark placed above)
    _blue_box(ws,874,'C',954,'BE')
    _cm(ws,874,'C',954,'BE','')
    _embed_photo(ws,874,CN('C'),954,CN('BE'), data.get('system_diagram',''))
    _cm(ws,957,'E',959,'BC','04 SYSTEM DIAGRAM',bold=True,sz=17,h='center',v='center',border=BD_FOOTER)

    # ── Page breaks + blue frames for 01-04 
    # Frame: col A (left edge, no gap) → col BG (right, so all content C-BE is inset)
    _page_frames(ws, [89,176,264,352,440,528,616,702,783,871], 959, 'A', 'BG')

    # SHEET 05 Main Equip.
    ws5 = wb.create_sheet('05 Main Equip.')
    ws5.sheet_format.defaultColWidth = 1.77734375
    ws5.column_dimensions['A'].width = 1.77734375
    for i in range(1,450): ws5.row_dimensions[i].height = 9.0
    _page_setup(ws5, scale=96, print_cols='BG', max_row=440, first_page=12)
    # _apply_col_layout removed — reference has no grouped/collapsed columns

    _cm(ws5,41,'E',43,'BC','05 Equipment Area',bold=True,sz=24,h='center',v='center')

    # "Equipment Area" heading at top of page 2 — plain bold text, no border/fill
    _cm(ws5,91,'E',93,'BC','Equipment Area',bold=True,sz=20,h='center',v='center')

    # Equipment area main photo box (rows 99-129) — BLUE border
    _blue_box(ws5,99,'C',129,'BE')
    _cm(ws5,99,'C',129,'BE','')
    _embed_photo(ws5,99,CN('C'),129,CN('BE'), ea.get('site_photo',''))

    # Description + access info — exact reference row positions
    _cm(ws5,133,'E',135,'X', 'Equipment location description:',sz=12)
    _cm(ws5,136,'E',138,'BC',str(ea.get('location_desc','')),sz=11,border=BD_ALL,wrap=True)
    _cm(ws5,141,'E',142,'V', 'Equipment area access info.:',sz=12)

    for sc,ec,lbl in [('O','W','Contact Person'),('X','AE','Contact'),
                       ('AF','AP','Any key required?'),('AQ','BC','Where to draw the keys?')]:
        _cm(ws5,146,sc,148,ec,lbl,sz=11,fill=BG3,border=BD_ALL,h='center',v='center',wrap=True)
    for row in [149,152]:
        lbl  = 'Office hour' if row==149 else 'After office hour'
        kp   = 'office_'    if row==149 else 'after_'
        _cm(ws5,row,'E',row+2,'N', lbl,                              sz=11,fill=BG3,border=BD_ALL,h='center')
        _cm(ws5,row,'O',row+2,'W', str(ea_ai.get(kp+'contact','')), sz=10,border=BD_ALL,wrap=True)
        _cm(ws5,row,'X',row+2,'AE',str(ea_ai.get(kp+'tel','')),     sz=10,border=BD_ALL)
        _cm(ws5,row,'AF',row+2,'AP',str(ea_ai.get(kp+'key','')),    sz=10,border=BD_ALL)
        _cm(ws5,row,'AQ',row+2,'BC',str(ea_ai.get(kp+'where','')),  sz=10,border=BD_ALL,wrap=True)

    _cm(ws5,157,'E',158,'S','MDF room access info.:',sz=12)
    for sc,ec,lbl in [('O','W','Contact Person'),('X','AE','Contact'),
                       ('AF','AP','Any key required?'),('AQ','BC','Where to draw the keys?')]:
        _cm(ws5,160,sc,162,ec,lbl,sz=11,fill=BG3,border=BD_ALL,h='center',v='center',wrap=True)
    for row in [163,166]:
        lbl = 'Office hour' if row==163 else 'After office hour'
        kp  = 'office_'    if row==163 else 'after_'
        _cm(ws5,row,'E',row+2,'N', lbl,                               sz=11,fill=BG3,border=BD_ALL,h='center')
        _cm(ws5,row,'O',row+2,'W', str(ea_mdf.get(kp+'contact','')), sz=10,border=BD_ALL,wrap=True)
        _cm(ws5,row,'X',row+2,'AE',str(ea_mdf.get(kp+'tel','')),     sz=10,border=BD_ALL)
        _cm(ws5,row,'AF',row+2,'AP',str(ea_mdf.get(kp+'key','')),    sz=10,border=BD_ALL)
        _cm(ws5,row,'AQ',row+2,'BC',str(ea_mdf.get(kp+'where','')),  sz=10,border=BD_ALL,wrap=True)

    _cm(ws5,174,'E',176,'BC','05 EQUIPMENT LOCATION',bold=True,sz=17,h='center',border=BD_FOOTER)

    # APM / OMB section heading
    _cm(ws5,183,'E',185,'BC','APM / OMB (Optical Main Box)',bold=True,sz=17,h='center')

    # APM photo boxes — separate BLUE borders for left and right photos
    _blue_box(ws5,187,'E',234,'AC')   # left APM photo border
    _blue_box(ws5,187,'AE',234,'BC')  # right APM photo border
    _cm(ws5,187,'E',234,'AC','')
    _cm(ws5,187,'AE',234,'BC','')
    _embed_photo(ws5,189,CN('E'),232,CN('AC'), ea.get('apm_outside',''))
    _embed_photo(ws5,189,CN('AE'),232,CN('BC'), ea.get('apm_inside',''))
    apm_out_lbl = ea.get('apm_outside_name','OMB with outside view')
    apm_in_lbl  = ea.get('apm_inside_name', 'OMB with inside view')
    _cm(ws5,233,'E',234,'AC', apm_out_lbl, sz=11, h='center', v='center')
    _cm(ws5,233,'AE',234,'BC',apm_in_lbl,  sz=11, h='center', v='center')
    _cm(ws5,241,'E',243,'BC','Installed OMB location description:',sz=12)
    _cm(ws5,245,'E',247,'BC',str(ea.get('apm_location','')),sz=12,border=BD_ALL,wrap=True)
    _cm(ws5,262,'E',264,'BC','05 EQUIPMENT LOCATION',bold=True,sz=17,h='center',border=BD_FOOTER)

    # Meter Box section heading
    _cm(ws5,271,'E',273,'BC','Meter Box',bold=True,sz=17,h='center')

    # Meter Box photo boxes — separate BLUE borders for left and right photos
    _blue_box(ws5,275,'E',322,'AC')   # left Meter photo border
    _blue_box(ws5,275,'AE',322,'BC')  # right Meter photo border
    _cm(ws5,275,'E',322,'AC','')
    _cm(ws5,275,'AE',322,'BC','')
    _embed_photo(ws5,276,CN('E'),318,CN('AC'), ea.get('meter_outside',''))
    _embed_photo(ws5,276,CN('AE'),318,CN('BC'), ea.get('meter_inside',''))
    _cm(ws5,319,'E',320,'AC',str(ea.get('meter_outside_name','Meter Box with outside view')),sz=11,h='center',v='center')
    _cm(ws5,319,'AE',320,'BC',str(ea.get('meter_inside_name','Meter Box with inside view')),sz=11,h='center',v='center')
    _cm(ws5,324,'E',325,'BC','Meter Box location:',sz=12)
    _cm(ws5,327,'E',329,'BC',str(ea.get('meter_location','')),sz=12,border=BD_ALL,wrap=True)
    _cm(ws5,350,'E',352,'BC','05 EQUIPMENT LOCATION',bold=True,sz=17,h='center',border=BD_FOOTER)

    # ACDB section heading
    _cm(ws5,359,'E',361,'BC','ACDB (AC Distribution Box)',bold=True,sz=17,h='center')

    # ACDB photo boxes — separate BLUE borders for left and right photos
    _blue_box(ws5,363,'E',410,'AC')   # left ACDB photo border
    _blue_box(ws5,363,'AE',410,'BC')  # right ACDB photo border
    _cm(ws5,363,'E',410,'AC','')
    _cm(ws5,363,'AE',410,'BC','')
    _embed_photo(ws5,364,CN('E'),406,CN('AC'), ea.get('acdb_outside',''))
    _embed_photo(ws5,364,CN('AE'),406,CN('BC'), ea.get('acdb_inside',''))
    _cm(ws5,407,'E',408,'AC',str(ea.get('acdb_outside_name','ACDB with outside view')),sz=11,h='center',v='center')
    _cm(ws5,407,'AE',408,'BC',str(ea.get('acdb_inside_name','ACDB with inside view')),sz=11,h='center',v='center')
    _cm(ws5,413,'E',414,'BC','ACDB location:',sz=12)
    _cm(ws5,416,'E',418,'BC',str(ea.get('acdb_location','')),sz=12,border=BD_ALL,wrap=True)

    _cm(ws5,436,'E',438,'BC','05 EQUIPMENT LOCATION',bold=True,sz=17,h='center',border=BD_FOOTER)

    # ── Page breaks + blue frames for 05 Main Equip — skip_left=True removes vertical line ─
    _page_frames(ws5, [88,176,264,352], 440, 'C', 'BE', skip_left=True)

    # ── Floor plan helper 
    def _fp_sheet(name, sections, scale=66):
        wsfp = wb.create_sheet(name)
        wsfp.sheet_format.defaultColWidth  = 9.21875   # exact reference col width (05/07 floor plans)
        wsfp.sheet_format.defaultRowHeight = 14.25     # exact reference row height
        wsfp.column_dimensions['A'].width  = 4.77734375
        wsfp.column_dimensions['B'].width  = 9.21875   # reference: only A and B explicit
        _fp_max_row = len(sections) * 58               # dynamic: each section = 58 rows
        for i in range(1, _fp_max_row + 10): wsfp.row_dimensions[i].height = 14.25
        _page_setup(wsfp, scale=scale, landscape=True, print_cols='W', max_row=_fp_max_row)
        # Floor plan landscape margins — exact values from reference file
        wsfp.page_margins.left   = 0.19685   # 5 mm
        wsfp.page_margins.right  = 0.19685
        wsfp.page_margins.top    = 0.3937    # 10 mm
        wsfp.page_margins.bottom = 0.19685
        wsfp.page_margins.header = 0.0       # no header gap (reference = 0)
        wsfp.page_margins.footer = 0.19685
        # Floor plan: pageBreakPreview gives blue print-area border + grey outside zone
        try:
            sv = wsfp.sheet_view
            sv.view = 'pageBreakPreview'
            sv.zoomScale = 75
            sv.zoomScaleNormal = 100
        except Exception: pass
        for i, sec in enumerate(sections):
            lbl     = sec[0]
            desc    = sec[1]
            img_b64 = sec[2] if len(sec) > 2 else ''
            img_name= sec[3] if len(sec) > 3 else lbl   # always show label as caption
            r1 = 1 + i*58; r2 = r1+57
            c = wsfp.cell(r1, 1, value=lbl)
            c.font = Font(name='Arial', bold=True, size=14); c.fill = BG3
            # rotation=255 = vertical stacked characters (matches reference exactly)
            c.alignment = Alignment(horizontal='center', vertical='center',
                                     wrap_text=True, text_rotation=255)
            wsfp.merge_cells(start_row=r1, start_column=1, end_row=r2, end_column=1)
            if img_b64:
                # Embed actual floor plan image (full height — no bottom label per user request)
                _cm(wsfp, r1, 2, r2, 23, '')
                _embed_photo(wsfp, r1, 2, r2, 23, img_b64)
            else:
                cb = wsfp.cell(r1, 2, value=desc)
                cb.font = Font(name='Arial', size=18, color='FF0000FF')
                cb.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
                wsfp.merge_cells(start_row=r1, start_column=2, end_row=r2, end_column=23)
        n_sec = len(sections)
        # Only add inter-section breaks — no trailing break after last section
        fp_breaks = [i*58 for i in range(1, n_sec)]
        fp_max = n_sec * 58
        # Row breaks not added — user can drag page breaks manually in Page Break Preview

    _fp_sheet('05 Floor plan of equipment area', [
        ('FLOOR PLAN OF EQUIPMENT AREA (BASEMENT 2)',
         'Please print the floor plan of the equipment area in here with indicating the equipment area clearly.',
         ea.get('floor_plan_b2', ''), ea.get('floor_plan_b2_name', 'Basement-2')),
        ('FLOOR PLAN OF EQUIPMENT AREA (BASEMENT 1)',
         'Please print the floor plan of the equipment area in here with indicating the equipment area clearly.',
         ea.get('floor_plan_b1', ''), ea.get('floor_plan_b1_name', 'Basement-1')),
    ])

    # SHEET 05 (rHUB)
    ws5r = wb.create_sheet('05 (rHUB)')
    ws5r.sheet_format.defaultColWidth = 1.77734375
    ws5r.column_dimensions['A'].width = 1.77734375
    rhub_units = data.get('rhub_units', [])
    rhubs_data = ea.get('rhubs', {})
    n_rh = len(rhub_units)   # only as many blocks as user actually added
    row_count_rh = max(1, n_rh) * 150 + 50
    for i in range(1, row_count_rh): ws5r.row_dimensions[i].height = 9.0
    _page_setup(ws5r, scale=95, print_cols='BG', max_row=max(1, n_rh)*150+10)
    # _apply_col_layout removed — reference has no grouped/collapsed columns
    # Override zoom to match reference (55%)
    try:
        sv5r = ws5r.sheet_view; sv5r.zoomScale = 55; sv5r.zoomScaleNormal = 70
    except Exception: pass
    # rHUB: center footer (override right-footer set by _page_setup)
    ws5r.oddFooter.right.text  = None
    ws5r.oddFooter.center.text = '&"Arial,Regular"Page &P of &N'

    RHUB_BLOCK = 150
    for ridx, rhub_id in enumerate(rhub_units):
        rd = rhubs_data.get(rhub_id, {})
        b  = 1 + ridx * RHUB_BLOCK

        # Heading — centred across page
        _cm(ws5r, b+2,'C', b+4,'BG', rd.get('heading_label', f'rHUB:    {rhub_id}'),
            bold=True, sz=17, h='center', v='center')

        # 3 photo boxes: outside (C:T), inside (V:AM), serial-scan (AO:BG)
        bh = 42   # box height in rows
        for box_c1, box_c2, photo_key, caption in [
            ('C',  'T',  'outside',      rd.get('outside_name','rHUB with outside view')),
            ('V',  'AM', 'inside',       rd.get('inside_name', 'rHUB with inside view')),
            ('AO', 'BG', 'serial_scan',  'Serial number scan'),
        ]:
            _blue_box(ws5r, b+6, box_c1, b+6+bh, box_c2)
            _cm(ws5r,  b+6, box_c1, b+6+bh, box_c2, '')
            _embed_photo(ws5r, b+6, CN(box_c1), b+6+bh, CN(box_c2), rd.get(photo_key,''))
            _cm(ws5r, b+6+bh+1, box_c1, b+6+bh+2, box_c2, caption, sz=11, h='center', v='center')

        # Serial number text below serial scan box (3rd box = AO:BG)
        _cm(ws5r, b+6+bh+3, 'AO', b+6+bh+4, 'BG', str(rd.get('serial','')), sz=11, h='center')

        # Description label + box — centred
        desc_row = b+6+bh+6
        _cm(ws5r, desc_row,   'C', desc_row+1,   'BG',
            'Installed rHUB location description:', sz=12)
        _cm(ws5r, desc_row+2, 'C', desc_row+4, 'BG',
            str(rd.get('location','')), sz=11, border=BD_ALL, wrap=True)

        # Footer label
        _cm(ws5r, b+71,'E', b+73,'BC','05 EQUIPMENT LOCATION', bold=True, sz=17, h='center', border=BD_FOOTER)

        # ── Second half of block: SSO / ACDB / Meter content (rows b+74 to b+149) ──
        b2 = b + 74   # start row of second-half page
        sub_type = rd.get('sub_type', 'SSO')
        if sub_type == 'ACDB':
            sub_data    = rd.get('acdb_sub', {})
            sub_heading = sub_data.get('heading_label', f'ACDB of rHUB:    {rhub_id}')
            sub_desc_lbl = 'Installed ACDB location description:'
            ph1_key = 'outside'; ph2_key = 'inside'
            lbl1_key = 'outside_name'; lbl2_key = 'inside_name'
            lbl1_def = 'ACDB with outside view'; lbl2_def = 'ACDB with inside view'
        elif sub_type == 'Meter':
            sub_data    = rd.get('meter_sub', {})
            sub_heading = sub_data.get('heading_label', f'Meter Box of rHUB:    {rhub_id}')
            sub_desc_lbl = 'Installed Meter Box location description:'
            ph1_key = 'outside'; ph2_key = 'inside'
            lbl1_key = 'outside_name'; lbl2_key = 'inside_name'
            lbl1_def = 'Meter Box with outside view'; lbl2_def = 'Meter Box with inside view'
        else:  # default SSO
            sub_data    = rd.get('sso', {})
            sub_heading = sub_data.get('heading_label', f'SSO of rHUB:    {rhub_id}')
            sub_desc_lbl = 'Installed SSO location description:'
            ph1_key = 'outside'; ph2_key = 'near'
            lbl1_key = 'outside_name'; lbl2_key = 'near_name'
            lbl1_def = 'SSO outside view'; lbl2_def = 'SSO near view'

        if sub_data or sub_type in ('SSO', 'ACDB', 'Meter'):
            _cm(ws5r, b2+2, 'C', b2+4, 'BG', sub_heading,
                bold=True, sz=17, h='center', v='center')
            # Left photo box
            sbh = 42
            _blue_box(ws5r, b2+7, 'E', b2+7+sbh, 'AC')
            _cm(ws5r,  b2+7, 'E', b2+7+sbh, 'AC', '')
            _embed_photo(ws5r, b2+7, CN('E'), b2+7+sbh, CN('AC'),
                         sub_data.get(ph1_key, ''))
            _cm(ws5r, b2+7+sbh+1, 'E', b2+7+sbh+2, 'AC',
                sub_data.get(lbl1_key, lbl1_def), sz=11, h='center', v='center')
            # Right photo box
            _blue_box(ws5r, b2+7, 'AE', b2+7+sbh, 'BC')
            _cm(ws5r,  b2+7, 'AE', b2+7+sbh, 'BC', '')
            _embed_photo(ws5r, b2+7, CN('AE'), b2+7+sbh, CN('BC'),
                         sub_data.get(ph2_key, ''))
            _cm(ws5r, b2+7+sbh+1, 'AE', b2+7+sbh+2, 'BC',
                sub_data.get(lbl2_key, lbl2_def), sz=11, h='center', v='center')
            # Description
            sdesc_row = b2 + 7 + sbh + 5   # b2+54
            _cm(ws5r, sdesc_row, 'C', sdesc_row+1, 'BG', sub_desc_lbl, sz=12)
            _cm(ws5r, sdesc_row+3, 'C', sdesc_row+5, 'BG',
                str(sub_data.get('location', '')), sz=11, border=BD_ALL, wrap=True)
            # Footer — last 3 rows of second-half block (b2+73 to b2+75 = rows 148-150 for block 1)
            _cm(ws5r, b2+73, 'E', b2+75, 'BC', '05 EQUIPMENT LOCATION',
                bold=True, sz=17, h='center', border=BD_FOOTER)

    # ── Page breaks + blue frames for 05 (rHUB) — 2 pages per rHUB block ──────
    max_rhub_row = max(1, n_rh) * RHUB_BLOCK if n_rh > 0 else 10
    rhub_breaks  = []
    for ri in range(n_rh):
        base = 1 + ri * RHUB_BLOCK
        rhub_breaks.append(base + 73)   # mid-block page break (row 74 of block)
        rhub_breaks.append(base + 149)  # end-of-block page break
    _page_frames(ws5r, rhub_breaks, max_rhub_row, 'A', 'BG', skip_left=True)

    # SHEET 06 (Sum of Ant.)
    ws6s = wb.create_sheet('06 (Sum of Ant.)')
    ws6s.sheet_format.defaultColWidth = 1.77734375
    ws6s.column_dimensions['A'].width = 1.77734375
    for i in range(1,180): ws6s.row_dimensions[i].height = 9.0
    _page_setup(ws6s, scale=96, print_cols='BG', max_row=178)
    # _apply_col_layout removed — reference has no grouped/collapsed columns

    _cm(ws6s,41,'E',43,'BC','06 ACCESS POINT / ANTENNA / EXTENDER',bold=True,sz=22,h='center')

    ap_rows = data.get('ap_summary', [])
    # Use explicitly saved column list from frontend; fall back to value detection
    _AP_COL_LABELS6 = {'rhub':'rHUB','prru':'pRRU','mimo':'MIMO Antenna','siso':'SISO','rru':'RRU'}
    _all_ap_keys = ['rhub','prru','mimo','siso','rru']
    _ap_active = [k for k in data.get('ap_active_columns', []) if k in _all_ap_keys]
    if not _ap_active:
        for _k in _all_ap_keys:
            if any(str(r.get(f'{_k}_tp','0') or '0')!='0' or str(r.get(f'{_k}_ab','0') or '0')!='0'
                   for r in ap_rows):
                _ap_active.append(_k)
    if not _ap_active: _ap_active = ['rhub','prru','mimo']

    # Column layout: Level=I:N (6 cols), then 12 cols per equipment type
    _LVL_S='I'; _LVL_E='N'
    _col_starts = []
    _ci = CN('O')  # first equipment column starts at O
    for _k in _ap_active:
        _c1 = get_column_letter(_ci); _c2 = get_column_letter(_ci+11)
        _tp_c = get_column_letter(_ci); _tp_e = get_column_letter(_ci+5)
        _ab_c = get_column_letter(_ci+6); _ab_e = get_column_letter(_ci+11)
        _col_starts.append((_k, _c1, _c2, _tp_c, _tp_e, _ab_c, _ab_e))
        _ci += 12

    _last_col = get_column_letter(_ci - 1)

    _cm(ws6s,95,'I',98,'N', 'Level', sz=11,fill=BG3,border=BD_ALL,h='center',v='center')
    for _k, _c1, _c2, _tp_c, _tp_e, _ab_c, _ab_e in _col_starts:
        _cm(ws6s,95,_c1,96,_c2, _AP_COL_LABELS6.get(_k,_k.upper()),sz=11,fill=BG3,border=BD_ALL,h='center',v='center')
        _cm(ws6s,97,_tp_c,98,_tp_e,'TP',      sz=11,fill=BG3,border=BD_ALL,h='center')
        _cm(ws6s,97,_ab_c,98,_ab_e,'As-Built', sz=11,fill=BG3,border=BD_ALL,h='center')

    for i, ap in enumerate(ap_rows):
        r = 99 + i*2
        _cm(ws6s,r,'I',r+1,'N', ap.get('level',''), sz=11,border=BD_ALL,h='center')
        for _k, _c1, _c2, _tp_c, _tp_e, _ab_c, _ab_e in _col_starts:
            _cm(ws6s,r,_tp_c,r+1,_tp_e, ap.get(f'{_k}_tp','0'), sz=11,border=BD_ALL,h='center')
            _cm(ws6s,r,_ab_c,r+1,_ab_e, ap.get(f'{_k}_ab','0'), sz=11,border=BD_ALL,h='center')

    n_ap = max(1, len(ap_rows)); end_d = 99+(n_ap-1)*2+1; sub_r = 99 + n_ap*2
    _cm(ws6s,sub_r,'I',sub_r+2,'N','Subtotal',bold=True,sz=11,border=BD_ALL,h='center')
    for _k, _c1, _c2, _tp_c, _tp_e, _ab_c, _ab_e in _col_starts:
        for _sc,_ec in [(_tp_c,_tp_e),(_ab_c,_ab_e)]:
            cell = ws6s.cell(sub_r, CN(_sc), value=f'=SUM({_sc}99:{_sc}{end_d})')
            cell.font = Font(name='Arial',bold=True,size=11)
            cell.alignment = Alignment(horizontal='center',vertical='center')
            cell.border = BD_ALL
            try:
                ws6s.merge_cells(start_row=sub_r,start_column=CN(_sc),end_row=sub_r+2,end_column=CN(_ec))
            except Exception: pass

    _blue_box(ws6s, 95, 'I', sub_r+2, _last_col)
    _cm(ws6s,174,'E',176,'BC','06 ACCESS POINT / ANTENNA / EXTENDER',bold=True,sz=17,h='center',border=BD_FOOTER)
    _page_frames(ws6s, [88], 178, 'E', 'AX', skip_left=True)

    # SHEET 06 (Ant.)
    ws6a = wb.create_sheet('06 (Ant.)')
    ws6a.sheet_format.defaultColWidth = 1.77734375
    ws6a.column_dimensions['A'].width = 1.77734375
    prru_list = data.get('prru_units_list', [])
    prru_data = data.get('prru_units', {})
    n_pr = len(prru_list)   # only as many blocks as user added
    row_count_pr = max(1, n_pr) * 58 + 20
    for i in range(1, row_count_pr): ws6a.row_dimensions[i].height = 9.0
    _page_setup(ws6a, scale=98, landscape=True, print_cols='CF', max_row=max(1,n_pr)*58+10)
    # _apply_col_layout removed — reference has no grouped/collapsed columns

    PRRU_BLOCK = 58
    for pi_idx, pid in enumerate(prru_list):
        pd_ = prru_data.get(pid, {})
        b   = 1 + pi_idx * PRRU_BLOCK

        _cm(ws6a, b+1,'B',b+3,'CF',f'pRRU/Antenna:    {pid}', sz=17, h='center', v='center')

        # 4 photo boxes — wider, matching reference: B:V / W:AQ / AR:BL / BN:CF
        # Keys match index.html collectData: far1, far2, near, qr
        for c1l, c2l, photo_key, def_cap in [
            ('B',  'V',  'far1', pd_.get('far1_name','pRRU/Antenna with far view (Angle 1)')),
            ('W',  'AQ', 'far2', pd_.get('far2_name','pRRU/Antenna with far view (Angle 2)')),
            ('AR', 'BL', 'near', pd_.get('near_name','pRRU/Antenna with near view with Label info.')),
            ('BN', 'CF', 'qr',   'Serial Number Scan'),
        ]:
            _blue_box(ws6a, b+7, c1l, b+39, c2l)
            _cm(ws6a,   b+7, c1l, b+39, c2l, '')
            _embed_photo(ws6a, b+7, CN(c1l), b+39, CN(c2l), pd_.get(photo_key,''))
            _cm(ws6a,  b+40, c1l, b+41, c2l, def_cap, sz=10, h='center', v='center')

        # Serial number — at b+42 ONLY in BN:CF range (no full-width conflict)
        _cm(ws6a, b+42,'BN',b+43,'CF', str(pd_.get('serial','')), sz=12, h='center')

        # Location description — starts at b+46 (moved down to give more space from serial)
        _cm(ws6a,b+46,'E',b+46,'BM','Location identification info.(shop no., car park lot no., etc.)',sz=12)
        _cm(ws6a,b+47,'E',b+49,'BM',str(pd_.get('location','')),sz=12,border=BD_ALL,wrap=True)
        # Footer — last 3 rows of each 58-row block, centred and bordered
        _cm(ws6a,b+55,'E',b+57,'BC','06 ACCESS POINT / ANTENNA / EXTENDER',
            bold=True, sz=17, h='center', border=BD_FOOTER)

    # ── Page breaks + blue frames for 06 (Ant.) — 1 page per pRRU block ───────
    max_prru_row = max(1, n_pr) * PRRU_BLOCK
    prru_breaks  = [i * PRRU_BLOCK for i in range(1, n_pr + 1)]
    _page_frames(ws6a, prru_breaks, max_prru_row, 'B', 'CF', skip_left=True)

    # SHEET 07 Elec. Tapping Source
    ws7 = wb.create_sheet('07 Elec. Tapping Source')
    ws7.sheet_format.defaultColWidth = 1.77734375
    ws7.column_dimensions['A'].width = 1.77734375
    pts = et.get('power_tappings',[]) or [{'heading':'Power Tapping Source',
          'outside_name':'Outside view','inside_name':'Inside view','location':et.get('location','')}]
    n_pt = max(1,len(pts))
    for i in range(1, n_pt*135+50): ws7.row_dimensions[i].height = 9.0
    _page_setup(ws7, scale=96, print_cols='BG', max_row=179)
    # _apply_col_layout removed — reference has no grouped/collapsed columns

    _cm(ws7,41,'E',43,'BC','07 ELECTRICAL TAPPING SOURCE',bold=True,sz=24)

    for pi_i, pt in enumerate(pts):
        b = 45 + pi_i * 135
        _cm(ws7,b+50,'U',b+52,'AM',pt.get('heading','Power Tapping Source'),sz=17,h='center')

        # Two photo boxes (E:AC and AE:BC) — BLUE borders
        _blue_box(ws7, b+54,'E', b+96,'AC')
        _cm(ws7, b+54,'E',  b+96,'AC','')
        _embed_photo(ws7, b+54,CN('E'), b+96,CN('AC'), pt.get('outside_photo',''))

        _blue_box(ws7, b+54,'AE',b+96,'BC')
        _cm(ws7, b+54,'AE', b+96,'BC','')
        _embed_photo(ws7, b+54,CN('AE'),b+96,CN('BC'), pt.get('inside_photo',''))

        _cm(ws7,b+97,'H',  b+99,'Z',  pt.get('outside_name','Outside view'),sz=12,h='center')
        _cm(ws7,b+97,'AH', b+99,'AZ', pt.get('inside_name','Inside view'),  sz=11,h='center')
        _cm(ws7,b+105,'E', b+107,'AD','Power tapping source location description:',sz=12)
        _cm(ws7,b+108,'E', b+110,'BC',str(pt.get('location','')),sz=12,border=BD_ALL,wrap=True)

    # Footer — last 3 rows of sheet, centred and bordered (compute max_row first)
    pt_max_row = 44 + max(1, len(pts)) * 135
    _cm(ws7, pt_max_row-2,'E', pt_max_row,'BC',
        '07 ELECTRICAL TAPPING SOURCE', bold=True, sz=17, h='center', border=BD_FOOTER)

    # ── Page breaks + blue frames for 07 Elec — skip_left removes vertical line ──
    pt_breaks  = list(range(88, pt_max_row, 88))
    _page_frames(ws7, pt_breaks, pt_max_row, 'E', 'BC', skip_left=True)

    _fp_sheet('07 Floor plan of power tapping', [
        ('FLOOR PLAN OF POWER TAPPING SOURCE (Basement 2)',
         'Please print the floor plan of the power tapping source with indicating power tapping source.'),
        ('FLOOR PLAN OF POWER TAPPING SOURCE (Basement 1)',
         'Please print the floor plan of the power tapping source with indicating power tapping source.'),
    ], scale=69)

    # SHEET 08(FTB)
    ws8 = wb.create_sheet('08(FTB)')
    ws8.sheet_format.defaultColWidth = 1.77734375
    ws8.column_dimensions['A'].width = 1.77734375
    ftb_mdfs  = tt.get('ftb_mdfs', [])  or [{'heading':'FTB in MDF Room','outside_name':'',
                 'inside_name':'','location':'Please refer to Outdoor As-Built'}]
    ftb_equips= tt.get('ftb_equips',[]) or [{'heading':'FTB in Equipment Area',
                 'outside_name':'Outside view','inside_name':'Inside view','location':''}]
    all_ftbs = list(ftb_mdfs) + list(ftb_equips)
    n_ftb = max(1, len(all_ftbs))
    FTB_BLOCK = 76  # exact reference block spacing (rows between consecutive FTB headings)
    ftb_max_row = 45 + (n_ftb - 1) * FTB_BLOCK + 119  # e.g. 2 FTBs → 240
    for i in range(1, ftb_max_row + 10): ws8.row_dimensions[i].height = 9.0
    # Reference: portrait orientation, scale=95 (NOT landscape) — verified from reference file
    _page_setup(ws8, scale=95, print_cols='BG', max_row=ftb_max_row, zoom=70)
    # Reference: defaultColWidth=1.77, only col A explicit — do NOT call _set_wide_cols

    # Title — Arial 24 (reference), centred, no border
    _cm(ws8,38,'E',46,'BC','08 TRANSMISSION TAPPING SOURCE',bold=True,sz=24,h='center',v='center')

    # ── Page 1 (intro): top + bottom only (no left/right vertical lines)
    _blue_box(ws8, 1, 'E', 88, 'BC', skip_left=True, skip_right=True)
    from openpyxl.worksheet.pagebreak import Break as PgBreak
    ws8.row_breaks.append(PgBreak(id=88))   # solid line at page 1 bottom (not dashed)

    # ── NO per-page frame borders for FTB pages (those caused the sky-blue borders) ──

    # ── Content loop 
    for fi, ftb in enumerate(all_ftbs):
        b   = 45 + fi * FTB_BLOCK
        loc = ftb.get('location','Please refer to Outdoor As-Built')

        _cm(ws8,b+48,'E',b+50,'BC',ftb.get('heading','FTB'),bold=True,sz=17,h='center')

        # Photo boxes — 48 rows high (b+51 to b+98)
        _blue_box(ws8, b+51,'E', b+98,'AC')
        _cm(ws8, b+51,'E', b+98,'AC','')
        _embed_photo(ws8, b+51,CN('E'), b+98,CN('AC'), ftb.get('outside_photo',''))

        _blue_box(ws8, b+51,'AE',b+98,'BC')
        _cm(ws8, b+51,'AE',b+98,'BC','')
        _embed_photo(ws8, b+51,CN('AE'),b+98,CN('BC'), ftb.get('inside_photo',''))

        # Captions
        _cm(ws8,b+99,'H', b+101,'Z', ftb.get('outside_name','Outside view'),sz=12,h='center')
        _cm(ws8,b+99,'AH',b+101,'AZ',ftb.get('inside_name','Inside view'), sz=11,h='center')
        # Location
        _cm(ws8,b+105,'E',b+107,'R','Location description:',sz=12)
        _cm(ws8,b+108,'E',b+110,'BC',loc,sz=12,border=BD_ALL,wrap=True)
        # Footer — BD_BLUE applied to top-left cell BEFORE merge so all 4 sides show blue
        _cm(ws8,b+117,'E',b+119,'BC','08 TRANSMISSION TAPPING SOURCE (FTB)',bold=True,sz=17,h='center',border=BD_FOOTER)

    # MDF floor plan sheet
    mdf_fps  = tt.get('mdf_floor_plans',[])
    mdf_lbl  = (mdf_fps[0].get('label','').replace('\n',' ') if mdf_fps else 'FLOOR PLAN OF MDF (Floor no.)')
    mdf_desc = (mdf_fps[0].get('desc','') if mdf_fps else '') or 'Please Refer to Outdoor As-Built.'
    ws8f = wb.create_sheet('08 Floor plan of MDF')
    _set_landscape_cols(ws8f)
    # Reference: defaultColWidth=None for 08 MDF floor plan (uses Excel default)
    for i in range(1,59): ws8f.row_dimensions[i].height = 14.25
    _page_setup(ws8f, scale=66, landscape=True, print_cols='W', max_row=58,
                zoom=40, set_print_area=False)
    ws8f.page_margins.left   = 0.1968503937007874
    ws8f.page_margins.right  = 0.1968503937007874
    ws8f.page_margins.top    = 0.3937007874015748
    ws8f.page_margins.bottom = 0.1968503937007874
    ws8f.page_margins.header = 0.0
    c8 = ws8f.cell(1,1,value=mdf_lbl)
    c8.font=Font(name='Arial',bold=True,size=14); c8.fill=BG3
    c8.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True,text_rotation=255)
    ws8f.merge_cells(start_row=1,start_column=1,end_row=58,end_column=1)
    c8b=ws8f.cell(1,2,value=mdf_desc)
    c8b.font=Font(name='Arial',size=26,color='FF0000FF')
    c8b.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    ws8f.merge_cells(start_row=1,start_column=2,end_row=58,end_column=23)

    # SHEET 09 Material List
    ws9 = wb.create_sheet('09 Material List')
    ws9.sheet_format.defaultColWidth = 1.77734375
    ws9.column_dimensions['A'].width = 1.77734375
    # Reference: defaultColWidth=1.77, only col A explicit — do NOT call _set_wide_cols
    for i in range(1, 192): ws9.row_dimensions[i].height = 9.0
    _page_setup(ws9, scale=83, print_cols='BG', max_row=192, zoom=85)

    _cm(ws9,41,'E',43,'BC','09 INSTALLED MATERIAL LIST',bold=True,sz=24)
    for cl,ec,lbl,sz in [('E','Z','Item Description',12),('AA','AF','Brand',12),
                           ('AG','AP','Model',12),('AQ','AT','Unit',12),
                           ('AU','AX','Qty TP',10),('AY','BC','Qty Installed',8)]:
        _cm(ws9,90,cl,91,ec,lbl,sz=sz,fill=BG3,border=BD_ALL,h='center',v='center')

    sec_cfg = [('Enclosures','enclosures'),('Lampsite Equipment','lampsite'),
               ('pRRU/Antenna/Extender','prru'),('LAN Cables','lan'),
               ('Fiber Cables','fiber'),('Power Cables','power'),
               ('Coaxial Cables/Jumpers and Connectors','coaxial'),
               ('Passive Components','passive'),('CME','cme')]
    cur = 92
    for sec_lbl, sec_key in sec_cfg:
        items = mat.get(sec_key,[])
        _cm(ws9,cur,'E',cur+1,'BC',sec_lbl,bold=True,sz=10); cur+=2
        for item in items:
            for cl,ec,key,al in [('E','Z','desc','left'),('AA','AF','brand','center'),
                                   ('AG','AP','model','center'),('AQ','AT','unit','center'),
                                   ('AU','AX','qty_tp','center'),('AY','BC','qty_inst','center')]:
                _cm(ws9,cur,cl,cur+1,ec,str(item.get(key,'')),sz=8,border=BD_ALL,h=al,wrap=True)
            cur+=2
    _cm(ws9,cur,'E',cur+1,'BC','END',sz=12,fill=BG3,border=BD_ALL)
    _cm(ws9,cur+2,'E',cur+4,'BC','10 INSTALLED MATERIAL LIST',bold=True,sz=17,h='center')

    # ── Blue frame for 09 Material List — break at row 87 (intro page), then natural paging ──
    mat_max_row = cur + 4
    ws9.print_area = f'$A$1:$BG${mat_max_row}'
    _page_frames(ws9, [87], mat_max_row, 'E', 'BC', skip_left=True)

    # SHEETS 10 ANNEX / PE / LEW / Floor Plan / 10
    ws10a = wb.create_sheet('10 ANNEX')
    ws10a.sheet_format.defaultColWidth = 1.77734375
    ws10a.column_dimensions['A'].width = 1.77734375
    # Reference: defaultColWidth=1.77, only col A explicit — do NOT call _set_wide_cols
    for i in range(1, 93): ws10a.row_dimensions[i].height = 9.0
    _page_setup(ws10a, scale=96, print_cols='BL', max_row=92, zoom=55)
    _cm(ws10a,41,'E',43,'BC','10 ANNEX',bold=True,sz=24)

    def _end_sheet(name, heading, body, sz_heading=22, scale=68, default_col_width=None, img_b64=''):
        wse = wb.create_sheet(name)
        if default_col_width is not None:
            wse.sheet_format.defaultColWidth = default_col_width
        _set_landscape_cols(wse)
        _page_setup(wse, scale=scale, landscape=True, print_cols='W', max_row=58,
                    zoom=40, set_print_area=False)
        wse.page_margins.left   = 0.1968503937007874
        wse.page_margins.right  = 0.1968503937007874
        wse.page_margins.top    = 0.3937007874015748
        wse.page_margins.bottom = 0.1968503937007874
        wse.page_margins.header = 0.0
        c = wse.cell(1,1,value=heading)
        c.font=Font(name='Arial',size=sz_heading); c.fill=BG3
        c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True,text_rotation=255)
        wse.merge_cells(start_row=1,start_column=1,end_row=58,end_column=1)
        if img_b64:
            # Embed the actual endorsement / floor plan image into the body area
            _cm(wse, 1, 2, 58, 23, '')
            _embed_photo(wse, 1, 2, 58, 23, img_b64)
        else:
            cb = wse.cell(1,2,value=body)
            cb.font=Font(name='Arial',size=22,color='FF0000FF')
            cb.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
            wse.merge_cells(start_row=1,start_column=2,end_row=58,end_column=23)

    pe_list  = ann.get('pe_endorsements',  [])
    sld_list = ann.get('sld_endorsements', [])
    pe_hdg   = (pe_list[0].get('heading','')  if pe_list  and isinstance(pe_list[0],dict)  else '') or 'PE ENDORSEMENT'
    sld_hdg  = (sld_list[0].get('heading','') if sld_list and isinstance(sld_list[0],dict) else '') or 'SLD ENDORSEMENT'
    pe_img   = (pe_list[0].get('img','')  if pe_list  and isinstance(pe_list[0],dict) else '') or ann.get('pe_endorsement','')
    sld_img  = (sld_list[0].get('img','') if sld_list and isinstance(sld_list[0],dict) else '') or ann.get('sld_endorsement','')
    # PE: defaultColWidth=9.21875, col X=9.21875 explicit (matches reference exactly)
    _end_sheet('10 PE Endorsement',  pe_hdg,  'Please print the endorsed PE in here.',  scale=68, default_col_width=9.21875, img_b64=pe_img)
    wb['10 PE Endorsement'].column_dimensions['X'].width = 9.21875
    # LEW: defaultColWidth=None (reference has no defaultColWidth set)
    _end_sheet('10 LEW Endorsement', sld_hdg, 'Please print the endorsed SLD in here.', sz_heading=18, scale=66, default_col_width=None, img_b64=sld_img)

    ann_fps  = ann.get('floor_plans', [])
    def_lvls = ['Basement 2','Basement 1','Level 1','Level 2','Level 3','Level 4','Level 5']
    n_fps = max(1, len(ann_fps))   # only as many pages as floor plans added
    fp_secs = []
    for fi in range(n_fps):
        fp_entry = ann_fps[fi] if fi < len(ann_fps) else {}
        lbl = (fp_entry.get('label','').replace('\n',' ')) or f'FLOOR PLAN ({def_lvls[min(fi,len(def_lvls)-1)]})'
        img = fp_entry.get('img','')
        dsc = fp_entry.get('desc','') or 'Please print the floor plan (with cable routing info.) of all rHUB, pRRU/Antenna in here.'
        fp_secs.append((lbl, dsc, img, lbl))
    _fp_sheet('10 Floor Plan', fp_secs, scale=59)
    wb['10 Floor Plan'].sheet_format.defaultColWidth = None  # reference has no defaultColWidth

    ws10 = wb.create_sheet('10')
    ws10.sheet_format.defaultColWidth = 1.77734375
    ws10.column_dimensions['A'].width = 1.77734375
    for i in range(1,100): ws10.row_dimensions[i].height = 9.0
    _page_setup(ws10, scale=97, print_cols='BE', max_row=90)
    # Reference: only col A=1.77 set — do NOT call _apply_col_layout

    _cm(ws10,11,'M',13,'AF', 'Annex',      bold=True,sz=16,fill=BG3,border=BD_ALL,h='center',v='center')
    _cm(ws10,11,'AG',13,'AW','Attachment', bold=True,sz=16,fill=BG3,border=BD_ALL,h='center',v='center')
    ann_items = ann.get('annex_items',[
        ['1','Commission & Integration Report','Please refer to Annex A.'],
        ['2','Lampsite System Diagram\nDrawing (Typical Scenario)','Please refer to Annex B.'],
        ['3','Technical Specification','Please refer to Annex C.'],
        ['4','OTDR Test report','Please refer to Annex D.'],
        ['5','Fluke Test report & Sweep Test report','Please refer to Annex E.'],
        ['6','iBwave','Please refer to Annex F.'],
        ['7','PE Endorsement','Please refer to Annex G.'],
    ])
    for i,item in enumerate(ann_items[:14]):
        r=14+i*4
        _cm(ws10,r,'J',r+3,'L', str(item[0]) if len(item)>0 else '',sz=11,border=BD_ALL,h='center',v='center')
        _cm(ws10,r,'M',r+3,'AF',str(item[1]) if len(item)>1 else '',sz=12,border=BD_ALL,h='center',v='center',wrap=True)
        _cm(ws10,r,'AG',r+3,'AW',str(item[2]) if len(item)>2 else '',sz=12,border=BD_ALL,h='center',v='center',wrap=True)
    _cm(ws10,86,'E',88,'BC','10 ANNEX',bold=True,sz=17,h='center',border=BD_FOOTER)

    # ── Page breaks + blue frames for Sheet 10 — frame matches footer width (E:BC) ──
    _page_frames(ws10, [87], 90, 'E', 'BC', skip_left=True)

    wshid = wb.create_sheet('Hidden&&CheckBox')
    wshid.sheet_state = 'hidden'

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf

# FLASK ROUTES

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/asbuilt')
def asbuilt():
    return render_template('index.html')

@app.route('/generate_pdf', methods=['POST'])
def gen_pdf():
    data = request.get_json(force=True)
    buf  = build_pdf(data)
    return send_file(buf, as_attachment=True, download_name='AsBuilt_Report.pdf',
                     mimetype='application/pdf')

@app.route('/generate_excel', methods=['POST'])
def gen_excel():
    data = request.get_json(force=True)
    buf  = build_excel(data)
    if buf is None:
        return 'openpyxl not installed', 500
    return send_file(buf, as_attachment=True, download_name='AsBuilt_Report.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

# COLLABORATIVE SAVE / LOAD API
# Stores project data (form fields + images) in JSON files next to app.py

import os, json, datetime

PROJECTS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'projects')
os.makedirs(PROJECTS_DIR, exist_ok=True)

@app.route('/api/asbuilt/save', methods=['POST'])
def api_save():
    try:
        body = request.get_json(force=True)
        project_id = str(body.get('project_id', 'default')).strip() or 'default'
        # Sanitise project_id — allow only alphanumeric, dash, underscore, dot
        project_id = ''.join(c for c in project_id if c.isalnum() or c in '-_.')
        if not project_id:
            project_id = 'default'
        payload = {
            'project_id':  project_id,
            'form_data':   body.get('form_data',   {}),
            'img_store':   body.get('img_store',   {}),
            'saved_at':    datetime.datetime.utcnow().isoformat(),
            'saved_by':    body.get('saved_by', 'user'),
        }
        path = os.path.join(PROJECTS_DIR, f'{project_id}.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        return {'success': True, 'project_id': project_id}
    except Exception as e:
        return {'success': False, 'error': str(e)}, 500

@app.route('/api/asbuilt/load/<project_id>', methods=['GET'])
def api_load(project_id):
    try:
        project_id = ''.join(c for c in project_id if c.isalnum() or c in '-_.')
        path = os.path.join(PROJECTS_DIR, f'{project_id}.json')
        if not os.path.exists(path):
            return {'success': False, 'error': 'Not found'}
        with open(path, 'r', encoding='utf-8') as f:
            payload = json.load(f)
        return {
            'success':   True,
            'form_data': payload.get('form_data', {}),
            'img_store': payload.get('img_store', {}),
            'saved_at':  payload.get('saved_at', ''),
            'saved_by':  payload.get('saved_by', 'user'),
        }
    except Exception as e:
        return {'success': False, 'error': str(e)}, 500

if __name__ == '__main__':
    app.run(debug=False, port=5000)