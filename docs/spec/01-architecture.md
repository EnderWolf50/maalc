# 01 架構

本章說明 `maalc` 的整體架構：`MirrorHub` 的結構、從主畫面到鏡牢入口頁的導航與入口頁的分流、Pipeline 與 Agent 的分工、中途接續與隊伍佇列、執行記錄 `runs.jsonl`、各畫面讀取的資訊，以及一局從頭到尾的流程。各畫面的細節見 [02-screens.md](02-screens.md)，決策規則見 [03-decisions.md](03-decisions.md)，卡住與恢復見 [06-recovery.md](06-recovery.md)。

## 分工：流程放 Pipeline，決策放 Agent

- 鏡牢的流程必須寫在 Pipeline。每種畫面的辨識必須各自寫在自己的 Pipeline 節點；不用單一 custom recognition 對全螢幕做分類。（#8）
- 需要判斷的選擇必須寫成 Agent 的 custom action 或 custom recognition，包括地圖節點、飾品、主題包、商店、星光、獎勵卡、事件選項、Boss 後的選擇、戰前的出戰順序。（#8、#9、#11、#17）
- 不採用把整局寫在程式碼迴圈裡的做法（MaaLimbus、AALC）。理由見 [ADR 0002](../adr/0002-pipeline-hub-and-agent-decisions.md)。（#8）
- 隊伍、方案、飾品清單、覆寫表與每個任務怎麼跑的單一的值（任務選項與全域選項），由設定 GUI 寫進 `<root>/config/settings.json`（[ADR 0006](../adr/0006-settings-gui-writes-one-settings-file.md)、[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)）。Agent 在任務開始時讀取並檢查。格式見 [04-settings.md](04-settings.md)。v1.0.0 的任務選項在 client，隨任務送給 Agent（ADR 0013）。（#6、#19，2026-10-14 定案；#813）
- 遊戲資料（主題包清單與預設主題包方案、事件覆寫表、尋路權重、Cost 對照表與商店數字、試煉表）放在 `resource/base/data/` 的 YAML 資料檔，由 Agent 讀取（[ADR 0005](../adr/0005-game-data-files-separate-from-user-settings.md)）。格式見 [05-game-data.md](05-game-data.md)。（#11、#12、#17、#19）
- `tools/install.py` 把官方 `maafw` wheel 的二進位複製到 `install/maafw/`。設定視窗與 `tools/live/bot.py` 透過執行器載入這份檔案，測試與離線工具預設直接載入 wheel 的同一份二進位。v5.16.1 包含批次 OCR 細條修正（MaaXYZ/MaaFramework#1573）及清理快取時保留執行中與排隊任務的修正（MaaXYZ/MaaFramework#1605）。（#157、#176、#183）
- 鏡牢的 `PickThemePack` 從已知樓層進到第 2 層或更後面時清除 Tasker 的辨識、動作與節點歷史。第 1 層以及接續時首次看到的主題包頁先保留快取，讓執行器有時間讀取上一項任務的結果。清除保留 `max_hit` 用的命中次數和執行中、排隊任務的基本資料。已完成任務的結果會被清除，執行器用已讀到的完成結果回報，若結果已消失且後面的任務已啟動，就回報失敗原因。（#183）
- Agent 的 `main.py` 在 `<root>/maafw/` 存在時，把沒設過的 `MAAFW_BINARY_PATH` 設成它，所以 Agent 也從 `maafw/` 載入。Agent 程序只載入 `MaaAgentServer.dll` 和它要的 `MaaUtils.dll`、`opencv_world4_maa.dll`、`DirectML.dll`，不載入 `MaaFramework.dll`：辨識在執行任務的程序（執行器、`bot.py tasker`；v1.0.0 是 client）裡跑。發佈 zip 的內嵌 Python 因此不帶 wheel 的 `maa/bin/`，MaaFramework 的二進位只有 `maafw/` 一份。v1.0.0 的 MFAAvalonia 只從它自己的 `runtimes/win-x64/native/` 載入 MaaFramework，不讀 `maafw/`；v2.0.0 起不再支援 MFAAvalonia（[ADR 0015](../adr/0015-settings-window-runs-the-tasks.md)）。（#497）

| 層 | 負責 | 不負責 |
|---|---|---|
| 設定 GUI | 編輯、檢查並寫入設定檔；重置某隊的時間記錄 | 執行 bot（第一階段） |
| Pipeline | 畫面辨識、畫面分派、固定的點擊序列、全域彈窗、導航、`max_hit` 與 `timeout` | 依設定或資料做選擇 |
| Agent | 依設定與資料做選擇、讀數字並核對結果、領獎後移動隊伍佇列、卡住偵測的計數、`runs.jsonl`、停止時的 webhook | 決定目前在哪個畫面 |

## MirrorHub

- `MirrorHub` 是鏡牢流程的分派節點。每種鏡牢畫面都必須列在它的 `next` 裡，並標上 `[JumpBack]`；每個畫面處理完就回到 hub，重新判斷畫面。（#8）
- `next` 的順序就是優先權。全域彈窗必須排在最前面（只有卡住偵測的 `Stuck` 節點排在它們之前，見 [06-recovery.md](06-recovery.md#實作31)），各子流程也引用同一組全域彈窗節點。（#8）
- 用 OCR 認的畫面不直接列在 `next`，而是依同樣的順序列在 `HubText` 裡。`HubText` 由 Agent 自己讀一次，只把可能的畫面排進它的清單（`max_hit` 已用完的畫面不排，#991：MaaFramework 會略過它，`HubText` 卻每一眼都命中、什麼都沒做，hub 的逾時每次重算，沒有看門狗的 `GoHome` 會永遠停在那裡；有自己看門狗的 hub 可以設 `keep_used_up` 照舊排它，目前只有 `MailText`，見〈`ClaimMail`〉），每個畫面再用自己的 OCR 確認；它只用 `And` 裡的 OCR 判讀，模板留給節點自己確認。這是各 hub（`MirrorHub`、`GoHome`、經驗本與紐本、`ClaimMail`）的 OCR 畫面唯一的讀法，理由是準確與戰鬥中的速度，不是記憶體（#157）：
  - **記憶體已修好**：MaaFramework 會把同一個 `next` 清單裡的 OCR 合成一批，再把跨過 roi 邊緣的字框切成 1 px 細條重讀，戰鬥中一次 7.6 s、Tasker 從 4 GB 漲到 12 GB 不回落。官方版自 5.16.0 起讓被 roi 切到不到一半高度的字框改跑獨立的 det+rec（MaaXYZ/MaaFramework#1573）。目前批次 OCR 的清單只有等遊戲開機的 `HomeGameAway` 與 `RecoverStartApp`（各 5 個 OCR，外接矩形 585 × 420 px，用 `tests/test_pipeline.py` 的 `batch_plan` 算，2026-11-07），不在戰鬥中、也在 960 px 內。
  - **準確**：det 會把寬或高超過 960 px 的圖縮小，小字因此讀錯。5.14.3 的批次 OCR 把整批 roi 的外接矩形交給一次 det，wheel 與 fork 都是（上游 MaaXYZ/MaaFramework#1531 改成依 960 px 分組，5.15.0 才有）；`MirrorHub` 的 roi 橫跨 1210 px。`HubText` 自己把 roi 由左到右分組（每組最寬 960 px），把各組疊在同一張畫布上只跑一次 det（每個視窗都是一次 det，分視窗讀的成本隨視窗數增加）；疊起來超過 960 px 高時（`MirrorHub` 的 `HubText`）改成每段最寬 960 px 的視窗分次讀。
  - **戰鬥中的速度**：戰鬥中每輪都會先看的三個伺服器彈窗（`Connecting`、`RetryPopup`、`PopupButton`）都先比模板，模板沒中就不跑 OCR。#166 的實機（三局都載入 fork DLL）：A/B 的 A 臂（HARD）裡這三個 OCR 每個戰鬥輪各跑一次，一局 2141 個戰鬥輪共 405 s，戰鬥輪中位數 206 ms；加上模板閘門後的 NORMAL 一局，戰鬥輪中位數 48 ms。新加進 `BattleHUD` 清單的畫面照這個做。
  - 勝利畫面的 VICTORY 只有 det 找不到框、整個 roi 交給 rec 時才讀得出來，`HubText` 的那一次讀不到，所以 `Victory` 放在 tail，每輪都自己檢查。`next` 只剩 `Stuck`、`BattleHUD`（戰鬥畫面：回合或暫停鍵，伺服器彈窗仍先看）、`Connecting`、`HubText`、`NoBatchOCR` 後的 `Victory`（唯一直接列在 `next` 的 OCR）和幾個模板畫面。
- 點下地圖節點之後出現什麼畫面，由 `MirrorHub` 依畫面判斷，不依預期的節點類型走分支；兩者不符時只記錄。（#12）
- 看到 `VICTORY` 就算戰鬥結束；Confirm 有出現才按，之後的畫面交給 `MirrorHub`。實機：`VICTORY` → 載入畫面（`Combat Tips`）→ 地圖頁；Focused、異想體戰與 Boss 之後先出現飾品選擇頁或獎勵卡頁。（#16、#19；實機：captures/63_battle_victory.png、captures/64_loading_combat_tips.png）
- `MirrorHub` 的 `timeout` 為 60 秒，逾時經 `on_error` 交給卡住處理；載入畫面另看畫面有沒有在動（不動 80 秒、最長 150 秒）。`on_error` 路徑裡 `[JumpBack]` 不生效，恢復後必須明確回到 `MirrorHub`。細節見 [06-recovery.md](06-recovery.md)。（#14）

### 全域彈窗

以下彈窗排在 hub `next` 的最前面：（#8、#14、#16）

| 彈窗 | 處理 | 來源 |
|---|---|---|
| Retry（連線失敗） | 按 Retry | #8 |
| 連線中 | 等待 | #8 |
| `i` 的說明頁（`HelpPager`） | 返回鍵關閉 | #8、#85 |
| 自己跳出的教學提示 | 待截圖確認（是不是同一種說明頁） | #8、#85 |
| 公告（`Notices`） | 返回鍵關閉 | #85 |
| 信箱（`Mailbox`） | 按 Close，不按 Claim All。例外：任務 `ClaimMail` 自己開信箱、按 Claim All，用的是它自己的節點（`mail.json`），全域的這一列不變 | #85、#372 |
| 設定選單（`SettingsMenu`） | 按 Return，不按 Quit Game | #85 |
| 每週重置通知 | 關閉（2026-11-12 的重置沒有跳出，待截圖確認） | #8、#14 |
| 舊局過期對話框（`PreviousSessionExpired`，入口頁；標題 `Notifs`、內文 `The previous session has expired.`） | 按 Confirm，再由 `Settle` 處理跳出的 Exploration Reward；Confirm 之後的畫面尚未實機驗證 | #85 |
| 經理升級彈窗（`ManagerLevelUp`，`Manager Level Increased!`；列在 `ServerPopups`，各 hub 都先答它） | 按它自己的 Confirm；不是結算頁的 Confirm（[02-screens.md](02-screens.md)） | #85 |
| 簽到活動視窗（`AttendanceCheck`，左上 `… Attendance Check Event`；列在 `ServerPopups`，各 hub 都先答它） | 按右上的 ×；絕不按 `Attendance Catch-up`（補簽要 130 Paid Lunacy）（[02-screens.md](02-screens.md)） | #1023 |
| 無限鏡牢彈窗 | 第 5 層後、第 10 層後的提示各一個節點，依目標層數按 Confirm 或 Cancel：只有目標超過那一層才 Confirm（[02-screens.md](02-screens.md)） | #8、#17、#434 |
| 其他升級彈窗 | 關閉 | #16 |
| 維護公告 | 直接停止 | #14 |
| 標題畫面的資料下載對話框 | 按 Confirm，等下載完（卡住偵測暫停） | #86 |
| 單鈕彈窗（後備） | 畫面中央只有一個 Close／Confirm／OK 的彈窗，按它；有兩個按鈕的問句不按 | #85、#86 |

現狀（#85）：自己跳出的教學（`i` 打開的說明頁已做，自己跳出的還沒截到）、每週重置通知、其他升級彈窗（`Pass Level Up`、`Manager Level Increased!` 以外）還沒有專用節點，沒有截圖；`Recover` 在 `MirrorHub` 認不出畫面逾時時把畫面存到 `logs/unknown/`，下次遇到就有截圖可補。無限鏡牢的兩個彈窗（依目標層數 Confirm 或 Cancel，#434）已做，素材是遊戲說明頁裡的彈窗圖與用它合成的圖；第 5 層後的提示已換成實機截圖（#852），第 10 層後的由 #854 補。

## 導航到鏡牢入口頁

- 從主畫面或其他畫面進入鏡牢入口頁的導航，必須另外做成一串節點，不放進 `MirrorHub`；做法仿照 MaaEnd 的 SceneManager。（#8）
- L2、L3 恢復之後也走這串導航回到入口頁。（#14）
- 鏡牢從紐本頁起跑（`LuxPanel`：EXP／Thread 分頁、Thread 的 Level Select）：`MirrorHub` 先跑 `GoHome` 回主畫面（`MirrorFromLux`，`GoHomeRun`），再走這串導航，不等 60 秒認不出畫面再 L1。其他認不得的頁面仍走 60 秒逾時。（驗收 #5 K3）

### 回主畫面（`GoHome`）

- 日常任務的第一步和最後一步都走 `GoHome`（`navigation.json`），下一個任務因此一定從主畫面開始。（#365）
- 一個 hub，依序處理：遊戲凍在標題畫面（`HomeFrozen`，重開遊戲，見下）、連線中（`HomeConnecting`，等 `CONNECTING` 消失，最多連續 60 秒，見下）、說明頁、全域彈窗（`HomeText`，讀法與理由同〈MirrorHub〉的 `HubText`；伺服器與用戶端的彈窗列在 `ServerPopups` 一份，`MirrorHub` 的 `HubText`、`HomeText`、`MailText` 用 `base` 引用它；排在彈窗之後的是鏡牢的 Dungeon Progress 面板，`HomeProgressPanel`，見下）、**到了主畫面**（Window 分頁亮起，`HomeReached`，任務成功結束）、標題畫面（`NavTitle`，點了等右上出現 `CONNECTING`）、底部分頁列在但 Window 沒亮（點 Window 分頁，`HomeWindowTab`，等到 `HomeReached` 中才交回：點下去後分頁先在舊頁面上亮一圈光暈（錄影裡 2 次點擊各 0.23、0.37 s），兩個 Window 模板都不中，只等分頁本身不中時 hub 下一眼會按返回鍵，#496）、遊戲不在前景（`HomeGameAway`，`StartApp`，最多 3 次）、戰鬥（`HomeInBattle`，見下）、鏡牢地圖（`HomeMirror`，見下）、都不是就按返回鍵（`HomeBack`，最多 5 次），用完再點左上返回箭頭（`HomeBackArrow`，最多 2 次，見下）。
- 標題畫面（#495、#506）：標題留在 `CONNECTING` 底下，模板照樣命中，所以點擊等的是 `CONNECTING` 出現，不是標題離開（實機 2026-11-08：兩次點擊後都在 0.6 秒內出現，亮了最多 28 秒）。標題的故障特效（同一段錄影 40 秒裡 3 次，間隔 12、20 秒）讓整個畫面扭曲 0.9–1.3 秒，期間每個模板都認不出標題（`NavTitle` 0.51–0.61，門檻 0.8），所以 `HomeBack` 先等 2 秒（`StaysUnknown`，最長那次的約 1.5 倍）：`GoHome` 認得的畫面（它 `next` 裡的其他節點）這段時間裡出現就不按，交給 hub 的下一輪；原本會在標題上按返回鍵再點一次標題。遊戲凍在標題時標題每一眼都認得出來，`GoHome` 不會逾時（`NavTitle` 的 `[JumpBack]` 每次給它新的 60 秒），原本會一直點：標題的點擊 2 次都沒等到 `CONNECTING`、整段等待畫面逐像素不變，就判定凍住（規則同主畫面，見 [spec 06](06-recovery.md)「標題點了沒反應」），`HomeFrozen` 照 `HomeLost` 的方式重開遊戲。
- 連線中（#540）：`GoHome` 看到右上的 `CONNECTING` 就等它消失（`HomeConnecting` 的 `next` 是 `inverse` 的 `HomeConnected`），最多連續 60 秒。60 秒是使用者選的（2026-11-08），只用在 `GoHome`：`MirrorHub` 看門狗的上限（`recovery.WAIT_CAP`）仍是 150 秒。代價有兩個。實機看過最長的一段 `CONNECTING` 是 31.7 秒（#547 的實機，一次登入裡的 6 段），60 秒不到它的 2 倍，網路慢時可能把還在連線的遊戲當成凍住而重開。連不上伺服器時遊戲自己約 130 秒後才跳出錯誤與 Retry（#84），60 秒比它短，伺服器暫時連不上時 bot 會在遊戲跳錯誤之前就重開，該任務的 2 次重開用完就走停止程序、任務失敗。到了還亮著，就當遊戲凍在 `CONNECTING` 底下，走 `HomeConnectingLost`：和 `HomeLost` 一樣重開遊戲（`restart_game`，算進該任務的 2 次與連續失敗），再從標題重跑 `GoHome`。原本每看到一次 `CONNECTING` 就跳回 `GoHome`，60 秒逾時重新算，凍住時永遠不會重開（遊戲模型：40 秒看了 5181 次）。`CONNECTING` 一消失（例如進了載入畫面）就回到 `GoHome`，下次出現再重新算 60 秒；凍住的遊戲畫面不變，`CONNECTING` 不會消失。推測，實機沒看過（模擬器沒有 root，凍不住遊戲）。
- 彈窗排在 `HomeReached` 前面：設定選單蓋著主畫面時 Window 分頁仍是亮的。其他分頁亮起、彈窗壓暗分頁列時，Window 模板的分數最多 0.80，門檻 0.9。
- 畫面是戰鬥（`BattleHUD` 認的戰鬥畫面、暫停選單）：不按返回鍵，走 `Halt`，停止程序後整串清單結束（`whole_list`，同帳號層級的停止，這次啟動之後的任務也在入口失敗）。上一個任務停在戰鬥裡時（例如紐本 60 秒認不出畫面），下一個任務的 `HomeBack` 會在戰鬥裡按返回：戰鬥中的返回鍵開暫停選單，Give Up 一點就是戰敗，而放棄戰鬥不是 bot 該做的；後面每個任務都會遇到同一場戰鬥，所以停整串，讓使用者手動結束戰鬥再重開清單。選在 `GoHome` 而不是讓失敗的任務自己停整串：每個任務的開頭都經過它，使用者手動開清單時遊戲正在戰鬥也一樣擋下。事件頁（劇情、選項）不認、不停：紐本和鏡牢的事件畫面長得一樣，靠畫面分不出來（使用者決定，2026-10-28），所以照舊按返回鍵（`HomeBack`，最多 5 次；實機在紐本劇情頁按 5 次畫面不變），用完走 `GoHomeLost` 的 L3。鏡牢事件頁的返回鍵會打開 Dungeon Progress 面板，下一眼由 `HomeProgressPanel` 走 L2（見下，#991）。絕不自動 Give Up。（live-4 J2、驗收 #5）
- 鏡牢地圖（#958）：清單在鏡牢打到一半停止、再按開始時，畫面停在地圖或開著的 Dungeon Progress 面板。地圖上的返回鍵只會開、關這個面板（[spec 06](06-recovery.md)，實機 2026-10-16），原本 `HomeBack` 的 5 次返回鍵就是開、關、開、關、開，之後 `GoHomeLost` 重開遊戲（實機 2026-11-25）。`HomeMirror` 認地圖（`MirrorMap` 的模板；面板開著時地圖的按鈕照樣認得到，但面板先由 `HomeText` 的 `HomeProgressPanel` 認走，見下；`GoHome` 的 `next` 不列 OCR），走 L2 的做法：`context.run_task("RecoverL2")`，地圖上點右上齒輪、面板點 To Window、`Pause Exploration` 按 Confirm，回到主畫面。這一局成為暫停中的局，清單裡的鏡牢任務照常從入口頁 Resume 接續。絕不按 Forfeit。最多 2 次（`max_hit`）：L2 沒成功就再試一次；之後 `HomeBack` 不再按（地圖是 `GoHome` 認得的畫面），等 `GoHome` 60 秒逾時走 `GoHomeLost` 的 L3（原本是 5 次返回鍵後 L3）。地圖上蓋著的視窗（GET!、第 5／10 層後的提示、Hidden Battle、Forfeit 與 Pause Exploration 對話框）底下地圖照樣認得到，`RecoverL2` 會在視窗底下點齒輪，效果沒有驗證（實機與模型都沒跑）。`HomeBack` 按鍵後等不到 `GoHome` 認得的畫面時，log 寫 `no screen GoHome knows after N s`（原本是 `no change`，但畫面可能有變，只是變成 `GoHome` 不認得的畫面）。
- Dungeon Progress 面板（#991）：事件頁按返回鍵也會打開這個面板，這時底下不是地圖，`HomeMirror` 認不到，原本走 `HomeBack`：返回鍵開、關面板，最後 `GoHomeLost` 重開遊戲。`HomeProgressPanel` 用面板自己的字認它，不論底下是什麼：標題 `Dungeon Progress` 加 To Window 按鈕的 `Window`（只有標題時入口頁的 Resume 對話框也讀得到）。OCR 所以排在 `HomeText` 的清單裡（彈窗之後），也就排在 `HomeMirror` 之前：地圖上開著的面板也由它處理，點的和 `HomeMirror` 一樣（To Window、Confirm）。做法同 `HomeMirror`（`RecoverL2`，面板上直接點 To Window，不先點齒輪），這一局成為暫停中的局，清單裡的鏡牢任務 Resume 接續；絕不按 Forfeit。不另外判斷底下是不是地圖：`HubText` 排進清單、節點自己卻沒中的畫面，會讓 `HomeText` 每一眼都命中、什麼都不做，`GoHome` 永遠不逾時。最多 2 次（`max_hit`）；用完後 `HomeText` 不再排它（見〈MirrorHub〉的 `HubText`），地圖上接著是 `HomeMirror` 的 2 次，其他頁是 `HomeBack` 與 `GoHomeLost` 的 L3。所以地圖上開著面板時，L2 沒成功最多試 4 次才 L3（原本 2 次）。離線模型（`tests/test_go_home.py`，真實截圖）跑過事件頁與地圖上的面板；實機沒跑。
- 返回鍵用完之後的左上返回箭頭（#937）：實機 2026-11-25 紐本選擇頁、2026-11-14 通行證頁，返回鍵按 5 次畫面都沒變（按鍵有送出，原因 log 查不出），之後等 60 秒走 L3。`HomeBack` 的 5 次用完、畫面仍是 `GoHome` 不認得的頁面時，`HomeBackArrow` 點左上角的返回箭頭（`BackArrow`：入口頁、說明頁、Gift Search、紐本、編隊頁、通行證頁的箭頭），最多 2 次，之後照舊逾時走 L3。返回鍵有效的頁面不會被點（`HomeBack` 排在前面）；事件頁、戰鬥、地圖沒有這個箭頭。箭頭能不能離開這兩頁還沒有實機驗證。
- 前景不是遊戲時直接啟動遊戲，不等 hub 逾時走 L3（`GameAway` 讀 `dumpsys window`，讀不到時不算）。
- 60 秒認不出畫面、或返回鍵用完仍沒到主畫面（`GoHomeLost`，動作 `HomeLost`）：先走 L3 重啟遊戲（`RecoverL3`，和鏡牢共用每次執行（bot 一次啟動）「連續 3 次重啟都沒越過卡住的畫面就停止」的上限 `STUCK["restarts"]`，成功的重啟不算進它；每個任務執行完成的重啟最多 2 次，見 [spec 06「上限與停止」](06-recovery.md)，#520），再從標題重跑 `GoHome`，返回鍵、啟動遊戲與 Window 分頁的點擊次數重新算（`clear_hit_count`：`GoHome` 的 `next` 裡有 `max_hit` 的節點，`actions.GO_HOME_MAX_HIT`：`HomeBack`、`HomeBackArrow`、`HomeGameAway`、`HomeWindowTab`、`HomeMirror`，還有 `HomeText` 清單裡的 `HomeProgressPanel`）。L3 用完才走停止程序（存證據、webhook），任務失敗，client 的清單繼續；這個任務不結束整串清單。（#362 D4）
- 日常任務的入口：入口節點（`TaskStart`）接 `<任務>Home` 節點（`GoHomeRun`），它在 agent 裡用 `context.run_task("GoHome")` 跑完整個 `GoHome` 再接 hub（#366 驗證過另一條路也行：入口列 `[JumpBack]TaskHome`，`TaskHome` 的 `max_hit` 為 1、`next` 是 `GoHome`，跑完 `GoHome` 跳回入口再進 hub；專案統一採用 `GoHomeRun`／`go_home()`，不混用）。結尾：動作做 `go_home()` 再 `done()`，`done` 的理由寫這次實際做了什麼（`PassFinish`、`MailDone`），hub 的 `TaskDone` 讓任務成功結束。鏡牢沒事可做的結尾（`PlanRun`：場數到了、每週加成用完、沒有隊伍、Module 不夠）同樣先 `go_home()` 再 `done()`（`finish`，live-2 G4）；停止程序的路徑不變。`GoHome` 失敗時已自己走過停止程序，`GoHomeRun` 直接讓任務失敗。（#371）每次 `go_home()` 開頭也清掉同一份 `GO_HOME_MAX_HIT` 的命中次數：MaaFramework 的 `max_hit` 在一個任務裡一直累計（只在 `post_task` 之間歸零），而一個日常任務至少跑兩次 `GoHome`（`GoHomeRun` 與 `finish`），經驗本三次；左上箭頭讓 bot 不經 L3 就回到主畫面之後，下一次 `GoHome` 原本一開始返回鍵就用完了。（#937）`go_home()` 看 `GoHome` 停在哪個節點：`HomeReached` 是它唯一的成功終點，停在那裡才算回到主畫面。任務狀態分不出這件事：`GoHome` 在戰鬥裡走 `Halt`（`post_stop`）時，`run_task` 的子任務和上層共用停止旗標，MaaFramework 5.16.1 把停下來的子任務記成成功，並省略被停止中斷的節點詳情。這時 `go_home()` 回 False，`LuxHome` 不再去讀腦啡肽模組、多走一次停止程序，`finish` 也不再記 `done`。（#514）
- `ClaimMail`（`mail.json`）：`TaskStart` → `MailHome`（`GoHomeRun`）→ hub：主畫面點右上信封（`MailOpen`，主畫面認法引用 `HomeReached`）→ 信箱按 Claim All（`MailClaimAll`，最多 3 次；`MailText` 設了 `keep_used_up`，用完後照舊排它，信箱保持開著，晚到的結果仍會被 `MailEmpty` 讀到，否則由看門狗 `ClaimMailStuck` 結束任務；不排它的話 `HomeText` 的 `Mailbox` 會先把信箱關掉，#991 審查）→ 再看到空信箱（`No mail in storage`，`MailEmpty`）就 `MailDone`（`go_home()`，GoHome 的全域 `Mailbox` 按 Close 關信箱，再 `done`：這次按過 Claim All 是 `mail claimed`，沒按過是 `no mail to claim`，live-2 G3）。信箱的畫面與蓋在上面的彈窗一次讀（`MailText`）：伺服器彈窗先，再來空信箱（遊戲的「No mail available to claim」可能是蓋在信箱上的單鈕彈窗，它代表做完了，所以排在單鈕彈窗前），再來單鈕彈窗，最後 Claim All。沒信時不按 Claim All，直接成功結束。Claim All 之後的確認／結果畫面還沒截到（unverified）。（#372）
- `ClaimPassMissions`（`pass_missions.json`）：主畫面的 Limbus Pass 橫幅（OCR 標題 `SEASON`）→ `Pass Missions` 分頁（模板，亮著時分數 0.92，門檻 0.97）→ Daily 分頁逐列點可領的列（`PassClaimable`，`agent/pass_missions.py`：金幣亮、沒有 CLEAR 章、進度條滿）→ Weekly 分頁同樣 → Seasonal 分頁（(270,540)，#362 D9）：先領看得到的五列，再往上滑一次（`PassSeasonalSwipe`：遊戲座標 520,560 → 520,200、600 ms，`max_hit` 1），一次就到底、各列比頂端低 10 px（`PassClaimable` 的參數 `dy` 10），領剩下的 → `PassFinish`（動作 `PassFinish`：回主畫面、`done`，理由寫這次點了幾列：`pass missions: 4 row(s) claimed`，一列都沒點是 `pass missions: nothing to claim`，live-1 F6）。Daily、Weekly 各 5 列、不能捲動，Seasonal 10 列（實機 2026-10-27，verified）。每個分頁的點擊有上限（`max_hit` 8），點滿就換下一個分頁，不算失敗。只滑一次：實機連續快速小幅滑動時遊戲曾出現「沒有回應」（不特別處理）。沒有可領的就直接成功結束。可領的列（實機 2026-10-27，`tests/screens/PassMissionsDailyClaimable.png`）：整列橘框、右上紅色 !、進度條滿（1/1、2/2、10/10），四列都讀對（live-1 F7）。
- 沒有鏡牢的卡住恢復階梯：日常頁只有返回鍵（L1）和重啟遊戲（L3）；L3 之後的接手還沒做（待實機看過再定）。

### 帳號層級的停止與任務清單

帳號層級的停止（[spec 06](06-recovery.md) 停止程序第 5 步）呼叫 `post_stop`。MaaFramework 5.14.3 的 `Tasker::post_stop`（`source/MaaFramework/Tasker/Tasker.cpp:161-183`）清掉 tasker 裡還沒跑的任務（`task_runner_->clear()`），再停下正在跑的那個。所以它能不能結束整串清單，要看執行任務的程式是一次把整串送進 tasker，還是一次送一個。v1.0.0 的兩個 client 不同（依原始碼，沒有實機驗證）；v2.0.0 的執行器照任務清單的順序送出勾選的任務（#811）：

- MXU（`5e923e8`）：一次送整串。`start_tasks_impl`（`src-tauri/src/commands/maa_agent.rs:554`）在 `maa_agent.rs:776-784` 的迴圈裡對每個勾選的任務呼叫 `tasker.post_task`，全部進了 tasker 才開始跑。`post_stop` 清掉的就是清單剩下的任務，整串結束。
- MFAAvalonia（`098fe84`）：一次送一個。`ExecuteTasks`（`MFAAvalonia/Extensions/MaaFW/MaaProcessor.cs:3704-3728`）從自己的 `TaskQueue` 取一個任務，`TryRunTasksAsync`（`MaaProcessor.cs:4424-4431`）`AppendTask` 後等它結束才取下一個。`post_stop` 只結束目前這個任務（狀態不是 Succeeded，`MFAAvalonia/Helper/ValueType/MFATask.cs:92-113` 記為失敗）；「任務失敗後是否繼續」開著（預設，`MaaProcessor.cs:4469`）時清單照樣跑下一個，後面每個任務各自撞上同一個畫面、各自走停止程序。關掉這個選項時，第一個失敗就結束整串。
- 所以 agent 也記住「這次啟動遇過帳號層級的停止」（`STUCK["halted"]`，停止的理由；像遊戲重啟次數一樣只在記憶體、不隨 `TaskStart` 清掉）：之後每個任務的入口（`TaskStart` 與它的子類別 `LuxStart`、`ChargeStart`）一看到就以失敗結束，不點任何東西、不存證據、不寫 `runs.jsonl`、不送 webhook，只 log 一行 `skip: account-level stop earlier this launch`。不論怎麼送都適用，不靠 `post_stop`。（#362 D8）
- 帳號層級的停止：`GoHome` 遇到戰鬥（`HomeInBattle`，live-4 J2）、維護公告、用戶端過舊、模擬器開了 root、`auto_download` 關閉時遇到下載或更新、遊戲一直要求更新（每次啟動重啟 2 次之後又出現，#362 D1）、`auto_accept_terms` 關閉時遇到使用者協議（#362 D2，維持原樣）。

### 日常任務的骨架

開頭與結尾照上面「日常任務的入口」（`GoHomeRun`、`go_home()`、`TaskDone`，#371）。另外：（#366）

- **入口節點**的動作可以是 `TaskStart` 的子類別，名稱是 `<任務>Start`（例如 `LuxStart`：先 `TaskStart`，再讀這個任務的設定；設定不能用就走停止程序，不點任何東西）。之後接 `<任務>Home` 節點：回主畫面（`GoHomeRun`，或它加上開頭檢查的動作，例如 `LuxHome`），再進 `<任務>Hub`。各任務的節點名稱都照這個：`MailHome`、`PassHome`、`AssembleHome`、`ChargeHome`、`ExpHome`、`ThreadHome`。
- **hub**：`next` 第一項是 `<任務>Stuck`（`StuckFlag` 加 `DailyRecover`，`next` 是自己的 hub：遊戲凍在主畫面就重開遊戲、`GoHome` 後回到 hub；其他卡住就停止，日常頁沒有 L1、L2，見 [06](06-recovery.md)），第二項是 `TaskDone`，其餘都標 `[JumpBack]`：伺服器彈窗與說明頁、OCR 畫面集中在自己的 `HubText` 節點（`custom_recognition` 都是 `HubText`，清單用 `base` 引用共用的彈窗；理由見〈MirrorHub〉，#157）、任務自己的畫面、最後是導航（`NavTitle`、`NavMainTabs` 這類）。`on_error` 接 `StopTask`：60 秒認不出畫面就停止，任務失敗，清單繼續。
- **記憶體**：任務自己的計數放 `RUN`（Luxcavation 兩個任務的 `RUN["lux"]`）或 `TASK`（換腦啡肽模組的 `assemble`、狂氣換腦啡肽的 `charge`），兩者都由 `TaskStart` 清空；不放 `RUN["settings"]`，那是鏡牢一局的計畫，停止程序會依它寫 `runs.jsonl`。`TaskStart` 只在上一個任務以 `done()` 或停止程序結束時清 `RUN`；上一個任務被 client 中途打斷（兩者都沒走）、而且這次是同一個任務、`RUN` 裡有一局的計畫（`settings`）時保留它，鏡牢接手同一局，和任務鏈之前一樣。換成別的任務一律清掉：日常任務的停止程序不能寫出鏡牢那一局的 `runs.jsonl` 行。卡住階梯、看門狗、證據畫面、任務局數照舊每個任務重設。（#362 D3）

### 經驗本（`ExpLuxcavation`）

- 從主畫面點 Drive（`NavMainTabs`）→ Luxcavation（`NavLuxcavation`）→ EXP 分頁（停在 Thread 分頁時點 EXP，`LuxExpTab`）→ EXP 分頁預設畫面最右邊的 Enter（`LuxExpEnter`，動作 `LuxEnter`）。上鎖的卡顯示 KEEP OUT、沒有 Enter，所以最右邊的 Enter 就是最難的開放關卡（2026-11-22 起第 10 關開放，就是第 10 關，#886）。不按 Skip Battle；Consecutive Battle 見下一條。（#366）
- **每場花費**：3 個腦啡肽模組（`luxcavation.EXP_COST`；實機 2026-10-26 第 4–9 關都是 3），紐本每場 2 個（`luxcavation.THREAD_COST`，見下方紐本）。
- **連戰**（任務選項 `luxcavation.exp.consecutive`，預設開，#375、#813）：卡片上方一條 `Consecutive Battle ×N ▲`，點它展開一列 `1« − N + »10`，範圍 1–10。框長在卡片上，卡片的位置會變（EXP 分頁最右邊已開放的關是中間那張卡時），所以標題、數字、列與按鍵的座標依實際按的 Enter 平移（基準 `ENTER_AT`，`lux_actions.consecutive_box`），不寫死座標（`tests/screens/LuxConsecExp*.png`）。開時 `LuxEnter` 在按 Enter 之前把 N 設成 `luxcavation.batch(這次要打的場數, 已贏, 開)` = min(10, 剩下的場數)，一場打完，一場 ×N 算 N 場（獎勵與腦啡肽模組消耗都是 ×N，一張結算頁）；剩下的場數超過 10 就先 ×10，打完再開下一場打剩下的。遊戲離開 Luxcavation 或結算後會把 N 歸零成 ×1，所以每次進場都要設，不信畫面上的預設。設法（`lux_actions.set_consecutive`）：OCR 讀標題的 N（`consecutive_now`：先讀 ×N 旁的窄 roi，再讀整個標題），不等於目標就點標題展開、照 `luxcavation.presses` 按最少的鍵（1«、−、+、»10）、再點標題收合，再讀一次必須等於目標；讀不到或調不到就停止程序（帶證據），不照錯的次數開戰。**卡片沒有連戰框**（#886）：沒通關過的關，卡片上沒有這個框，那個位置直接是關卡圖（實機 2026-11-22：第 10 關剛開放、排在最右邊，第 8、9 關有框，`tests/screens/LuxExpStage10.png`）。`set_consecutive` 讀 N 的同時，在同一個標題 roi 用模板找框上的 `Consecutive Battle` 字樣（`LuxConsecLabel`，不靠 OCR，`consecutive_shown`）；3 秒內 N 讀不到、字樣也從沒出現，就是沒有框（`NO_BOX`），log 記 `Consecutive Battle (exp): no box on this card, wants xN: one battle`，這一場照單場打（`size` 1），下一次進場再找框；字樣在、N 讀不到，照上面停止程序。字樣的分數（`tests/screens` 的 243 張 1280x720 截圖）：用卡片的標題 roi 時，16 個有框的位置都在 0.92 以上，第 10 關那張卡 0.29；用節點本身的大 roi 時，有框的 18 張都在 0.93 以上，其他 225 張最高 0.61；門檻 0.8。遊戲資料（client 1.119.0）：`EN_MainUIText.json` 的 `mainui_cont_mine_invalid_text` 是 `Clear Stage once to unlock Consecutive Battle`，也就是每一關都要先通關一次才能連戰；`exp-dungeon-*.json` 的關卡資料沒有任何連戰欄位，沒有哪一關固定不能連戰。第 10 關（`groupid` 10）的開放條件是 `exp_dungeon_10_open_condition` `Clear 9.5-26 and 10-4`。遊戲程式本體沒讀（IL2CPP 只看到 `ContMineUI`、`IsContinuousMineStage` 等名稱），所以「沒通關就不顯示整個框」是由截圖加這句提示推得的(※)。同一關依星期是三個不同的關卡資料（第 10 關是 id 16、17、18，各自的 `stageId`），所以換到另一組星期時可能又要先單場通關一次(※)。關：不碰這個框，一場一場打。剩下的場數是這個模式算出的場數還差的（#429、#431，[spec 03 第 15 節](03-decisions.md)）。戰敗：不算次數，重打時重設同樣的 N。
- 分頁亮起看橘色邊框（ColorMatch）：亮和不亮的分頁對模板的分數差不多（0.93），分不開。
- 隊伍是任務選項 `luxcavation.exp.team` 選的 maalc 隊伍（[04 第 12 節](04-settings.md#12-日常的任務選項luxcavationcharge_enkephalin)，#813），戰鬥用它的 `guard_turns`（全員防禦 N 回合後按勝率，做法同鏡牢；回合數則每場戰鬥重新算，自 2026-10-27 起，鏡牢是整局只用一次，見 [spec 03 第 8 節](03-decisions.md#8-戰鬥)開局連續防禦）。實機 2026-10-27：經驗本第 9 關照 `guard_turns` 5 防禦了 5 回合（verified）。異想體戰（紐本的 Faelantern 等）是 focused encounter：左齒輪是空心圓環，技能要拖到敵方的技能格上，連線拉不起來，所以照 #127 按勝率、防禦回合留著（`tests/test_battle.py` 用 `LuxBattleTurn.png`、`LuxBattleTurnFocused.png` 驗證這個判斷）。（live-1 F5）
- 按 Enter 直接進選隊頁（`LuxTeamSelect`）：和鏡牢的選隊頁（`TeamSelect`）同一頁，左側 `TEAMS` 清單、位置和點法都一樣（`pick_team_slot`，鏡牢的 `SelectTeam` 也用它：標題已是 `TEAMS #N` 就不動，否則點畫面上的 `TEAMS #N` 列，不在畫面上才從目前位置捲過去，點了之後讀標題確認；見 [03](03-decisions.md) 選隊），只有右下角的按鈕不同：鏡牢是 `Confirm`，這裡是 `To Battle!`（1145,588）；連戰 ×2 以上時標籤是 `Chain` 加 `To Battle!`，位置相同、`LuxTeamSelect` 照認（`tests/screens/LuxTeamSelectChain.png`，實機 2026-10-28）。`LuxSelectTeam`：選 `RUN["team"]`（經驗本是任務選項 `ExpTeam` 選的隊伍）的遊戲內隊伍欄位（`game_team`，每場一次），再把卡片排成這個隊伍的出戰順序（`deployment_order`，`LuxStart` 解析後放在 `RUN["lux"]["order"]`），然後按 To Battle! 直到這頁消失。排順序和鏡牢每場戰鬥前的編隊頁同一套（`battle_actions.deploy`：卡片在詳情檢視就先按 » 收起，讀卡片上的順序標記，和出戰順序一致就不動，否則 Clear Selection 後照順序逐張點，見 [03](03-decisions.md) 第 3 節）；這頁的卡片、Clear Selection 與 Total Participants 的位置和鏡牢編隊頁相同（`tests/screens/LuxTeamSelect.png`、`Formation.png`）。遊戲內的隊伍欄位可能一個罪人都沒有，這時只按 To Battle! 會一直跳出 `You haven't Deployed any Sinners.`，打不了（實機 2026-12-04）。重排卡住就交給復原，不按 To Battle!，下次回到這頁再選一次。節點與動作由 Luxcavation 的各個 hub（經驗本、紐本）共用：hub 列出 `[JumpBack]LuxTeamSelect`，入口的 `LuxStart` 設 `RUN["team"]`，Enter 的動作在進關時清掉 `RUN["team_picked"]`。（#366）
- 每日模式（任務選項 `luxcavation.exp.mode` 是 `daily`，#431）開頭先走通行證頁讀 Daily 分頁的 `Clear EXP Luxcavation` 那一列（`ExpPassHome` → `ExpPassHub` → `ExpPassRead`，#429）；自訂次數模式不走通行證頁（`ExpCountMode`，自訂辨識 `LuxCountMode`，#431）。再回主畫面讀腦啡肽模組數，算出這次要打幾場（每日模式：今天還沒打的；自訂次數：`count`），不夠就跳過（`ExpHome` 節點，動作 `LuxHome`，`lux_actions.plan`，[spec 03 第 15 節](03-decisions.md)）；按 Enter 之後回到 EXP 分頁，依這場的勝敗計次、再打或結束（`LuxExpEnter` 節點，動作 `LuxEnter`，[spec 03 第 15 節](03-decisions.md)）。
- To Battle! 之後直接 Now Loading 進戰鬥，沒有等級警告、沒有開戰確認（實機 2026-10-27）。戰鬥畫面（`BattleHUD`、`Victory`）沿用鏡牢的節點；戰鬥中的劇情事件也沿用鏡牢的 `Event`（`ExpText` 的 entries，處理完回 hub、戰鬥照打；`ExpText` 以 `HomeText` 為 base，所以也讀鏡牢的 Dungeon Progress 面板，`HomeProgressPanel`，只在鏡牢裡出現）：SKIP → 右側只有事件卡、SKIP 變灰時點事件卡（`card_alone`，(940,195)；不點不會前進）→ 選角色（`pick_checker`：預測最高的，Very High > High > … ，Unselectable 不選；不花資源）→ Commence → SKIP → SKIP 灰時點畫面推進文字 → Continue 回戰鬥。實機 2026-10-28 紐本 Glut 第 2 波（`tests/screens/LuxEvent*.png`，live-4 J1）；推進文字實機是點對話框，bot 點左上角落（鏡牢的做法），在紐本上 unverified。經驗本會不會遇到 unverified。暫停選單只有 Settings／Resume／Give Up，Resume 比鏡牢低一格（`LuxBattleMenu`，`tests/screens/LuxBattleMenu.png`）；Give Up 沒有確認框，按了就是戰敗。
- 戰後：戰場上的 VICTORY／DEFEAT → Now Loading → **結算頁**（`LuxResult`，`tests/screens/LuxResultVictory.png`、`LuxResultThread.png`、`LuxResultDefeat.png`）：左邊 Most Valued Employee，右上黃字 `Victory` 或紅字 `Defeat`（`LuxWon`、`LuxLost`），中間 `Clear Rewards`、`Module Cost`，右下 `Confirm`（1125,570）。動作 `LuxResult` 讀 Victory／Defeat 當這場的勝敗（只記進了關的那一場一次），按 Confirm 直到這頁消失；之後落在 EXP 分頁（紐本是 Thread 分頁，不是 Level Select），下一個 Enter 的 `battle_over` 依勝敗計次、重打或結束。按返回鍵離開結算頁也落在同一頁。（live-1 F2）

### 紐本（`ThreadLuxcavation`）

照經驗本的做法：`ThreadLuxcavation`（`LuxStart`，`custom_action_param` 是 `"thread"`，讀任務選項 `luxcavation.thread`，隊伍是它的 `team`）→ `ThreadHome`（`LuxHome`）→ `ThreadHub`。兩個任務共用同一組動作：`LuxStart`（參數 `"exp"`／`"thread"` 決定任務名稱和每場的腦啡肽模組消耗）、`LuxHome`、`LuxEnter`（EXP 的 Enter、Thread 卡片的 Enter、Level Select 的 Enter；卡片的 Enter 開的是 Level Select 不是戰鬥，參數 `{"opens_battle": false}`），計次、腦啡肽模組檢查與勝敗判斷都在 `battle_over`；OCR 畫面共用 `ExpText`。（#368）

- 從主畫面點 Drive → Luxcavation（`NavLuxcavation`）→ Thread 分頁（停在 EXP 分頁時點 Thread，`LuxThreadTab`：Luxcavation 面板加上 EXP 分頁亮著）→ 今天唯一開放的異想體卡的 Enter（`LuxThreadEnter`，動作 `LuxEnter`）→ Level Select（`LuxThreadLevel`，動作 `LuxEnter`）→ 最下面那一列的 Enter。
- 開放的卡才有亮的 Enter 按鈕（對模板 1.0，其他天才開的卡最多 0.6）。清單從今天的卡開始排，所以進頁就看得到；但清單記得上次捲到哪裡，捲走後看不到亮的 Enter，這時往右滑（`LuxThreadSwipe`，`max_hit` 4）把左邊的卡帶進來。滑的方向沒實機驗證（unverified）。
- 每日模式：`ThreadHome`（`LuxHome`）只讀腦啡肽模組數；第一次看到開放卡片的 Enter 時，`LuxEnter` 先讀分頁頂部的 Daily Bonuses（`ThreadBonuses`），剩 n 次就打 n 場，再決定打不打（`lux_actions.plan`，#429）。自訂次數模式：`ThreadHome` 讀完腦啡肽模組就決定打 `count` 場，不讀 Daily Bonuses（#431）。
- Level Select 一開啟清單就停在最底，最難的等級（Lust 是 Lv60）是最下面那一列；每級消耗 2 個腦啡肽模組（`luxcavation.THREAD_COST`），所以腦啡肽模組檢查是 2 × 這次要打的場數。`LuxThreadLevel` 點畫面上最低的那個 Enter；按 Enter 本身不扣腦啡肽模組、不開戰。不按 Skip Battle。連戰（任務選項 `ThreadConsecutive`，預設開）設在外層開放卡片的框（座標依實際 Enter 平移，`ENTER_AT`，`LuxThreadEnter` 在按卡片的 Enter 之前設），Level Select 頂端的框位置固定，數字從外層帶入，`LuxThreadLevel` 在按 Enter 前再讀一次確認（不符就用同一套方法改；在 Level Select 改不會存回外層）。做法、拆 10 加剩下的，同經驗本。外層卡片或 Level Select 沒有連戰框（沒通關過的等級，#900）時，那一步照經驗本的 `NO_BOX` 處理（log 的名字是 `thread`、`level`）；每次進 `LuxEnter` 都重算這一場的 `size`，所以這一場打幾場由開戰前最後一步（Level Select）的框決定：沒有框就單場，有框就設成 ×N。贏了通關，框出現，下一次進場（從外層卡片，結算停在 Level Select 時從 Level Select）再設 ×N。紐本沒有框的實機截圖還沒有：`tests/screens/LuxThreadNoBox.synthetic.png`、`LuxThreadLevelsNoBox.synthetic.png` 是合成的。（#375、#900）
- Level Select 之後接選隊頁：和經驗本同一個節點，`ThreadHub` 與 `ExpHub` 都列 `[JumpBack]LuxTeamSelect`。（#366、#368）
- 打完一場經結算頁（`LuxResult`）回到 Thread 分頁就算一場（實機 2026-10-27：Confirm 後落在 Thread 分頁，不是 Level Select）：`battle_over` 依勝敗計次、再打或回主畫面結束；停在 Level Select 也照算。
- 隊伍是任務選項 `luxcavation.thread.team` 選的隊伍（#813）。

### 換腦啡肽模組（`AssembleModules`，#370）

- 入口 `AssembleModules`（`TaskStart`）→ `AssembleHome`（`GoHomeRun`）→ `AssembleHub`；hub 認得腦啡肽視窗（`AssemblePanel`，視窗本身的認法是 `EnkephalinWindow`，`ChargePanel` 共用）、全域彈窗（`HomeText`）、主畫面（`AssembleMain`，任務只在這裡 `done()`，所以最後一步在主畫面）。60 秒都不認得就走停止程序（任務失敗）。（#370）
- 主畫面左下腦啡肽條（`EnkephalinBar`）讀 `n/cap`：少於 20（一個腦啡肽模組的腦啡肽）就以成功結束，不開面板；否則點腦啡肽條開 Charge Enkephalin 視窗。
- 視窗會停在上次開的分頁，所以每次先點 Modules 分頁（720p (505,226)，實機量的；點分頁不花資源，#362 D7；2026-10-27 的截圖顯示視窗重開一律在 Modules，點了也無害），再讀提示（`AssemblePrompt`：讀到 Modules 頁自己的提示才按 Confirm，這道保護保留）與換前、換後的腦啡肽（`AssembleBefore`、`AssembleAfter`，箭頭兩側各讀一格：整段一起 OCR 會把箭頭讀成「4」或吃掉，`67/136447/136` 只剩一個分數，live-3 H1），點 `»`（最大量），換後仍 ≥ 20 就再點，最多 3 次；再點 Confirm。只點 Modules 分頁、`»`、Confirm、Cancel，絕不點 Use Lunacy 頁。
- 按 Confirm 後視窗**不關**（實機 2026-10-27，`tests/screens/EnkephalinAssembled.png`）：右上 toast `Module Assembled 134 ▶ 135`，換前的腦啡肽降下來，提示變成紅字 `Insufficient Enkephalin.`，Confirm 變灰。`AssemblePanel` 在視窗裡讀 `AssembleBefore` 的換前腦啡肽，低於按 Confirm 前就算完成：按 Cancel 關視窗，回主畫面 `done()`。提示又出現、數字沒變是 Confirm 沒按到，再按（最多 3 次）；提示和下降都還沒看到就再看，3 次都沒有就走停止程序（任務失敗）再按 Cancel：停止程序的證據截圖拍到視窗本身（live-3 H1）。視窗若自己關了，主畫面讀回腦啡肽低於換前也算完成。（live-1 F1）
- 出現「腦啡肽模組太多」（`Cannot assemble Modules; you have too many in storage.`）就以成功結束：按返回鍵、Cancel 關掉視窗、回主畫面。這一頁尚無截圖，辨識的 roi 是寬的（unverified）。

### 狂氣換腦啡肽（`ChargeEnkephalin`，#373）

- 入口 `ChargeEnkephalin`（`ChargeStart`：`TaskStart` 加讀任務選項 `charge_enkephalin.count`，#813）。`count` 是 0（預設）就 `done()`，`TaskDone` 接著結束，沒有 GoHome、沒有任何點擊。**這是「每個日常任務頭尾都走 `GoHome`」的唯一例外**：0 次的任務什麼都不做，也就不必從主畫面開始；它不動畫面，所以下一個任務仍然從上一個任務留下的主畫面開始。否則 `ChargeHome`（`GoHomeRun`）→ `ChargeHub`，形狀同 `AssembleHub`：認得視窗（`ChargePanel`，視窗認法同 `AssemblePanel`：`EnkephalinWindow`）、全域彈窗（`HomeText`）、主畫面（`ChargeMain`，只在這裡 `done()`）。60 秒都不認得就走停止程序。
- `ChargeMain` 點腦啡肽條開視窗；`ChargePanel` 先點 Use Lunacy 分頁（720p (639,226)，實機量的；視窗重開一律在 Modules，#362 D7）、讀提示、價格與 Daily Count（`ChargePrompt`、`ChargePrice`、`ChargeCount`），交給 `lunacy.check`（[spec 03 第 16 節](03-decisions.md)）：CHARGE 才點 Confirm，DONE 與 STOP 點 Cancel。`count` 是當天的目標 Daily Count（#429）：已到就不換；第一次開就讀不到也不換、成功結束。只點頁籤、Confirm、Cancel。
- 開視窗次數有上限（價格表長度加一），避免價格一直讀對卻沒換成的迴圈。
- 畫面見 spec 03 第 16 節（Use Lunacy 頁有截圖，2026-10-27；Confirm 之後的畫面沒有）。

### 入口頁的分流

入口頁讀取 `Exploring:` 欄位、Weekly Bonuses 與 `Unclaimed Rewards`，依畫面分流：（#8）

| 入口頁顯示 | 動作 | 來源 |
|---|---|---|
| `Exploring:` Before Entry | 開新局：依隊伍佇列選隊（見[一局的流程](#一局的流程)） | #8、#9 |
| 暫停中的局（例如 `… - F1` 與 `Automated Factory [NORMAL]`） | 按 Enter → Resume 對話框 → Resume，接續這局 | #8 |
| `Exploration Complete` 與 `Unclaimed Rewards` | 依[結算規則](#結算規則)處理上局沒領的獎勵，再開新局 | #8、#19 |
| 過期的局（每週重置後） | 依[結算規則](#結算規則)處理；畫面見[未決](#未決) | #8、#19 |

## 中途接續與隊伍佇列

- 中途接續必須以畫面為準，不讀存檔。理由見 [ADR 0003](../adr/0003-screen-is-truth-state-file-only-rotation-cursor.md)。（#8）
- Agent 沒有狀態檔。設定檔的 `team_queue` 就是**隊伍佇列**，由使用者一支一支加進去，同一支可以重複、可以不加，和隊伍清單的順序分開：每一局由佇列裡第一支用途符合的隊伍出戰。（#8、#9、#19、#501、#803、#954，[ADR 0011](../adr/0011-team-list-order-is-the-queue.md)、[ADR 0014](../adr/0014-team-queue-apart-from-team-list.md)、[ADR 0016](../adr/0016-team-queue-put-together-by-the-user.md)）
- 只有 bot 親眼看到某隊完成一局並領到獎勵，Agent 才把它在佇列裡的第一格移到最後（選隊選的就是這一格，#954）。手動跑的局不影響輪替。選隊頁顯示的隊伍和佇列選出的不同時，以畫面為準。（#8、#501）
- 用途和這一局難度不符的隊伍跳過，留在原位；佇列是空的，或沒有任何可用的隊伍，就以成功結束任務（#364、#954）。（#9）
- 接續暫停中的局時，選隊之後沒有畫面顯示隊伍，Agent 從佇列推回這局的隊伍；推不回就不移動佇列（[03-decisions.md](03-decisions.md) 第 1 節，#436）。（#8、#19）
- 「限制局數」只算這個任務開始後完成的局數，不存檔；清單裡第二個鏡牢任務從 0 局算起（#364）。「每週獎勵用完就停」的剩餘次數從畫面讀。（#8）
- 難度、每週獎勵用法這類策略是鏡牢的任務選項，在設定檔的 `run`（[04](04-settings.md) 第 5 節），Agent 不另外存檔。（#8、#19、#813）
- 刷新次數這類以層為單位的計數記在 Agent 記憶體，不存檔。（#10）
- Agent 寫的檔案都在 `<root>` 底下：`logs/` 是 Agent 自己的子目錄；`config/settings.json` 是 GUI 的檔案，Agent 只改其中的隊伍佇列 `team_queue`（GUI 還沒寫回的版本 20、21 檔改 `teams` 的順序，[04](04-settings.md) 第 2 節），先寫暫存檔，確認檔案仍是剛才讀到的內容才改名（[ADR 0011](../adr/0011-team-list-order-is-the-queue.md)、[ADR 0014](../adr/0014-team-queue-apart-from-team-list.md)）。根目錄用 Agent 腳本自身的位置定位，不依賴工作目錄。舊版的 `<root>/state/` 在遷移後刪除（[04](04-settings.md) 第 9 節）。（#6、#501）

## 執行記錄 runs.jsonl

- Agent 必須為每局寫一行到 `<root>/logs/runs.jsonl`（`<root>` 是 Agent 的根目錄），欄位包括：起訖時間、隊伍 id、難度、有沒有用每週獎勵、通過幾層、結果（通關／停止／放棄）、L1／L2／L3 各觸發幾次。（#14）
- `runs.jsonl` 是唯讀的記錄，只用於驗收和計算每層時間上限，不得用於中途接續的判斷。時間上限每隊各自計算；設定 GUI 的「重置時間記錄」只附加一行該隊的重置標記，不刪舊記錄（[04-settings.md](04-settings.md#13-其他檔案)）。（#14、#19）

## 各畫面讀取的資訊

除了設定裡的隊伍佇列，其餘狀態每次都從畫面重新讀取（2026-10-13 在 Limbus 1.116.2 確認）：（#8）

| 畫面 | 讀取 | 用途 | 來源 |
|---|---|---|---|
| 鏡牢入口頁 | `Exploring:`（Before Entry 或暫停中的局的層數、主題包、難度）、Weekly Bonuses 剩幾次、`Exploration Complete`／`Unclaimed Rewards` | 分流、自動難度、每週獎勵用完就停 | #8、#9 |
| 設定面板、Resume 對話框（`Dungeon Progress`） | 每一層的難度與進度，例如 `Floor 1 [NORMAL] 0/6`；不顯示隊伍 | 接續時得知各層難度 | #8 |
| 選隊頁 | 標題 `TEAMS #N` | 確認用的是哪個遊戲內隊伍欄位 | #8 |
| 主題包頁 | `SELECT FLOOR N THEME PACK`、右上角的本層難度（遊戲會記住上次的選擇） | 讀取並設定本層難度、挑主題包 | #8 |
| 地圖頁 | `Exploring Floor N`、主題包名稱、身上的飾品；不顯示難度 | 尋路、確認層數 | #8 |
| 戰前編隊頁 | 出戰順序標記、存活人數（`Total Participants <n>/<m>` 的 `<m>`，例如 `10/11` 表示 11 人存活） | 重選出戰順序、治療判斷、存活下限 | #9、#10、#16 |
| 結算視窗（Exploration Reward） | `Weekly Bonuses n/3` 與開關、最後到達的一層與進度（例如 `Floor 5 [HARD] 6/6`） | 判斷能不能 Claim（`claim_ok`）與有沒有到目標（`target_reached`）、依每週獎勵設定切開關 | #8、#9、#17 |

地圖頁不顯示難度，所以本層難度只能在主題包頁或 `Dungeon Progress` 讀取。（#8）

## 一局的流程

下面是一局從入口頁到領獎的順序。每一步都是 `MirrorHub` 分派到的一個畫面，處理完回到 hub；決策部分由 Agent 執行，規則見 [03-decisions.md](03-decisions.md)。

1. **入口頁**：依上面的分流表處理。開新局時，難度設為「自動」則讀 Weekly Bonuses，還有剩就跑困難，用完改普通。（#8、#9）
2. **選隊頁**：依隊伍佇列選出隊伍，點選它的遊戲內隊伍欄位（`TEAMS #N`）並確認。出現「隊伍平均等級低於建議等級」警告時按 Confirm 繼續。（#8、#9、#19）
3. **星光頁**：依隊伍的星光方案購買加成；方案要求時把剩下的星光換成 Cost。什麼都不選直接進入時，會再問 `Continue with selected effects?`。買不起時依全域選項停止或跳過（預設跳過）。（#8、#9、#19）
4. **初始飾品**：依隊伍有沒有要觀測的飾品切換 `Activate Gift Search`，再選隊伍主要體系（由飾品清單決定）那一欄，依序選滿可選數量。（#9、#19、#54、#305）
5. **觀測飾品（E.G.O Gift Search）**：隊伍開啟觀測並選了飾品時，依清單順序選取、按 Select 並確認花費；否則 Refuse，在確認彈窗按 Confirm。（#8、#19、#54）
6. **每一層**（第 1–5 層；v1 目標 5 層，目標層數見 [04](04-settings.md) 第 5 節）：
   1. **主題包頁**：讀取本層難度，依設定切換；再依隊伍的主題包方案挑主題包，卡片要往下拉才能選。（#8、#9、#11）
   2. **地圖頁**：依尋路規則選相鄰一欄的節點 → 等 Enter → 點 Enter。每次進入地圖頁時給一份重試額度，只在進入新一層的地圖時清除。（#12、#14）
   3. **節點內容**，由 `MirrorHub` 依畫面判斷：
      - **戰鬥**：戰前編隊依出戰順序方案重選，跳過陣亡的罪人 → 點勝率 → 點開始 → 看到 `VICTORY` 即結束（Confirm 有出現才按）→ 出現獎勵卡頁時依隊伍的獎勵卡順序選獎勵卡；有飾品可選時依飾品規則選。全滅時依重打次數處理。（#9、#10、#11、#16、#19）
      - **事件**：事件覆寫表有列出就照表，否則用通用規則。（#11）
      - **商店**：先治療，再循環「出售 → 購買與刷新 → 合成」，直到一整圈沒有動作或跑滿 10 圈。（#10、#19）
   4. **Boss**：Boss 只在它是唯一可走的節點時才走；每層 Boss 前一定有一家商店。（#12）
   5. **Boss 後選擇**：依「飾品分數 −（試煉分 + 0.36 × Enemy Level Up）」評分（#381），困難取前兩名（`Select 0/2`）；1.117.0 實機在普通局也看到這一頁（未見官方公告，待確認）（`Select 0/1`），規則相同（#28）。Super Shop 和一般商店同一套流程。（#17）實機：Boss 打完先出獎勵卡頁，再出 4 欄「飾品＋試煉」的選擇頁（`Select 0/2`），選完直接進入下一層的主題包頁，所有罪人 HP 回滿。（實機：captures/115_boss_unknown.png、captures/122_boss_gift_trials_page.png、captures/127_after_boss_gifts.png）
   6. 進入下一層，回到第 6.1 步。
7. **結算（Exploration Reward）**：依下面的[結算規則](#結算規則)處理。（#9、#17、#19）
8. **領到獎勵**：Claim 完成後，這局的隊伍在佇列裡的第一格移到最後，寫一行 `runs.jsonl`，回到入口頁開下一局。2026-10-15 實機：第 5 層 Boss 後依序是通關畫面（`Victory`）→ Exploration Complete 摘要 → Exploration Reward 視窗；Claim 後經載入畫面回到主畫面，再由導航回到入口頁。（#8、#14、#30）

任何一步卡住都交給 [06-recovery.md](06-recovery.md) 的卡住處理。（#14）

### 結算規則

結算前必須先從 Exploration Reward 視窗的最後一層（例如 `Floor 8 [INFINITY] 7/7`）判斷已通過幾層：已通過第 5 層就能 Claim（`claim_ok`），通過層數到達這局的 `target_floor` 才算 `target_reached`。困難層的節點數不一定是 6：2026-10-16 實機第 5 層是 `Floor 5 [HARD] 7/7`（#67）。不看 Exploration Complete 摘要的逐層 `n/6`。（#8、#19、#384；規則全文見 [03](03-decisions.md#14-結算與每週獎勵) 第 14 節）實機：Exploration Reward 視窗只顯示最後到達的一層（例如 `Floor 5 [HARD] 5/6`）。（實機：captures/252_exploration_reward_window.png）

- `claim_ok`：`target_reached` 時依每週獎勵設定把對應數量的開關切到 ON（沒到目標的局不切），再按 Claim。開關數量與剩餘次數從畫面讀。Claim 要花的腦啡肽模組不夠時，必須停止並通知（[06-recovery.md](06-recovery.md)）。（#9、#17、#19）
- 沒過第 5 層：按 GiveUpRewards 放棄獎勵，不花腦啡肽模組。（#19）
- 這條規則適用於一般結算、補領上局沒領的獎勵、每週重置後過期的局，以及全滅後重打次數用完、全域選項為「放棄這局」時，按 `Accept results` 回到地圖、再從設定面板 Forfeit 之後的結算（[03](03-decisions.md#9-全滅與陣亡)）。（#16、#19）

## 未決

- **過期的局的畫面**：每週重置後過期的局，入口頁會先跳出「舊局過期」對話框（實機 2026-11-12），按 Confirm 後交給 `Settle`；Confirm 之後跳出的 Exploration Reward 視窗還沒有實機截圖，下次遇到時驗證。處理方式依[結算規則](#結算規則)。（#8、#19、#85）
