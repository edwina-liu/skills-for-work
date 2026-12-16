---
name: worklog
description: 蒐集使用者在指定期間的 GitHub 貢獻（整個組織）、Google 行事曆會議與選用的 Jira 工作，依 rules.md 換算工時點數並寫入團隊 Google Sheet 的當週分頁。支援 --dry-run 唯讀預覽。使用者說 worklog、記工時、計點、填本週工作、試算或預覽工時時使用。
---

# worklog

**時區一律 Asia/Taipei（UTC+8）**：所有「今天／本週」、週別、日期欄都以台北時間計算（shell 用 `TZ=Asia/Taipei date ...`）。期間預設為「本週」（週一～週日）；使用者可指定「上週」「今天」「YYYY-MM-DD ~ YYYY-MM-DD」。
設定：環境變數 `WORKLOG_SHEET_ID`、`WORKLOG_MEMBER`（顯示名稱，寫入 member 欄；缺少時請使用者設定，不要猜，更不要用 GitHub 帳號代替）。需已 `gh auth login`、`gws auth login`。`gws` 會在 stderr 印 `Using keyring backend` 一行，解析 JSON 時一律加 `2>/dev/null`。**每一列的 `member` 欄都填 `$WORKLOG_MEMBER`**。
執行輔助腳本時，請使用本 skill 目錄中的 [tab_requests.py](tab_requests.py)。配點前讀取 [rules.md](rules.md)。本機設定見 [README.md](README.md)。

## 執行模式

先判斷模式，再解析期間和查找分頁。使用者在 worklog 請求中加上獨立參數 `--dry-run`，或要求「試算」「預覽」「唯讀」「不寫入」時，整次執行皆為唯讀。參數可放在期間前後，解析日期時忽略它，未指定期間則預覽本週。其他情況沿用正式流程。

**唯讀模式優先於下方所有寫入指示**，涵蓋所有週別與來源，未啟用 Jira 或 Jira 查詢失敗時也適用。參數由本技能辨識，不傳給下游工具。

1. Sheet 只可讀取。確認週分頁不存在時，在記憶體視為空表。讀取失敗時標示無法比對，不可當作空表。不得建立分頁、補登 Summary、寫入或取消資料、排序、修改篩選與勾選框。
2. 照常蒐集、計點、比對既有列與去重。跨週預計新增的 Jira Point 也納入後續週的去重。手動補充只列候選。略過流程第 5 至 8 步中的寫入操作及「Jira 寫入與回報」第 1 至 5 項的寫入與確認，差異與來源消失只列待確認。
3. 回報標示「唯讀預覽｜實際寫入 0 筆」，分週列出預計新增項目與點數、略過、差異、待確認及錯誤。預計新增與已入帳點數分開列示。回報後結束，不轉為正式執行。

## 分頁規則
每週一個分頁，名稱 `YYYY-Www (MM-DD週~MM-DD週)`，例：`2026-W49 (11-30一~12-06日)`（ISO 週，括號內為該週週一～週日的台北日期；`TZ=Asia/Taipei date -v-mon +%G-W%V`）。分頁名稱不能含 `/`。
找分頁時只比對開頭的 `YYYY-Www`（用 `spreadsheets get` 列出分頁標題）；期間跨週時各自寫入對應週的分頁。
正式執行且分頁不存在時用下面的 `tab_requests.py` 建立，並把完整分頁名稱寫進 `Summary` 的「工時點數彙整」表週別欄（先讀 `Summary!A:A` 找標題「工時點數彙整」，從其下表頭往下找第一個空格，到「總計」列為止；彙整公式靠這欄找分頁，列數用完就先在總計列上方插列並複製公式），並寫入表頭：
`date | member | category | title | points | source | link | key | 取消`（key 在 H，建立分頁時隱藏，只給程式去重用；`取消` 在 I，是勾選框，每列寫入 JSON 布林 `false`（不是字串），會議沒開成時由成員勾選，整列變灰加刪除線）
新分頁用 `python3 tab_requests.py <sheetId> '<新分頁標題>'` 產生 batchUpdate JSON，一次建立分頁（插在 Summary 後面，最新一週在最左）及設定下拉選單、類別顏色、凍結表頭、隱藏 key 欄與取消列樣式。用 `gws sheets spreadsheets batchUpdate` 提交這份 JSON，並在 `--params` 指定 `spreadsheetId`。**append 後**從回傳的 `updates.updatedRange` 取得最後一列，再用 `python3 tab_requests.py <sheetId> --checkbox-only <最後資料列>` 產生 batchUpdate JSON，設定 I2 到該列的勾選框。勾選框套到整欄會讓空列填滿 FALSE。
`date` 欄（A）為台北時間的 `YYYY-MM-DD (週)`，例：`2026-12-04 (五)`（週一～日 = 一二三四五六日；用 `valueInputOption=RAW` 寫入以免被轉成日期）。

## 流程
1. **GitHub**：`gh api user -q .login` 取得帳號；`gh search prs --author=@me --merged-at=<週一00:00台北轉UTC>..<下週一00:00台北轉UTC>（例：2026-11-29T16:00:00Z..2026-12-06T16:00:00Z，不要只傳日期，日期會以 UTC 切） --json number,title,url,repository,labels,closedAt` 加 `--limit 100`（預設只回 30 筆）抓 merged PR（跨整個組織，不指定 repo）。PR 列：date = `closedAt`（merged PR 即 merge 時間）轉台北時間、link = PR 網址、key = `github:<PR 網址>`。用 `gh pr view <n> -R <repo> --json body` 讀取正文，依 `rules.md`「預估點數」查核 PR 與關聯 Issue。把估點來源（PR／issue #N）寫進回報，不寫進 title。Review：`gh search prs --reviewed-by=@me --updated=<from>..<to>`，加 `--limit 100`，用 `author.login` 排除使用者提出的 PR；再用 `gh api repos/<repo>/pulls/<n>/reviews` 確認使用者在指定期間內確實提交了 review（`submitted_at` 轉台北時間），只算有提交者（APPROVED、COMMENTED、CHANGES_REQUESTED 都算）。同一個 PR 期間內多次 review 只記一列，date 取期間內最早一次。title 寫 `Review: <PR 標題>`，key 用 `github-review:<PR 網址>`。
2. **Jira（選用）**。使用 `twg` 的目前登入身分與預設站台。找不到 `twg` 時跳過此步驟。已安裝時依下方「Jira 試算」執行。腳本先以 `twg whoami` 確認目前登入的帳號。未登入時跳過 Jira。不可自行啟動登入或要求 API token。
3. **行事曆**：`gws calendar events list --params '{"calendarId":"primary","timeMin":"2026-11-30T00:00:00+08:00","timeMax":"2026-12-07T00:00:00+08:00","singleEvents":true,"orderBy":"startTime"}'`，依 `rules.md`「會議納入條件」篩選事件。會議列：key = `calendar:<事件 id>`（用 `singleEvents=true` 回傳的 `id`，重複事件即 instance id，不是 `recurringEventId`）、link = 事件的 `htmlLink`。
4. **歸類配點**：各來源的類別與點數依 `rules.md` 判定。啟用 Jira 時，先依「Jira（選用）」核對工作範圍與來源優先順序，避免重複計點。符合條件的行事曆事件一律保留，新增時設 `取消=false`，由成員自行勾選排除。
5. **去重寫入**：先 `gws sheets spreadsheets values get` 讀該週分頁 `H:H` 的 key（隱藏欄也讀得到），只 append 新列（`key` = `source:連結或事件id`）。去重以 `(member, key)` 為準：同一場會議的事件 id 在所有受邀者的行事曆相同，只比對 key 可能漏掉使用者的紀錄，所以同時讀 `B:B` 與 `H:H`。既有列不覆蓋。Jira 的新增、差異和來源消失另依下方「Jira 寫入與回報」處理，再一起排序。
6. **取消**：成員勾選 `取消` 的列視為不計點；重跑時不要改動該欄。若來源消失、切換或工時跨週移動，須先取得使用者明確同意，才可勾選要取消的列。`Summary` 分頁已自動排除已取消的列（各週 × 類別、各成員累計），不用另外算。
7. **排序**：寫入後依 `date` 欄（A）升冪排序該分頁：`sortRange`，範圍 A2:I1000，`dimensionIndex=0`。date 欄文字以 `YYYY-MM-DD` 開頭，文字排序即日期排序。分頁若有 basicFilter（例如成員隱藏別人的列），排序不會套到全部列：先 `get` 記下 `basicFilter`，同一次 batchUpdate 依序 `clearBasicFilter`、`sortRange`、`setBasicFilter`（還原原條件）。排序後驗證不會跟著列移動，所以排序完再對 `I2:I<最後資料列>` 重新套一次 BOOLEAN 勾選框（含他人的列）。
8. **核對 Summary**：寫入與排序後，用 `gws sheets spreadsheets values get` 讀 `Summary!A:H`（`2>/dev/null`），在「工時點數彙整」表找 A 欄等於該週完整分頁名稱的那一列（其他表也會出現同名分頁，但只有這一列的 `H` 有值）。找不到就先補貼分頁名稱，再重讀。把該列 `H`（總計）與本次計算的全體成員當週有效點數（排除 `取消=true` 的列）比對；不一樣就在回報最前面標明「Summary 與分頁不一致」及兩個數字，不得自行修改公式。
9. **回報**：Jira 依下方回報。其他來源另外列出「key 已存在，但內容與本次計算結果不同」的列（例如成員改過點數、勾了取消、改過標題），只報告、不覆蓋；去重只看 `key`，不看 title。寫入／略過筆數、各類別有效點數（排除已取消）、被略過的事件（全天、declined、cancelled）。

## 回報時先列出需要使用者決定的項目

保留必要的錯誤警示與模式標示。有待確認項目時，緊接著列出「需要你確認」，放在點數總計和執行摘要之前。逐項編號，列出週別、票號與 PR 連結、目前入帳點數、建議點數及差額。跨週分開列出影響。共用的整合 PR 只列一次。

每筆都要在表格的「原因」欄用短句說明已核實的事實，例如「Jira 估點為 2 點，PR 原採預設 3 點。」或「#1797 的合併紀錄只包含子 PR #1792～#1794 和分支同步。」缺少依據時寫明缺少哪些紀錄，不推算差額。即使多筆可一起回答，也要保留各筆原因。

正式執行時，在表格下方按編號列出建議與可選做法，逐組詢問使用者如何處理。工作範圍不明時先問哪些工作重疊。切換來源時明列要取消與新增的列，即使等額也要詢問。未回覆的項目維持原狀。唯讀預覽只列差異和待確認原因，不要求決定。已勾選取消的會議、僅供回報的 GitHub 點數差異另列，不重複要求確認。

## Jira 試算

依台北時間的 ISO 週別分週執行。每週只查詢使用者指定的日期範圍。先完成全部週別的比對，再進行任何寫入。跨週時把本批其他週預計新增的列及工時 ID 一併帶入複核，遇到來源切換或移動時先撤下衝突的新增項目。

1. 用 `gws sheets spreadsheets get` 列出所有週分頁。以 `values batchGet` 讀各週 A:I，使用 `UNFORMATTED_VALUE`。本週資料列放入 `rows`。其他週放入 `history`，以 ISO 週別為索引，值為 A:I 列陣列。保留取消列。已確認不存在的分頁視為空表。讀取失敗、重複週別或欄位不完整時停止受影響的計點。
2. 以 `spreadsheets get` 的 ranges 指定週分頁 B:I，fields 取各列的 userEnteredValue 與 note。依成員和 H 欄的 key 找出使用者在各週的工時列，再讀取這些列的 **H 欄備註**。取出獨立一行 `worklog-ids=["10","11"]` 的 JSON 字串陣列，放入 `log_ids`，以完整工時 key 為索引。缺少舊 ID 時不可把現在查到的 ID 當作歷史紀錄。
3. 將「流程」第 1 步查到的 PR 放入 `prs`。只納入使用者提出且已合併的 PR，包括已入帳的項目。每項為 `{"row":[完整 A:I],"branch":"分支名稱"}`。row 用原有 GitHub 規則計點。用 `gh pr view <URL> --json url,author,mergedAt,headRefName,body` 核對身分、合併日和分支。排除 Review。讀取失敗或清單截斷時先補查，無法補齊則暫緩可能重疊的工作。
4. 首次可傳空的 `links`。將下列 JSON 由 stdin 傳給本 skill 目錄的 [jira_rows.py](jira_rows.py)。腳本只查詢資料。它會補查 PR 標題、分支提及的完整票號和本週已入帳 Jira ID，取得候選票跨週工時與異動歷程。補查已知的追蹤票時可在 links 中帶入已核實的關聯。

```sh
printf '%s\n' '{"rows":[],"history":{},"prs":[],"links":{},"log_ids":{}}' | python3 jira_rows.py 2026-12-07 2026-12-13
```

5. 按 [rules.md](rules.md) 核對 Jira 開發面板及 GitHub 明細。核對歷史 PR 時也要查網址與分支。Jira 顯示有 PR 但清單缺漏時，列出尚未比對的 PR，含沒有票號的 PR。正文、commit 及相似標題只提供線索。若無法取得明細或部分工時涵蓋範圍不明，正式執行時請使用者確認。唯讀預覽只列出待確認項目。
6. 僅在明細完整且範圍已核實後填入 `links` 並重跑。例如 `{"SUP-8":{"same":["https://github.com/org/api/pull/8"],"separate":["https://github.com/org/ui/pull/8"]}}`。

   - `same` 填入使用者提出、已合併且涵蓋同一份工作的 PR 網址，包括其他週的 PR。
   - `separate` 填入已確認屬於其他工作的 PR 網址。
   - 只有在確認使用者沒有相關 PR 後，才能將兩個欄位都設為空陣列。
   - 不得只憑 Jira 顯示的 PR 數量、標題或分支名稱填入 `same`。無法確認時，不要將該票加入 `links`。其他作者的 PR 不計入使用者的點數。

7. **套用結果後才進入流程第 5 步。** 從本次 GitHub 新增清單移除 `exclude_prs`（被較高順位涵蓋）和 `hold_prs`（待確認）。依完整 PR 網址比對。對沒有可辨識票號、但可能與未核實的 Jira 工作重疊的 PR，列為待確認。核對同範圍的手動列、估點及已取消列，無法排除重複就先暫緩。不得更動既有 PR 點數、Review 或行事曆。

`enabled=false` 時沿用原流程，略過規格票限制。整體失敗或腳本無有效輸出時，回報第一行顯示「Jira 這次沒有查到」及原因。放棄所有 Jira 異動，沿用 GitHub、Review、行事曆流程。單票錯誤只暫緩受影響的工作。

已按 Point 計點的票重開時，依 [rules.md](rules.md) 核對新增工時。確認屬於重開後的工作時，保留原 Point 列。若同週工時跨越重開時間，先請使用者核對工作範圍。唯讀預覽只列出待確認項目。

## Jira 寫入與回報

1. `add` 是可新增的完整 A:I 列。寫入前重讀受影響週別、成員、key、點數、來源、連結、日期、取消與工時 ID。重新取得來源證據並比對。資料變動時重算並重新確認。沿用 RAW、勾選框、排序與 Summary 檢查。未完成新成員加入流程前不得寫入。整批無變動時不寫入、不排序。
2. `differences` 列出週別、原值、重算值、差額與依據。若原值為空白或非數字，差額顯示「無法計算」。使用者可全部採用、逐筆採用、指定點數或保留原值。未回覆的項目維持原值。`missing` 列出查詢完整一週後仍找不到使用者工時紀錄的項目。另行詢問是否勾選「取消」。不得自動填 0 或刪列。
3. 更新同一來源的點數前，先取得使用者確認。依 `(member, key)` 重新查找，確認只有一筆相符的紀錄。已取消就略過。點數只用 `values update` 以 RAW 更新 E 欄。明確同意取消才把 I 改成布林 true。工時新增時將 `log_ids` 對應的 ID 陣列存入 H 欄備註。若既有工時的 ID 有變動，先列出新舊 ID，經使用者確認後再更新備註。使用 `batchUpdate` 的 `updateCells` 時，只指定 `note`，保留原有其他備註和 H 欄值。寫完立即讀回核對，若不符立即停止並回報。
4. `switches` 逐筆列出 previous 的週別、來源、連結、key 和點數，以及 replacement、總額與差額。即使等額也要確認。部分重疊先釐清範圍。完全重疊時，先請使用者明確同意取消舊列並新增替代列。取得同意後，在同一次 `spreadsheets batchUpdate` 中勾選舊列的 I 欄，保留原 key，並以 `appendCells` 新增替代列。原 GitHub E 欄不變。若已有替代列、重複 key、舊列已取消或無法一次完成，停止並重新核對。
5. `moves` 依 ID 一起核對原週和目的週。分別重新查詢這兩週的完整紀錄，列出兩週新舊日期、工時、點數和受影響的列。確認前保留兩週的原始紀錄。使用者明確同意後才可同批更新週合計、日期及工時 ID 備註。只有原週已無剩餘工時時，才勾選「取消」。若移入的週別已有有效紀錄，則更新該列。若無紀錄，才新增一列。不可自行重建已取消的紀錄。核對兩週排序、勾選框與 Summary。若使用者只同意修改點數，不得切換來源、取消或移動紀錄。
6. 回報依專案列出採用來源、排除及暫緩的 PR、`comparison` 的工時、Point、PR 點數、跨週累計與差額。分列新增、更新、略過、保留、待確認與錯誤。列出 `skipped`、`pending`、`errors` 及尚未處理的差異。待確認的建議點數不計入總計。既有有效列仍以 E 欄的點數為準。唯讀標示預計新增與實際寫入 0 筆。

## 手動補充

已啟用 Jira 時，口述或從對話整理的規格撰寫須先核對規格票。沒有規格票時，提示「請開立規格票並把工時登錄在規格票上」，不寫入手動補充列。已有票先核對 Jira 計點，避免重複。未啟用 Jira 時維持原流程。

口述補充（寫規格、訪談、文件等沒有 PR 或行事曆紀錄的工作）：確認項目、日期（台北）與類別，類別與預設點數依 `rules.md` 的手動項目判定，工時有不同再問使用者。以 `source=manual`、`key=manual:<date>:<title>`、有網址（artifact、文件連結）放 link、`取消=false` 寫入。文件工時無法從紀錄精確量測，可依內容與規模估算建議點數，但必須標示是估算，並經使用者確認後才寫入。使用者要求時，可掃描本機 Claude Code（`~/.claude/projects/*/*.jsonl`）與 Codex（`~/.codex/sessions/`）對話紀錄，依當週有活動的 session 整理候選項目；只列候選與建議點數，經使用者確認後才寫入。

## append 指令（僅限正式執行）
```bash
gws sheets spreadsheets values append \
  --params '{"spreadsheetId":"'$WORKLOG_SHEET_ID'","range":"'"'"'2026-W49 (11-30一~12-06日)'"'"'!A:I","valueInputOption":"RAW"}' \
  --json '{"values":[[...],[...]]}'
```
