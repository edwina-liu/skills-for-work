#!/usr/bin/env python3
"""印出週分頁的 batchUpdate requests：下拉選單(member=B/category=C)、類別顏色、凍結表頭、隱藏 key 欄(H)、取消勾選欄(I)。
用法: tab_requests.py <sheetId> [新分頁標題] [最後資料列]   有標題時一併 addSheet（用同一個 sheetId）。
      tab_requests.py <sheetId> --checkbox-only <最後資料列>"""
import json, sys
MEMBERS = ["Jamie", "Joe", "Shan", "Ryan", "Elain", "Edwina"]  # 新成員加在這裡
CATS = {"規劃": (.79, .86, .98), "開發": (.72, .88, .80), "部署": (.99, .85, .70),
        "維護": (1, .95, .70), "文件": (.87, .82, .96), "其他": (.88, .88, .88)}
sid = int(sys.argv[1])
rng = lambda c: {"sheetId": sid, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": c, "endColumnIndex": c + 1}
dv = lambda c, vals: {"setDataValidation": {"range": rng(c), "rule": {
    "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": v} for v in vals]},
    "showCustomUi": True, "strict": False}}}
checkbox_only = sys.argv[2:3] == ["--checkbox-only"]
req = []
if len(sys.argv) > 2 and not checkbox_only:
    req.append({"addSheet": {"properties": {"sheetId": sid, "title": sys.argv[2], "index": 1}}})
if not checkbox_only:
    req += [dv(1, MEMBERS), dv(2, list(CATS))]
last = int(sys.argv[3]) if len(sys.argv) > 3 else 0  # 有資料的最後一列(1-based)；0=先不放勾選框，避免空列出現 FALSE
if last:
  req.append({"setDataValidation": {"range": {**rng(8), "endRowIndex": last}, "rule": {"condition": {"type": "BOOLEAN"}, "showCustomUi": True}}})
if checkbox_only:
    print(json.dumps({"requests": req}))
    sys.exit()
req.append({"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [{"sheetId": sid, "startRowIndex": 1, "endRowIndex": 1000, "startColumnIndex": 0, "endColumnIndex": 9}],
    "booleanRule": {"condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": "=$I2=TRUE"}]},
    "format": {"textFormat": {"strikethrough": True, "foregroundColor": {"red": .6, "green": .6, "blue": .6}}}}}}})
for i, (c, (r, g, b)) in enumerate(CATS.items()):
    req.append({"addConditionalFormatRule": {"index": i, "rule": {"ranges": [rng(2)], "booleanRule": {
        "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": c}]},
        "format": {"backgroundColor": {"red": r, "green": g, "blue": b}}}}}})
req += [{"updateSheetProperties": {"properties": {"sheetId": sid, "gridProperties": {"frozenRowCount": 1}}, "fields": "gridProperties.frozenRowCount"}},
        {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": 7, "endIndex": 8}, "properties": {"hiddenByUser": True}, "fields": "hiddenByUser"}},
        {"repeatCell": {"range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1}, "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}}, "fields": "userEnteredFormat.textFormat.bold"}}]
print(json.dumps({"requests": req}))
