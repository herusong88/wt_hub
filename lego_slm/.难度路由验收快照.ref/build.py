# -*- coding: utf-8 -*-
"""生成《难度路由验收快照》Excel，内容来自 VERIFICATION_CHECKLIST.md 第 6 节验收快照表。"""
try:
    import openpyxl
except ImportError:
    import subprocess, sys
    subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openpyxl>=3.1.0"])
    import openpyxl

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.formatting.rule import FormulaRule
from openpyxl.utils import get_column_letter


def xl_color(css_hex: str) -> str:
    value = css_hex.removeprefix("#").upper()
    if len(value) != 6:
        raise ValueError(f"Expected #RRGGBB, got: {css_hex}")
    return "FF" + value


XL_HEADER_BG = xl_color("#4472C4")
XL_HEADER_FG = xl_color("#FFFFFF")
XL_TITLE_BG = xl_color("#2F5597")
XL_TITLE_FG = xl_color("#FFFFFF")
XL_LIGHT_BG = xl_color("#D9E2F3")
XL_BORDER = xl_color("#BFBFBF")
XL_PASS_BG = xl_color("#C6EFCE")
XL_PASS_FG = xl_color("#006100")
XL_NOTE_FG = xl_color("#595959")

thin_side = Side(style="thin", color=XL_BORDER)
thin_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

OUTPUT = "I:/WorkBuddy存储/spaces/2026_12_05_14-17-48/lego_slm/难度路由验收快照.xlsx"

wb = Workbook()
wb.properties.title = "难度路由验收快照"
ws = wb.active
ws.title = "验收快照"

# 锚点：第1行标题、第2行副标题、第3行表头、第4~11行数据、第12行备注
ws.merge_cells("A1:C1")
ws["A1"] = "难度路由验收快照"
ws["A1"].font = Font(bold=True, size=15, color=XL_TITLE_FG)
ws["A1"].fill = PatternFill("solid", fgColor=XL_TITLE_BG)
ws["A1"].alignment = Alignment(horizontal="center", vertical="center")
ws.row_dimensions[1].height = 30

ws.merge_cells("A2:C2")
ws["A2"] = "验收时间：2026-12-06 12:26 ｜ 阈值 0.467 ｜ 结论：全部通过"
ws["A2"].font = Font(size=10, color=XL_NOTE_FG)
ws["A2"].fill = PatternFill("solid", fgColor=XL_LIGHT_BG)
ws["A2"].alignment = Alignment(horizontal="center", vertical="center")
ws.row_dimensions[2].height = 22

headers = ["检查项", "实测值", "结果"]
for col, name in enumerate(headers, start=1):
    c = ws.cell(row=3, column=col, value=name)
    c.font = Font(bold=True, color=XL_HEADER_FG)
    c.fill = PatternFill("solid", fgColor=XL_HEADER_BG)
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = thin_border
ws.row_dimensions[3].height = 22

rows = [
    ("阈值 / 变动", "0.467 / 0.000", "PASS"),
    ("日常 / 复杂余量", "0.281 / 0.317", "PASS"),
    ("train / val / test / external", "38/38 · 12/12 · 16/16 · 6/6", "全 100%"),
    ("边界案例 / 数据集 / 漂移探针", "15/15 · 66/66 · 2/2", "全过"),
    ("掩盖漂移", "0 条", "PASS"),
    ("阈值精确值", "0.46749999999999997", "一致"),
    ("模型 md5", "56b6f50c7ff94a0b1ab04836e3b02392", "一致"),
    ("[提醒] 输出", "无", "PASS"),
]
first_data, last_data = 4, 3 + len(rows)
for i, (item, value, result) in enumerate(rows):
    r = first_data + i
    ws.cell(row=r, column=1, value=item).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.cell(row=r, column=2, value=value).alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    rc = ws.cell(row=r, column=3, value=result)
    rc.alignment = Alignment(horizontal="center", vertical="center")
    for col in range(1, 4):
        ws.cell(row=r, column=col).border = thin_border
    ws.row_dimensions[r].height = 24

# 结果列：正向状态绿色高亮（醒目，便于团队一眼看出全通过）
pass_fill = PatternFill("solid", fgColor=XL_PASS_BG)
pass_font = Font(color=XL_PASS_FG, bold=True)
ws.conditional_formatting.add(
    f"C{first_data}:C{last_data}",
    FormulaRule(
        formula=[f'OR(C{first_data}="PASS",C{first_data}="全 100%",C{first_data}="全过",C{first_data}="一致")'],
        fill=pass_fill,
        font=pass_font,
    ),
)

ws.merge_cells(f"A{last_data + 1}:C{last_data + 1}")
note = ws.cell(row=last_data + 1, column=1,
               value="数据来源：lego_slm/VERIFICATION_CHECKLIST.md 第 6 节验收快照；三条验证命令与附加核对项全部符合预期。")
note.font = Font(size=9, italic=True, color=XL_NOTE_FG)
note.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
ws.row_dimensions[last_data + 1].height = 30

ws.column_dimensions["A"].width = 34
ws.column_dimensions["B"].width = 40
ws.column_dimensions["C"].width = 14

wb.save(OUTPUT)
print("saved:", OUTPUT)
