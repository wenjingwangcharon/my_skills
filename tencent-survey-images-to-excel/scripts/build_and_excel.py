#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成精简字段 + 嵌入图片缩略图的 Excel"""
import json, os
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from openpyxl.drawing.image import Image as XLImage
from openpyxl.utils import get_column_letter
from PIL import Image as PILImage

records = json.load(open('/tmp/ima_imgs/final_records.json', encoding='utf-8'))
records.sort(key=lambda r: r['id'])

wb = Workbook()
ws = wb.active
ws.title = "投稿数据"

# 列定义
headers = ["编号", "结束答题时间", "ima UID", "发布平台", "发布内容链接",
           "联系方式", "省份", "城市", "个人主页截图", "发布内容截图"]
COL = {h: i+1 for i, h in enumerate(headers)}

# 样式
header_fill = PatternFill("solid", fgColor="2C3E50")
header_font = Font(color="FFFFFF", bold=True, size=11)
thin = Side(style="thin", color="D0D0D0")
border = Border(left=thin, right=thin, top=thin, bottom=thin)
wrap = Alignment(wrap_text=True, vertical="top", horizontal="left")
center = Alignment(vertical="center", horizontal="center")

# 写表头
for h, c in COL.items():
    cell = ws.cell(row=1, column=c, value=h)
    cell.fill = header_fill
    cell.font = header_font
    cell.alignment = center
    cell.border = border
ws.row_dimensions[1].height = 24

# 列宽
widths = {"编号":6, "结束答题时间":17, "ima UID":24, "发布平台":14,
          "发布内容链接":42, "联系方式":22, "省份":10, "城市":10,
          "个人主页截图":26, "发布内容截图":26}
for h, w in widths.items():
    ws.column_dimensions[get_column_letter(COL[h])].width = w

PAD = 6
DEFAULT_CELL_HEIGHT = 160

from openpyxl.drawing.spreadsheet_drawing import TwoCellAnchor, AnchorMarker
from openpyxl.drawing.xdr import XDRPositiveSize2D
from openpyxl.utils.units import pixels_to_EMU, EMU_to_pixels

COL_LETTER_IDX = {get_column_letter(i): i for i in range(1, 30)}

def col_width_to_pixels(col_letter):
    w = ws.column_dimensions[col_letter].width or 10
    return int(w * 7)

def add_thumb(path, col_letter, row_idx, max_w=None):
    if max_w is None:
        max_w = col_width_to_pixels(col_letter) - PAD * 2
    try:
        with PILImage.open(path) as im:
            w, h = im.size
    except Exception:
        return 0

    ratio = min(max_w / w, DEFAULT_CELL_HEIGHT / h, 1.0)
    disp_w = int(w * ratio)
    disp_h = int(h * ratio)

    img = XLImage(path)
    img.width = disp_w
    img.height = disp_h

    col_idx = COL_LETTER_IDX[col_letter] - 1
    col_off = pixels_to_EMU(PAD)
    row_off = pixels_to_EMU(PAD)
    marker_from = AnchorMarker(col=col_idx, colOff=col_off, row=row_idx-1, rowOff=row_off)
    marker_to   = AnchorMarker(col=col_idx, colOff=pixels_to_EMU(disp_w + PAD), row=row_idx-1, rowOff=pixels_to_EMU(disp_h + PAD))
    img.anchor = TwoCellAnchor(_from=marker_from, to=marker_to)
    ws.add_image(img)
    return disp_h

cur_row = 2
for rec in records:
    ws.cell(row=cur_row, column=COL["编号"], value=rec['id'])
    ws.cell(row=cur_row, column=COL["结束答题时间"], value=rec['ended_at'])
    ws.cell(row=cur_row, column=COL["ima UID"], value=rec['uid'])
    ws.cell(row=cur_row, column=COL["发布平台"], value=rec['platform'])
    ws.cell(row=cur_row, column=COL["发布内容链接"], value=rec['link'])
    ws.cell(row=cur_row, column=COL["联系方式"], value=rec['contact'])
    ws.cell(row=cur_row, column=COL["省份"], value=rec['province'])
    ws.cell(row=cur_row, column=COL["城市"], value=rec['city'])

    home_letter = get_column_letter(COL["个人主页截图"])
    content_letter = get_column_letter(COL["发布内容截图"])

    home_h = PAD
    home_files = [f for f in rec['home_files'] if f.get('local')]
    if home_files:
        home_h = add_thumb(home_files[0]['local'], home_letter, cur_row) + PAD * 2

    content_h = PAD
    content_files = [f for f in rec['content_files'] if f.get('local')]
    if content_files:
        content_h = add_thumb(content_files[0]['local'], content_letter, cur_row) + PAD * 2

    row_h_px = max(home_h, content_h, 40)
    ws.row_dimensions[cur_row].height = row_h_px * 0.75

    # 单元格样式
    for c in range(1, len(headers)+1):
        cell = ws.cell(row=cur_row, column=c)
        cell.border = border
        if c in (COL["编号"], COL["发布平台"], COL["省份"], COL["城市"], COL["结束答题时间"]):
            cell.alignment = Alignment(vertical="top", horizontal="center", wrap_text=True)
        else:
            cell.alignment = wrap
    cur_row += 1

ws.freeze_panes = "A2"

out = "/Users/lalalacharon/WorkBuddy/2026-06-26-11-33-54/运营活动-投稿数据(含图片).xlsx"
wb.save(out)
print("已保存:", out)
print("总记录:", len(records))
