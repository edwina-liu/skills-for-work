# Skills for work

## [worklog](.agents/skills/worklog/SKILL.md)

worklog 會將工作紀錄換算成週報點數。

- 預設來源為 GitHub PR、PR 審查與 Google 行事曆。
- 若要啟用 Jira，請安裝並登入 Teamwork Graph CLI（`twg`）。
- 啟用 Jira 後，沒有連結 PR 的工作也能計點。
- 每位成員的同一份工作只計點一次。
- 計點時優先採用使用者在 Jira 登錄的工時。
- 切換計點來源或跨週移動工時前，worklog 會先請使用者確認。

首次使用前，請先完成 [worklog 設定](.agents/skills/worklog/README.md)。

請在 Codex 或 Claude Code 的對話框輸入對應指令。

| 操作 | Codex | Claude Code |
|---|---|---|
| 預覽本週工時 | `$worklog --dry-run` | `/worklog --dry-run` |
| 預覽上週工時 | `$worklog 上週 --dry-run` | `/worklog 上週 --dry-run` |
| 寫入本週工時 | `$worklog` | `/worklog` |
| 寫入上週工時 | `$worklog 上週` | `/worklog 上週` |

### 開發與測試

| 程式 | 職責 |
|---|---|
| [jira_client.py](.agents/skills/worklog/jira_client.py) | 透過 `twg` 查詢 Jira，處理分頁與查詢錯誤 |
| [jira_rows.py](.agents/skills/worklog/jira_rows.py) | 執行試算、計算點數並產生週報資料列 |
| [jira_reconcile.py](.agents/skills/worklog/jira_reconcile.py) | 核對 PR 關聯、重複計點、來源切換與跨週異動 |

在專案根目錄執行 [worklog 離線測試](tests/worklog/)。

```sh
python3 -B -m unittest discover -s tests/worklog -v
```

測試使用模擬資料。安裝 skill 時不需要複製 `tests/`。

#### 新增 Jira 專案的 Point 設定

各 Jira 專案的 Point 欄位與計算單位可能不同。現有設定請參考 [Jira 專案對照表](.agents/skills/worklog/rules.md#jira-專案對照表)。

1. 確認新專案的代碼、Point 欄位 ID 與計算單位。
2. 在 [jira_rows.py](.agents/skills/worklog/jira_rows.py) 的 `POINT_FIELDS` 加入專案代碼與欄位 ID。
3. 程式目前直接採用欄位原值。若 1 Point 不等於 1 小時，請先確認換算規則並實作換算邏輯。
4. 更新 [rules.md 的專案對照表](.agents/skills/worklog/rules.md#jira-專案對照表)與 [worklog 使用說明](.agents/skills/worklog/README.md#如何讓其他-jira-專案支援-point-計點)。
5. 補上單元測試，涵蓋 Point 有值、明填 0、未填及工時優先的情境。執行上述測試後，再用 `--dry-run` 核對新專案的實際票單。
6. 向本專案提交 PR。

#### 如何增加其他來源

1. 在 [SKILL.md](.agents/skills/worklog/SKILL.md) 的流程中說明資料取得方式。
2. 為每列提供穩定的 `key`，例如 `jira:123`。worklog 依成員和 `key` 辨識重複紀錄。
3. 在 [rules.md](.agents/skills/worklog/rules.md) 補上類別判斷與點數規則。
4. 在 `source` 欄使用新的來源名稱。
5. 在 `link` 欄放入原始網址。
6. 向本專案提交 PR。
