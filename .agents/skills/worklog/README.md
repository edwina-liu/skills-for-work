# worklog 每週工時點數

worklog 會整理 GitHub 和 Google 行事曆的工作紀錄。啟用 Jira 後，也會納入 Jira 的紀錄。正式執行時，worklog 會將每週工時點數寫入 Google Sheet。

請在 Codex 或 Claude Code 的對話框輸入對應指令。

| 操作 | Codex | Claude Code |
|---|---|---|
| 預覽本週工時 | `$worklog --dry-run` | `/worklog --dry-run` |
| 預覽上週工時 | `$worklog 上週 --dry-run` | `/worklog 上週 --dry-run` |
| 預覽今天工時 | `$worklog 今天 --dry-run` | `/worklog 今天 --dry-run` |
| 預覽指定期間工時（按週彙整） | `$worklog 2026-12-01 ~ 2026-12-14 --dry-run` | `/worklog 2026-12-01 ~ 2026-12-14 --dry-run` |
| 寫入本週工時 | `$worklog` | `/worklog` |
| 寫入上週工時 | `$worklog 上週` | `/worklog 上週` |

## 事前準備

### 安裝並登入必要工具

| 工具 | 設定方式 |
|---|---|
| Python 3 | 執行 `python3 --version` 確認版本。建立週分頁需要 Python 3。啟用 Jira 需要 Python 3.9 以上版本。 |
| [GitHub CLI](https://cli.github.com/) | 安裝後執行 `gh auth login`。 |
| [Google Workspace CLI（`gws`）](https://github.com/googleworkspace/cli#installation) | 依下方步驟登入有權限使用 Sheet 和行事曆的 Google 帳號。 |

1. 若尚未設定 Google Cloud 專案，請依照 [快速入門指南](https://github.com/googleworkspace/cli#quick-start) 執行 `gws auth setup`。
2. 執行 `gws auth login` 登入 Google。
3. 確認授權範圍包含 `spreadsheets` 和 `calendar`。

### 安裝技能

Codex 會自動載入本專案的 worklog。若要在其他專案使用，建議依下列步驟全域安裝。

首次下載時，請在終端機執行以下指令。若已下載，請直接切換到本專案的根目錄。

```sh
git clone https://github.com/jamielee1999/skills-for-work.git
cd skills-for-work
```

依使用的工具建立符號連結。若已安裝同名技能，請先確認現有版本的來源，避免重複安裝。

**Codex**

```sh
mkdir -p ~/.agents/skills
ln -s "$PWD/.agents/skills/worklog" ~/.agents/skills/worklog
```

**Claude Code**

```sh
mkdir -p ~/.claude/skills
ln -s "$PWD/.agents/skills/worklog" ~/.claude/skills/worklog
```

### 更新技能

在本專案根目錄切換到要更新的分支，再執行 `git pull --ff-only`。透過符號連結安裝的 worklog 會同步更新。無須重新建立連結。

### 加入 Google Sheet

新成員第一次使用前，請先完成以下步驟。

1. 向維護者取得 Sheet 連結。請確認你有編輯權限。
2. 在 [tab_requests.py](tab_requests.py) 的 `MEMBERS` 加上你的名字。
3. 發 PR 並等待合併。
4. 在 `Summary` 的「各成員累計」與「各成員 × 週別」兩張表各加上你的名字。

### 設定環境變數

以 zsh 為例，在 `~/.zshenv` 加入以下設定。請將包含尖括號的文字換成實際值。

```zsh
export WORKLOG_MEMBER="<你的名字>"
export WORKLOG_SHEET_ID="<Sheet ID>"
```

- `WORKLOG_MEMBER` 必須與 `MEMBERS` 和 `Summary` 中的名字一致。
- `WORKLOG_SHEET_ID` 是 Sheet 網址中 `/spreadsheets/d/` 與下一個 `/` 之間的字串。

開啟新的終端機後，從該視窗啟動 Codex 或 Claude Code。

## 啟用 Jira 整合（選用）

worklog 透過 Teamwork Graph CLI（`twg`）讀取 Jira。

1. 依 [Atlassian 官方安裝指南](https://developer.atlassian.com/cloud/twg-cli/getting-started/installation/) 安裝 `twg`。本專案已測試 1.6.0。
2. 若安裝時尚未登入，請在終端機執行 `twg login`。
3. 在瀏覽器完成 Atlassian 授權。
4. 執行 `twg whoami` 確認登入帳號。
5. 執行 `twg doctor` 確認站台為 `guoshi.atlassian.net`。
6. 使用上方指令表中的「預覽上週工時」確認 Jira 查詢結果。

worklog 使用 `twg` 目前登入的帳號。無須另外建立 Jira API token。

若尚未安裝或登入 `twg`，worklog 會略過 Jira。此時仍會照常整理 GitHub 和 Google 行事曆的紀錄。

## 每週怎麼用

worklog 預設整理本週的工時。所有日期都以台北時間（Asia/Taipei）為準。每週從週一到週日。

### 預覽

加上 `--dry-run` 即可預覽所有已啟用來源的工時。未啟用 Jira 也能預覽。也可以直接說「幫我試算上週工時」或「預覽本週工時」。

預覽結果會標示「唯讀預覽｜實際寫入 0 筆」。每週會分別列出已記錄的點數、預計新增的項目與點數、既有資料的差異、略過原因及待確認項目。

![預覽示意圖。已記錄 4 點，預計新增 2 筆共 4 點，合計 8 點，未計入 Jira 待確認的 1.5 點。](images/dry-run.png)

預覽不會變更 Google Sheet。確認結果後，請移除 `--dry-run` 再執行一次。worklog 會重新查詢資料後寫入 Sheet。

### 正式執行

1. 若該週尚無分頁，worklog 會先建立分頁。
2. 每筆新工作寫入一列。
3. 寫入後，worklog 會按日期排列該週的所有紀錄。
4. worklog 會核對該週分頁與 `Summary` 的總計。
5. 最後回報寫入筆數、各類別的有效點數及略過的事件。

### 重複執行會重複計點嗎？

可以重複執行同一週的 worklog。已記錄的工作不會重複新增。預覽不會更動紀錄。正式執行時依下表處理。

| 情況 | 正式執行時的處理方式 |
|---|---|
| 符合計點條件的新工作 | 自動新增。手動補充的項目須先確認。 |
| 已有相同紀錄 | 略過。 |
| GitHub 或行事曆的資料與 Sheet 不同 | 列出差異，保留 Sheet 原值。 |
| Jira 重算的點數與 Sheet 不同 | 列出差額與計算依據。你確認後才更新點數。 |
| 查完一整週仍找不到原有的 Jira 工時 | 詢問是否勾選「取消」。原列會保留。 |
| 同一份工作要切換計點來源 | 即使點數相同，也會先詢問。你同意後才取消舊列並新增替代列。 |
| 同一筆 Jira 工時移到其他週 | 列出兩週的變動。你確認後才一併更新。 |
| 無法確認工作是否重複 | 暫緩可能重複的項目。已入帳的點數維持原值。 |
| 已勾選「取消」 | 保留取消狀態，不再新增同一筆工作。 |

下圖中，SUP-201 的點數從 2 點重算為 3.5 點。確認前仍以 2 點計入總計。

![正式執行示意圖。SUP-201 從 2 點重算為 3.5 點，差額為 1.5 點，確認前保留原值。](images/jira-update.png)

## 來源與計點

1 點約等於 1 小時。完整規則見 [rules.md](rules.md)。

| 來源 | 納入範圍 | 點數 | 類別 |
|---|---|---|---|
| GitHub PR | 使用者在組織內提出、於該週合併的 PR | 預估點數或固定點數 | 開發／維護／部署 |
| GitHub PR review | 使用者當週提交的 PR 審查紀錄（限其他作者的 PR） | 同一 PR 每週 0.5 點 | 開發 |
| Jira（選用） | 使用者登錄過工時的票和符合 Point 計點條件的票 | 優先採用該週的工時紀錄 | 部署／維護／規劃／文件／開發 |
| Google 行事曆 | 有明確起訖時間的活動（使用者主辦或受邀且未拒絕） | 依活動時長，以 0.5 點為單位四捨五入 | 規劃／其他 |
| 手動補充 | 訪談、文件等未記錄的工作 | 經使用者確認的預估點數 | 規劃／文件 |

### GitHub 和行事曆

worklog 優先採用 PR 說明中的「預估點數」。若 PR 沒有可用的數字，worklog 會查詢關聯 Issue 的「預估點數」。沒有可用的數字時，則依類別採用固定點數。

行事曆不採計全天、已拒絕或已取消的活動。活動標題和參與者名單不影響是否採計。

### Jira

同一位成員的同一份工作只計點一次。worklog 會依序選用第一個符合條件的來源。PR 審查和行事曆活動各自計點。

| 優先順序 | 計點來源 | 適用條件 |
|---|---|---|
| 1 | Jira 工時紀錄 | 你在 Jira 登錄了這份工作的工時。 |
| 2 | Jira Point | 你沒有登錄相關工時，且票單符合下方的 Point 計點條件。 |
| 3 | GitHub 預估點數 | 你提出的 PR 已合併。先查 PR，再查關聯 Issue。填寫 0 點也有效。 |
| 4 | GitHub 固定點數 | 已合併的 PR 和關聯 Issue 都沒有可用的預估點數。 |

PR 標題或分支名稱中的票號只用來找出可能相關的 Jira 票。worklog 會再核對兩者是否涵蓋同一份工作。若範圍不明，預覽會列出待確認的 PR。正式執行時，請說明哪些工作已計入 Jira。

#### 常見計點情境

以下範例假設工時由你登錄，PR 也由你提出且已合併。

| 情境 | 計點結果 |
|---|---|
| Jira 登錄 2 小時，Point 欄位填了 5 | 2 點 |
| Jira 票尚未完成，已登錄 3 小時 | 3 點 |
| 同一張票上週登錄 2 小時，本週登錄 3 小時 | 上週 2 點，本週 3 點 |
| 上週已按 Point 計入 5 點，本週重開後又登錄 1 小時 | 上週保留 5 點，本週新增 1 點 |
| SUP 票符合 Point 計點條件，Point 欄位填了 5 | 5 點 |
| Jira 登錄 2 小時，PR 預估 3 點，兩者是同一份工作 | 只計 Jira 的 2 點 |
| Jira 登錄 2 小時，PR 預估 3 點，兩者是不同工作 | 共 5 點 |
| Jira 未登錄工時，也未填寫 Point，PR 預估 3 點 | 採用 PR 的 3 點 |
| 無法確認 Jira 與 PR 是否重複 | 暫緩可能重複的項目 |

若 PR 已入帳 3 點，後來才在 Jira 登錄同一份工作的 2 小時，預覽會列出差額 −1 點。確認切換前仍保留原本的 3 點。

#### 有登錄工時的票

所有 Jira 專案都支援按工時計點。即使使用者不是該票的負責人，登錄的工時仍可計點。父票的工時會列為待確認。

worklog 會按週加總每位使用者在同一張票上登錄的工時。每張票每週記錄一列。若舊紀錄不足以判斷工時是否跨週移動，worklog 會請你核對原先的週報。

**即使只查今天，查到的票仍會計入整週工時。** 預覽和正式寫入都適用這項規則。

每週加總後，以 0.5 點為單位四捨五入。若同一張票當週累計工時未滿 15 分鐘，worklog 只會在回報中列出該筆工時。這筆工時不會寫入 Sheet。同一份工作也不會改採 Jira Point 或 GitHub PR 計點。

#### 沒有登錄工時的票

符合以下所有條件時，worklog 會採用票上的 Point。

- 專案支援 Point 計點。換算方式請參考 [Jira 專案對照表](rules.md#jira-專案對照表)。
- 使用者未在 Jira 登錄這份工作的工時。
- 這份工作尚未分週計點。
- 使用者是這張票目前的負責人。
- 這張票在指定期間內首次完成。
- 票上已填寫 Point（含 0）。

若 Jira 票曾更換負責人、曾多次完成或無法確認完成次數，Point 會列為待確認。父票的彙總 Point 也需要確認。

同一張票的 Point 每人只計一次。未填 Point 時，使用者提出且已合併的 PR 仍可依 GitHub 規則計點。

#### 如何讓其他 Jira 專案支援 Point 計點

所有 Jira 專案都支援工時計點。目前只有 SUP 支援 Point 計點。

若你的專案也需要使用 Point 計點，請提供以下資訊給維護者。

- Jira 專案代碼
- Jira 票單範例連結
- Point 的計算單位，例如 1 Point 等於 1 小時

尚未支援 Point 計點的專案，仍可依 Jira 工時或 GitHub PR 計點。

維護者請參考[新增 Jira 專案的 Point 設定](../../../README.md#新增-jira-專案的-point-設定)。

### 手動補充

請告訴 AI 工作項目、日期和大概工時。也可以請 AI 從本機的 Claude Code 或 Codex 對話中整理候選項目。

AI 會依工作內容和規模提供預估點數。缺乏估算依據時預設為 1 點。每個項目都要經使用者確認才會寫入。

若已啟用 Jira，請將撰寫規格的工時登錄在規格票上。若還沒有規格票，請先開票再登錄工時。worklog 不會將這類工作列為手動補充。

## 在 Sheet 上檢查工時紀錄

每週一個分頁，例如 `2026-W50 (12-07一~12-13日)`。最新一週排在 `Summary` 後面。

![週別分頁順序](images/tabs.png)

每列代表一筆工作。`source` 顯示工作來源。`category` 以顏色區分類別。可直接修改點數、類別或標題。

| Jira 來源（`source`） | 日期欄 |
|---|---|
| `jira-worklog` | 當週第一筆工時的工作日期 |
| `jira` | Jira 票的完成日 |

遇到未實際召開的會議或不算工作的活動，請勾選右側的「取消」。該列文字會變灰並加上刪除線。`Summary` 也會排除該筆點數。重新執行時，worklog 不會重複新增該列。

以下示意圖沿用預覽範例。新增兩筆工作後，SUP-201 仍保留原本的 2 點。第 9 列的站會已取消。當週有效點數為 8 點。

![週分頁示意圖。第 5 至 8 列包含 Jira 工時、行事曆、GitHub PR 和 Jira Point，第 9 列已勾選取消並顯示刪除線。](images/week-tab.png)

`Summary` 頂端顯示每位成員的每週有效點數。下方另有各週類別統計和成員累計。

![各成員的每週有效點數](images/summary.png)

## 常見問題

| 遇到的情況 | 檢查方式 |
|---|---|
| 缺少 `WORKLOG_MEMBER` | 請設定你的名字。worklog 不會代填 GitHub 帳號。 |
| 回報顯示「Jira 這次沒有查到」 | 請依回報的原因檢查登入狀態或網路連線。其他來源仍會照常處理。 |
| 我的 PR 沒出現 | 請確認 PR 作者與目前登入的 GitHub 帳號相符。再檢查合併時間是否落在指定期間內。若已啟用 Jira，請查看回報中的排除及待確認清單。同一份工作可能已由 Jira 計點。 |
| 會議沒出現 | 請確認會議有明確的起訖時間。已取消或已拒絕的會議不會列入。 |
| 總計和 Summary 不一致 | 回報開頭會列出兩個數字。請告知維護者檢查公式。 |
