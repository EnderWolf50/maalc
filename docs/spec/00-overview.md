# 00 概觀

本章說明 `maalc` v1 的目的與範圍：v1 做什麼、不做什麼、延後到 v1 之後的功能、目標環境、技術選型，以及其餘各章的分工。細節規則寫在後面各章，本章只列結論並註明來源。

## 目的

`maalc` 是用 MaaFramework 自動化 Limbus Company 鏡牢的工具。v1 的目標是無人看管、連續跑困難鏡牢，並在多支隊伍之間輪替。（#1）

本規格把各 ticket 的定案改寫成規範式條文，可以直接交給人或 agent 開工；「為什麼」連到 ADR，不在規格裡重寫。（#19）

## v1 做什麼

| 項目 | 內容 | 來源 |
|---|---|---|
| 鏡牢 | 普通與困難，第 1–5 層；難度可以逐層切換。v1 每局打到第 5 層；目標層數見下一列，第 6–15 層在 Deferred | #1、#8、#9 |
| 目標層數 | 鏡牢的任務選項 `run.target_floor`（5／10／15，預設 5）；大於 5 時要求整局困難（自動難度也跑困難），不符的隊伍讓鏡牢任務在開始時停下；大於 5 時入口開關切 ON、第 5、10 層後的提示依目標層數按 Confirm（#434），第 6、7 層的主題包頁、地圖與 `[INFINITY]` 結算視窗已有實機 fixture（#854），第 8 層以後與 EXTREME 提示待下一次探路局（#847） | #385、#813、#434 |
| 隊伍與輪替 | 隊伍數量不限，依隊伍佇列輪替（和隊伍清單的順序分開），用途不符就跳過 | #9、#19、#803 |
| 戰前編隊 | 依出戰順序方案重選出戰順序 | #9、#16 |
| 開局 | 依星光方案購買星光；依主要體系選初始飾品；依每隊清單觀測飾品，沒開就 Refuse | #9、#19、#54 |
| 戰鬥 | 只按勝率加開始；處理全滅、陣亡與戰鬥中的事件 | #1、#16 |
| 飾品、商店、合成 | 依隊伍的飾品清單購買、出售，先做想要的配方合成，再把清單放手的飾品合成一個 | #10 |
| 主題包與事件 | 依主題包方案挑主題包；事件用通用規則加事件覆寫表；依每隊順序選獎勵卡 | #11 |
| 地圖尋路 | 只看相鄰一欄，依權重貪婪選擇 | #12 |
| 困難模式 | Boss 後的選擇計入試煉分（1.117.0 實機在普通局也看到，未見官方公告，待確認）；Super Shop | #17、#28 |
| 結算 | 已通過第 5 層就 Claim，沒過就放棄獎勵；通過層數到達目標層數的局才依每週獎勵的任務選項切開關 | #8、#17、#19、#384 |
| 中途接續 | 從任何畫面啟動都能接手，以畫面為準 | #8 |
| 卡住處理 | 偵測卡住，分三級恢復，必要時重啟遊戲；停止時保存證據並發 webhook | #14 |
| 日常任務 | 每個日常一個任務，順序、勾選、排程在設定檔的任務清單與排程，次數、隊伍、重打與連戰是設定檔的任務選項（[ADR 0010](../adr/0010-one-pi-task-per-daily.md)、[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)）：經驗本、紐本（一律打最難的關；每日模式打今天還沒打的，自訂次數模式打設定的場數；腦啡肽模組不夠就跳過）、換腦啡肽模組、通行證任務領取、信箱 Claim All、狂氣換腦啡肽（預設 0 次）。鏡牢開局前也檢查腦啡肽模組 | #362 |
| 設定 GUI | 自製設定 GUI（`gui/`）編輯具名方案、隊伍、事件覆寫與試煉分數覆寫；介面提供繁中與英文，預設繁中。v1.0.0 的任務選項與執行在 MXU／MFAAvalonia（ADR 0013）；v2.0.0 改由設定視窗執行：任務清單、任務選項、模擬器、開始與停止、即時記錄、定時執行與自動更新都在視窗裡（[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)，#811） | #1、#18、#19、#811 |

驗收標準是無人看管、連續 10 局困難鏡牢、0 次停止；累計 30 局標記為穩定。詳見 [07-assets-and-testing.md](07-assets-and-testing.md)。（#14）

## v1 不做什麼

### Out of scope

以下功能不在 `maalc` 的規劃內：（#1）

- Refraction Railway、免費抽卡（Extraction）、自動換腦啡肽模組的常駐工具。v1.0.0 的排程與結束後動作由 MXU／MFAAvalonia 提供；v2.0.0 起的定時執行由設定視窗寫進 Windows 工作排程器（#811）。（#362）
- 安裝程式。發佈只用 GitHub Actions 產出一個 zip：bot、resource、內嵌 Python、設定 GUI 的執行檔放在同一個發佈目錄（做法參考 MaaPracticeBoilerplate 的 workflow）；v1.0.0 的 zip 另附 MXU，v2.0.0 不附，改由設定視窗執行並自動更新（#811、#813）。（#1、#4、#19，2026-10-14 定案；內嵌 Python 見 #33）
- 其他語言的遊戲畫面辨識。中文只有 PC 版裝了 LLC 中文化的簡體中文客戶端（#1010），模擬器上的簡體中文留在 #917。
- 戰鬥防禦選項、技能配置與配卡決策。
- 必買／必棄清單、第二體系等進階飾品策略。

### Deferred（v1 之後）

以下功能已決定延後，最終要做：（#1）

| 功能 | v1 的替代做法 | 來源 |
|---|---|---|
| 飾品升級 | 不升級，錢優先用於購買與刷新 | #10 |
| 依 HP 判斷治療 | 預設有人陣亡才復活 | #10 |
| 依主題包掉落飾品的體系評分 | 只依主題包方案挑選 | #11 |
| 依體系挑飾品卡（需 OCR 卡片文字） | 依每隊的獎勵卡順序挑選 | #11 |
| 尋路往前看兩欄並加總權重 | 只看相鄰一欄 | #12 |
| 15 層鏡牢（Parallel Superposition：INFINITY 第 6–10 層、EXTREME 第 11–15 層） | 目標層數設定與結算、時間上限的資料模型已做（#385、#384、#390）；入口的開關與第 5、10 層後的提示依目標層數切（#434）；第 6、7 層的主題包頁、地圖與 `[INFINITY]` 結算視窗已有實機 fixture（#854），第 8 層以後與 EXTREME 提示待下一次探路局（#847） | #1、#434 |
| Dark UI 外觀 | 只支援 Default，使用者維持 Default | #48 |
| Skip（掃蕩） | 實際打戰鬥，不按 Skip | #362 |
| 依星期換隊伍 | 每個日常用一支固定隊伍 | #362 |
| 選關功能 | 一律打最難的關 | #362 |
| 通行證等級獎勵 | 只領每日、每週、季度（Seasonal）任務獎勵 | #362 |
| PC 版客戶端（PC 視窗：MaaFramework 自訂控制器包 Win32 控制器，[ADR 0017](../adr/0017-pc-window-behind-a-custom-controller.md)），原本列在 Out of scope，2026-11-23 納入 v2 | 只跑 Android 模擬器；設定檔與執行器協定已有裝置種類（#939）；選 PC 時執行器連上遊戲視窗、截圖，還不送輸入，第一次輸入就停下（#940） | #922、#939、#940 |

## 目標環境

| 項目 | 規範 | 來源 |
|---|---|---|
| 模擬器 | 驗收以 MuMu 12 為準（實測版本 MuMu Player Global 6.8.3.0）；其他 ADB 模擬器只要求能用 | #1、#7 |
| 連線 | ADB；截圖與輸入方式交給框架自動偵測，能連上、能點擊即可，不指定 `EmulatorExtras` | #7、#22 |
| 解析度 | 任何 16:9 解析度；MaaFramework 預設把截圖縮到短邊 720，素材以 720p 製作 | #1、#7 |
| 遊戲 | Android 版 Limbus Company，套件名 `com.ProjectMoon.LimbusCompany`，實測版本 1.116.2 | #2、#7 |
| 遊戲語言 | 模擬器：英文客戶端（官方語言只有韓、日、英，沒有中文）。PC：英文客戶端，或裝了 LLC 中文化的簡體中文客戶端，在設定視窗的 PC 裝置設定選（`device.pc_language`，預設英文；[ADR 0018](../adr/0018-pc-zh-cn-layer-and-game-text-keys.md)）。簡體中文只支援 LLC 中文化，不自動偵測 | #1、#2、#1010 |
| 輸入 | 戰鬥只用觸控；`P`／`Enter` 按鍵不保證有效，不依賴 | #2、#16 |
| 遊戲設定 | 使用者必須在遊戲設定裡關掉戰鬥中的旁白等待 | #16 |
| 遊戲 UI 外觀 | 使用者必須把遊戲設定的 Change UI Design 維持 Default；Dark 未驗證，延後支援 | #48 |

非 16:9 解析度的行為未驗證，不在支援範圍。（#2）

## 技術選型

| 項目 | 選擇 | 來源 |
|---|---|---|
| 框架 | MaaFramework 5.16.1（Python 綁定 `maafw`，實機記憶體驗收見 #183） | #4、#7 |
| 架構 | 流程寫在 Pipeline 的 `MirrorHub`，決策寫在 Python Agent（[ADR 0002](../adr/0002-pipeline-hub-and-agent-decisions.md)） | #8 |
| Agent | Python。執行器（`runner/`）用它自己的 Python 啟動 `agent/main.py`（`runner/session.py` 的 `agent_command`）；`interface.json` 的 `agent.child_exec`／`child_args` 留給開發工具（MaaDebugger）啟動它 | #1、#4、#812 |
| 專案骨架 | 以 MaaPracticeBoilerplate（MIT）為起點，手動搬入所需檔案，保留其版權聲明 | #4 |
| 執行介面 | v2.0.0 由設定視窗的執行器跑任務（[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)，#811）。ProjectInterface V2（`interface.json`）只留控制器、資源、各任務的入口與 Agent 的啟動設定，給開發工具（MaaDebugger、`maa-tools check`）用。v1.0.0 由 MXU 或 MFAAvalonia 執行，任務選項在 `interface.json`（ADR 0013） | #1、#6、#19、#813 |
| 設定 GUI | Tauri 2 + React/TypeScript，放在 `gui/`，是 v1 新增的交付物。v1.0.0 只編輯設定，不執行 bot（[ADR 0006](../adr/0006-settings-gui-writes-one-settings-file.md)）；v2.0.0 起也負責執行（[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)，#811） | #19、#811 |
| 設定 | 隊伍、方案、飾品清單、覆寫表、每個任務的任務選項、任務清單、模擬器與排程放在 `<root>/config/settings.json`，由設定 GUI 寫入、Agent 讀取，格式由 `settings.schema.json` 描述（[ADR 0006](../adr/0006-settings-gui-writes-one-settings-file.md)、[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)）；遊戲資料放資料檔（[ADR 0005](../adr/0005-game-data-files-separate-from-user-settings.md)） | #9、#11、#19、#813 |
| 辨識 | 文字與數字用 OCR（`ppocr_v6/small`），圖示與按鈕用自製模板；地圖節點先找 Bus 再比對相鄰格位，不用整張地圖的偵測模型 | #3、#13 |
| 授權 | 程式碼 PolyForm Noncommercial 1.0.0（非商用，[ADR 0008](../adr/0008-noncommercial-license-and-llc-names.md)）；LLC 衍生的資料檔 CC BY-NC-SA 4.0。AGPL 專案（AALC、MaaLimbus、Lix）可以讀、不能抄，程式碼、圖片和模型都不複製；不用 Ultralytics 訓練模型（[ADR 0001](../adr/0001-mit-and-no-agpl-derived-assets.md)） | #1、#3 |

## 用語

規格中的領域用語以 repo 根目錄的 [GLOSSARY.md](../../GLOSSARY.md) 為準。本規格的「v1」「v2」是規劃範圍（里程碑），不是發佈版本，見 GLOSSARY.md 的「規劃範圍 v1／v2」。遊戲名詞（罪人名、體系、主題包、飾品、星光加成、按鈕文字）保留英文原文，和英文版遊戲畫面一致。（#18、#19）

## 各章分工

| 章 | 內容 |
|---|---|
| [00-overview.md](00-overview.md) | 本章：目的、範圍、環境、技術選型 |
| [01-architecture.md](01-architecture.md) | `MirrorHub`、導航、全域彈窗、Pipeline 與 Agent 分工、中途接續、一局的流程 |
| [02-screens.md](02-screens.md) | 畫面清單與每個畫面讀什麼、做什麼 |
| [03-decisions.md](03-decisions.md) | Agent 的決策規則：輪替、飾品、商店、主題包、事件、尋路、Boss 後選擇 |
| [04-settings.md](04-settings.md) | 設定檔結構：鏡牢與日常的任務選項、全域選項、方案、隊伍、覆寫、任務清單、模擬器、排程、檢查 |
| [05-game-data.md](05-game-data.md) | 資料檔格式：主題包清單與預設方案、事件覆寫表、尋路權重、Cost 對照表與商店數字、試煉表 |
| [06-recovery.md](06-recovery.md) | 卡住偵測、三級恢復、停止與通知 |
| [07-assets-and-testing.md](07-assets-and-testing.md) | 素材製作、測試、驗收 |

（#19）
