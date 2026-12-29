# 05 遊戲資料檔

本章定義放在 resource 裡、隨季節更新的遊戲資料檔：主題包清單與預設主題包方案、事件覆寫表、試煉表、選路權重，以及 Cost 對照表與商店數字。每份資料檔說明用途、欄位、範例、誰維護、使用者怎麼覆寫，最後是每季更新的檢查清單。使用者自己的設定（隊伍、方案、鏡牢任務選項、覆寫）不在這裡，見 [04-settings.md](04-settings.md)。

## 1. 總則

- 遊戲資料放在 resource 裡的資料檔，和使用者的設定檔分開。換季時只更新資料檔，GUI 與設定檔都不用改。理由見 [ADR 0005](../adr/0005-game-data-files-separate-from-user-settings.md)。（#11）
- 資料檔由開發者每季更新，使用者不直接修改。（#11、#19，2026-10-14 定案，[ADR 0006](../adr/0006-settings-gui-writes-one-settings-file.md)）
- 資料檔用 YAML，放在 `resource/base/data/`。檔名在實作時決定。本章的範例用表格表示欄位與內容。（#19）
- 使用者要調整的部分在設定 GUI 裡編輯，存在設定檔 `<root>/config/settings.json`，由 Agent 讀取時疊加在資料檔上：自己的主題包方案、事件覆寫、試煉分數覆寫。開發者更新資料檔時不動設定檔。不另設覆寫檔。（#11、#19，2026-10-14 定案，[ADR 0006](../adr/0006-settings-gui-writes-one-settings-file.md)）
- OCR 讀到的文字（主題包標題、事件問題、試煉名稱）用 `expected` 或模糊比對對照資料檔。（#13）
- 模糊比對：相似度 ≥ 0.9，而且必須比第二名高 0.04 以上才算比對到。數值在實作時再調整。（#19）主題包標題改用第 2 節的子字串比對（#89）。
- v1 不需要飾品清單資料檔：飾品挑選只依體系，Sale & Fusion-only 從畫面讀。（#10、#19）

| 資料檔 | 用途 | 維護者 | 開局內容 | 來源 |
|---|---|---|---|---|
| 主題包清單與預設主題包方案 | 主題包頁挑選；GUI 列出這一季的主題包 | 開發者每季提供；使用者不能改，可以在設定檔另建方案 | 預設方案有內容 | #11、#19 |
| 事件覆寫表 | 事件頁的例外選項 | 開發者依記錄補充；使用者在設定檔另加覆寫 | 空 | #11、#19 |
| 試煉表 `trials.yaml` | Boss 後的選擇評分 | 開發者每季從拆包的客戶端資料重新產生（第 4 節）；使用者在設定檔另加覆寫 | 1.121.1 的 14 池 105 個試煉（和 1.117.0、1.118.1、1.119.0 相同） | #17、#19、#381 |
| 選路權重 | 地圖頁選下一個節點 | 開發者 | 有預設值 | #12 |
| Cost 對照表與商店數字 | 節點 Cost 參考值（不用於辨識）、商店的刷新與治療判斷 | 開發者 | 有預設值 | #10、#12、#19 |
| 事件表 `event_table.json` | 事件頁依選項的實際效果排序 | 開發者每季從拆包的客戶端資料重新產生（第 7 節） | 1.121.1 的 219 個事件（1.117.0、1.118.1 是 197 個；1.119.0 多了主題包 1129 的 6 個，#773；另 9 個是戰鬥中途的事件頁，原本讀不到選項文字，#969；1.121.1 多了主題包 1130 的 7 個，#1021） | #93 |
| 觀測飾品表 `gift_search.json` 與圖示 `image/GiftSearch/<id>.png` | E.G.O Gift Search 頁找飾品（位置預測、圖示比對）；GUI 的飾品清單 | 開發者每季依遊戲客戶端的觀測表重新產生（產生方式寫在檔頭 `note` 與 [04-settings.md](04-settings.md) 第 9 節） | 1.121.1 的 333 個（1.118.1 加了 9302；1.119.0 加了主題包 1129 專屬池的 9292、9293、9297–9300；1.121.1 加了主題包 1130 專屬池的 9308–9312 與 9313），另有 5 個殘影圖示（9991–9995，#161） | #54 |
| 合成飾品表 `gift_recipes.json` 與圖示 `image/GiftRecipe/<id>.png` | 飾品清單把合成品標成想要時，查它的配方與材料（固定配方、月之記憶的 N 選 K） | 開發者每季跑 `tools/gift_recipes.py`（中文名取自 LLC release）（用法寫在工具檔頭與 `note`，要 `bench` 號碼牌） | 1.121.1 的 61 個合成品（60 個固定配方共 68 條，月之記憶 1 條 N 選 K；9301 是 1.118.1 新的；1.119.0、1.121.1 沒有新配方），其中 40 條固定配方（`isSpecific`）用到主題包專屬飾品，該合成品帶 `specific: true` 與 `packs`（那些主題包的 id，取自各包 `specificEgoGiftPool`）；另有 13 個 `gift_search.json` 沒有的材料，與 `extra_gifts`（遊戲資料 9000–9999 其餘有名字的 id，486 個減去商店、合成、殘影已列的，共 74 個（1.119.0 加了 9294–9296，`globalExcludeEgoGifts`；1.121.1 加了 9303–9307）：不賣、不當配方材料，逐格辨識當候選，飾品清單只能保留或不要；9247 不收：遊戲資料裡它是 LCB Regular Check-up 復刻組的一筆（暴怒、燒傷、III 階、售價 255），但英、日、韓、簡中語言檔與灰機 wiki 都沒有它的名字與圖示，候選表認不出它，#332），148 個圖示 | #277、#286、#332、#773、#1021 |
| 預設飾品清單 `gift_lists.yaml` 與 GUI 圖示 `gift_icons/<id>.webp` | 飾品清單的「預設」；GUI 顯示 486 個飾品的圖示（第 9 節） | 開發者每季確認 id 還在、重跑 `tools/gift_icons.py` | 預設清單 58 個想要、77 個保留；486 個圖示（含 74 個 `extra_gifts`） | #291、#293 |
| 罪人卡面 `sinner_cards/<人格 id>.webp` 與編隊卡框 `assets/resource/base/data/sinner_frame/<零件>.webp` | 設定 GUI 出戰順序格子的底圖：每位罪人的預設人格（LCB 罪人），套在遊戲編隊畫面的卡框裡 | 開發者每季重跑 `tools/sinner_cards.py` | 1.121.1 的 12 張（10101–11201，和 1.118.1、1.119.0 相同），寬 240，共 179,394 位元組；卡框 4 個零件共 14,076 位元組 | #718、#732 |
| 罪人圖示 `sin_icons/<罪>.png` | 遊戲選擇頁的七個罪人圖示（暴怒、色慾、怠惰、暴食、憂鬱、傲慢、嫉妒）。Agent 與設定 GUI 都不讀它；它的讀者是 lc-helper，經資源包取用（ADR 0012、#752） | 開發者每季重跑 `tools/sin_icons.py` | 1.121.1 的 7 張 PNG（120 × 124 至 120 × 128，和 1.118.1、1.119.0 相同），共 86,280 位元組 | #752 |
| 飾品格底板 `gift_slot/plate.png` | 遊戲畫飾品用的條紋底板（prefab `EgoGiftIconPrefab` 的 `EgoGift_bg1`）。Agent 與設定 GUI 都不讀它；它的讀者是 lc-helper，經資源包取用（ADR 0012、#752） | 開發者每季重跑 `tools/gift_slot.py` | 1.121.1 的 1 張 128 × 128 PNG（和 1.118.1、1.119.0 相同），20,117 位元組 | #752 |

## 2. 主題包方案

**用途**：在主題包頁依每個主題包的分數（權重）挑選主題包。每隊選「預設」方案或使用者自己的方案。（#11、#19，2026-10-14 定案；#240 改成分數）

**檔案**：`resource/base/data/theme_packs.yaml`，`packs` 是主題包清單（名稱 → 樓層），`pack_ids` 是每個主題包的 id（名稱 → id），`event_packs` 是活動包，`default_plan` 是預設方案。（#25、#240、#306）

**內容**：

- 主題包清單：這一季所有主題包的英文名稱，用來和 OCR 讀到的卡片標題列比對；GUI 也用它列出可以標記的主題包。困難限定的主題包列在同一份清單裡（#11、#19）。每個名稱對到資料標的樓層，是一個結構化的值（#387，使用者 2026-10-29 定案：最終目標是 15 層，所以格式先支援 6–15 層與 INFINITY／EXTREME）：`N`（普通）、`H`（困難）是樓層數字的清單（1–15 的整數、由小到大不重複），`I`（INFINITY）、`X`（EXTREME）是 `true`，表示該模式的每一層都會出現（遊戲資料的 INFINITY／EXTREME 條目沒有 `selectableFloors`），例如 `{N: [1, 2], H: [1]}` 是普通第 1–2 層、困難第 1 層。樓層是整數清單，不再拼成字串，所以 10 以上的層數不會黏在一起。一局 15 層裡，第 6–10 層算 INFINITY、第 11–15 層算 EXTREME（[GLOSSARY](../../GLOSSARY.md) 的 INFINITY、EXTREME；`run_start.MODE_BANDS`，GUI 的 `MODE_BANDS` 同值）。設定 GUI 用 `N`、`H`、`I`、`X` 篩選要顯示的主題包並標出小標（[04](04-settings.md) 第 8 節），分數本身不分難度與樓層。（#240、#387）
- 每層比對的名稱（#387，`run_start.floor_packs`、`floor_reads`）：第 1–5 層比對所有有普通或困難樓層的包（不分是第幾層，和 #387 之前收錄的清單相同），所以 EXTREME 專用的 20 個包不會搶走第 1–5 層的卡；第 6–10 層比對 `I` 的包、第 11–15 層比對 `X` 的包，再加上 `N`、`H` 清單裡有那一層的包。復刻版的卡面是原包的標題，靠原包名比到再換成復刻版；INFINITY 有 2 個復刻版的原包不在 INFINITY 裡，這一層的原包標題就當成復刻版的標題藝術字（`title_art`），所以 `BokGak` 那行沒讀到的卡也認成復刻版，不會認成這層不會出現的原包（#615：合成卡讀成 `20 BokG`）。方案裡有分數、資料檔卻沒有的包照舊參加比對。`title_art` 只留指向這一層會比對的包的那幾條；封面比對（`cover`）標題沒縮小範圍時，只比這一層會比對的包。必要性：`tests/screens/ThemePackHardLineCover.png` 的 Line 1 卡，OCR 把藝術字 `LINE 1 MADNESS` 讀全時，拿全部 121 個名稱比，會被認成 EXTREME 專用的 `Line 1 : MADNESS`（`tests/test_pack_cover.py`）。第 6–15 層的對應來自資料推論（INFINITY 50 包都是困難包、EXTREME 專用包只有 EXTREME 的條目）。第 6、7 層的推論對：#853 那局（2026-11-27）兩層四頁的 12 張卡都是 `I` 的包，沒有一張靠 `N`、`H` 清單進來，卡名都讀對（`Line 1` 靠藝術字 `MADNESS`，`Nocturnal Sweeping BokGak` 的 `BokGak` 那行讀得完整；`LCB Regular Check-up BokGak` 沒出現）。第 6 層 `Unbound Wrath` 的卡是 boss 剪影，標題讀不到時封面不出聲（封面有 boss 圖、卡上是黑影），卡留為未讀，和第 1–5 層的剪影卡一樣（#854，`tests/test_pack_cover.py`）；第 8–15 層還沒有實機畫面。
- 難度標籤（#386）：主題包頁右上與結算視窗的難度字，遊戲資料 `uiConfig.difficultyLabel` 第 6–10 層是 `[INFINITY]`、第 11–15 層是 `[EXTREME]`（客戶端 1.117.0 解包）。主題包頁第 1–5 層實機寫 `HARD`／`NORMAL`（不帶括號）；第 6、7 層的主題包頁實機也寫 `HARD`，結算視窗才寫 `[INFINITY]`（`Floor 7 [INFINITY] 3/4`，#854）。第 8 層起的主題包頁還沒有實機畫面，`run_start.difficulty_label` 帶不帶括號都認（[03](03-decisions.md) 第 2 節）。
- 清單從遊戲客戶端的靜態資料產生（`mirrordungeon-theme-floor`，1.117.0、1.118.1 有 121 個，1.119.0 加了 1129 `The Wedge in the Wake of Dawnbreak` 是 122 個，#773；1.121.1 加了復刻包 1130 `Spring Cultivation BokGak` 與 EXTREME 專用的 1525–1529 是 128 個，#1021）：收錄在任何模式有樓層的主題包，共 127 個（`Pilgrimage of Compassion`，1122，沒有任何模式的樓層，不收）：有普通或困難樓層的 102 個，加上 EXTREME 專用的 25 個（id 1501–1520、1525–1529，`mirrordungeon-theme-floor-t6.json`，清單最後一段）。`I` 標在 51 個包（全部也是困難包），`X` 標在 29 個包（EXTREME 專用 25 個，加上 `Line 3`、`Line 4 - Section #3`、`Line 4 - Section #4`、`Line 5`）。名稱照資料，實機看到的標題不同時以實機為準（目前只有 `Walpurgis Night: Hatred and Despair`，資料寫 `Hatred and Despair`）；EXTREME 專用包的名稱都還沒在實機標題上核對過。檔頭寫來源與版本，每個名稱的值是樓層（上一條的格式），名稱後的註解只寫 `DIFFICULT`（資料標為困難的包）。樓層、`DIFFICULT` 註解和 `pack_ids` 由 `tools/theme_pack_floors.py` 從解包的遊戲資料寫入（`--check` 只比對不寫）：已列的包保留檔案裡的名稱，缺的包用 `EN_MirrorDungeonTheme-1` 的名稱接在 `packs` 最後；其他行（分段註解、活動包、標題藝術字、預設方案）是手寫的，工具不動。（#89，2026-10-18；#387）
- 主題包中文名（#899）：`resource/base/data/theme_pack_names.json` 的 `packs` 是主題包 id → `{en, zh, cn}`（`en` 是 `pack_ids` 的名稱，`cn` 是 LLC 的簡體原文，`zh` 是 LLC release `LLC_zh-CN/MirrorDungeonTheme*.json` 的 `name`，只把簡體字轉成繁體字、字形照臺灣的標準字形，用詞照 LLC 原文，和其他 LLC 的文字同一種轉換，NOTICE.md「都市零漢化組」一節），`missing` 是 release 沒有名稱的包 id；檔頭記所用 release（`zh_release`）。設定 GUI 讀 `zh`：中文介面的主題包方案顯示中文名，英文名留在下面一行的小字，搜尋中英文名都找得到；拖到「＋」欄時的提示與飾品說明卡裡的主題包也寫中文名；沒有中文名的包照舊顯示英文名。PC 簡中執行時 Agent 用 `cn` 比對主題包頁的名稱（`agent/names.py`，ADR 0018）；英文執行辨識主題包仍靠英文名與封面。由 `tools/llc_text.py` 寫出（第 8 節「更新中文名」），`tests/test_llc_text.py` 檢查 `packs` 的每個包不是有中文名就是在 `missing`。1.121.1 的 127 個包，release `2026122501` 全部有中文名。
- 主題包 id（#306）：`pack_ids` 是名稱 → id，順序同 `packs`，收錄 `packs` 的每個名稱（配方資料 `gift_recipes.json` 的 `packs` 提到的 1507、1514、1518 現在也在 `packs` 裡）；7 個 BokGak 復刻版（1113、1116、1120、1123、1125、1127、1130）是 `packs` 的獨立項目，id 在 `pack_ids` 同一處。名稱照資料（`EN_MirrorDungeonTheme-1`）。Agent 用它把選走的主題包名稱換成 id，GUI 用它把配方的 `packs` 顯示成名稱（找不到才顯示 `#id`）。換季檢查：`tests/test_gift_recipes.py` 檢查 `packs` 的每個名稱都有 id、id 不重複、配方 `packs` 的每個 id 都在 `pack_ids` 裡（換季新增的包 id 沒補會在這裡失敗），有解包的遊戲資料時再核對每個 id 的名稱（`1119` 的名稱是實機讀到的，資料不同，例外）。
- 復刻版（資料的 `bokgak`，1.117.0 有 6 個：`Miracle in District 20`、`Yield My Flesh to Claim Their Bones`、`Timekilling Time`、`Murder on the WARP Express`、`LCB Regular Check-up`、`Nocturnal Sweeping` 各一個，id 1113、1116、1120、1123、1125、1127，都在困難第 4–5 層；1.121.1 加了 `Spring Cultivation` 的 1130，困難第 5 層與 INFINITY，資料裡沒有 `unlockCondition`，其他 6 個是 `unlockCode` 105–108，#1021）：卡面是原包的標題，下面多一行小字 `BokGak`，boss 圖不同（1113 另有 Long Battle 疊圖，`isShowBaton`）。清單收成獨立的包，名稱是原包名加 ` BokGak`（資料的名稱），不是活動包；預設方案的分數和原包相同（AALC 的片段在復刻版的標題裡一樣找得到原包）。比對時復刻版的名稱不參加標題比對和關鍵字（它包含原包的整個名稱），任何一條路認出原包、而卡片文字裡有 `BokGak` 時，就換成那個包的復刻版（`run_start.rerun_copy`）；沒有 `BokGak` 的卡是原包，但原包不在那一層時是復刻版（上面「每層比對的名稱」，#615）；標題都讀不到時，復刻版的封面（boss 圖不同）也認得出它。2026-10-22 的 112 頁裡 8 張復刻版卡加上 `tests/screens/ThemePackRefresh0`、`1` 的 2 張，`BokGak` 每次都讀得完整（有時接在標題行尾，例如 `Express BokGak`）。使用者自己的方案沒有列復刻版時，復刻版用方案的「沒列出的包」分數（設定 GUI 顯示的也是這個），不沿用原包的分數。（2026-10-25）
- 活動包：資料裡 `unlockCode` 為 9xxx 的 22 個主題包是活動劇情通關後永久加入的，其中 15 個出現在一般鏡牢，另列在 `event_packs`，用英文名稱辨認。普通、困難只在第 5 層出現的是 `Spring Cultivation`、`Twining Threads`、`Mnestic Experience`（#89，2026-10-18 定案）；它們也有 `I`，第 6–10 層也會出現：#853 那局第 6 層的 `Spring Cultivation`、第 7 層的 `Twining Threads` 都在最右邊那格，bot 照一般主題包按分數選（活動卡包設定只看第 5 層最左邊，#854）。正在進行的活動包 `The Wedge in the Wake of Dawnbreak` 在第 6、7 層沒有出現。1.119.0 的 1129 `The Wedge in the Wake of Dawnbreak` 是當時正在進行的活動（Walpurgis Night 第 10 期）的包：資料裡它沒有 `unlockCondition`（`relatedEventId` 57），`unlockcode-subchapter` 已有對應的 9129；1.121.1 的資料給了它 `unlockCode` 9129，和其他活動包一樣（#1021）；普通、困難只在第 5 層，INFINITY 每層。它也列在 `event_packs`（共 16 個），活動卡包設定照舊套在它身上。卡面標題上方有 `Walpurgis Night` 藝術字，下面是資料的名稱，所以名稱照資料（2026-11-13 實機截圖，`tests/screens/ThemePackWedge.png`）。（#773）
  - 怎麼認出活動包（#240 調查，2026-10-22）：9xxx 是 `unlockcode-subchapter` 裡的 `SUBCHAPTER_CLEAR`，也就是某段活動劇情（間章、Walpurgis Night 各期）通關後解鎖。Walpurgis Night 的每一期各有自己的解鎖碼（`walpu2`…`walpu8`）和自己的主題包名稱，所以清單逐包列名稱，不靠 `Walpurgis Night` 這個字。靜態資料（`mirrordungeon-theme-floor`、`mirror-dungeon-common-data`、`main-event`、`event`）沒有限時或「目前活動」欄位，資料只分得出「活動劇情包」，分不出「這一期正在開的活動包」。實機卡片也沒有專屬外框或標記（`captures/177_f3_theme_pack.png`，登錄在 [captures-2026-10-13.md](captures-2026-10-13.md)，截圖留在本機：`Walpurgis Night: Hatred and Despair` 的卡和一般主題包同一種卡框）。使用者說明（2026-10-22）：活動進行期間，活動包固定出現在第 5 層最左邊（AALC 也看這個位置）；已結束的活動包和一般主題包一樣，這張截圖的第 3 層就是這種情形。所以活動卡包設定只看第 5 層最左邊那張，並且只在它是活動劇情包或資料檔沒收錄的包時才套用（[03](03-decisions.md#6-主題包) 第 6 節）。
- 預設主題包方案：和使用者方案同樣的欄位（[04-settings.md](04-settings.md#8-主題包方案theme_pack_plans) 第 8 節）：每包的分數、刷新門檻、沒列出的包的分數、活動卡包的處理方式。開發者每季提供，使用者不能修改。（#11、#19、#240）
  - 1.117.0 的內容（#240，使用者 2026-10-22 決定）：分數沿用 AALC 的預設權重（`assets/config/theme_pack_list.example.yaml`，最後修改的 commit `45d9a58`，AGPL-3.0，見 NOTICE.md）；門檻 0、沒列出的包 0（不用 AALC 的 unknown −5）、活動包照分數。只取每包一個數字，屬於 [ADR 0001](../adr/0001-mit-and-no-agpl-derived-assets.md) 說的參數；檔案與程式不複製。#89 原本「不沿用其他專案的權重表」的規則由這個決定取代。
  - AALC 的鍵是標題的片段（`forgot`、`gambl`、`chick`），比對時找 OCR 文字裡第一個出現的片段（不分大小寫，困難模式是普通表再疊上困難表）。推測原因是卡面標題用了特殊字體，整串名稱不容易 OCR 完整（unverified，AALC 沒有寫原因）。對應的作法是照 AALC 的比對規則，把每個片段套到這一季 94 個完整名稱，資料檔每個分數後面的註解寫出它來自哪個片段。普通與困難兩份表沒有對同一包給不同分數。同一包的備用片段（`nag`、`dev`、`deg`、`shed`、`ssed`、`tread`、`mne`、`b·e`、`xte`、`unch`）分數相同；`compassion`（`Pilgrimage of Compassion`，1.117.0 沒有普通或困難樓層）不收；`Storefront Campout`、`An Anarchy of Colors`、`Creed of Preservation`、`Readvent of Gluttony` 沒有對應的片段，用沒列出的包的分數 0；1.119.0 的 `The Wedge in the Wake of Dawnbreak` 也一樣（2026-11-16 的 AALC 清單沒有它，#773）。
- 卡片縮圖（#241）：`resource/base/data/theme_pack_covers/<主題包 id>.webp`（寬 180，127 張共 2.13 MB，1.121.1）與 `index.json`（主題包名稱 → 檔名），給設定 GUI 的圖片模式用，清單裡 127 個包都有，沒有缺的（EXTREME 專用的 1501–1520 在 #387 補上，1525–1529 在 #1021，同一支工具從遊戲資料合成；它們的卡還沒有實機截圖可對照，也都疊了 Long Battle）。縮圖是遊戲內卡片的樣子（正面；不含頂端吊夾、放大鏡紅章，也不傾斜：實機的卡片會左右搖擺），由 `tools/theme_pack_covers.py`（排版在 `tools/theme_pack_card.py`）照卡片 prefab `MirrorDungeonThemeCardUI`（APK 玩家資料 `sharedassets7`）的疊法合成。每個欄位是讀到的值還是量到的值，分開記：
  - 讀自資料與 prefab：
    - 封面：`card_pack` 精靈圖，`mirrordungeon-theme-floor` 的 `uiConfigs.packSpriteId` 就是精靈圖名稱，分散在卡包、鏡牢、活動 bundle；隱藏包 `The B.E.`（`HiddenTheme`）在 `skinpreview-new-pack`。
    - `bossSpriteId`：boss 圖（`Everydungeon/boss/`），`[Image]Boss` 是封面 `[Image]main` 的子節點，錨點 (0.13, 0.25)–(0.875, 0.836) 相對 `main` 的矩形，不是整張卡。boss 精靈圖是 tight-packed：rect 391 × 432，貼圖只存不透明的部分（`textureRect`），UnityPy 的 `image` 也只有這部分；卡片排的是整個 rect，所以工具照 `textureRectOffset` 把它補回 rect 裡原來的位置再排（`tools/unity_files.py` 的 `sprite_image`）。沒補時 boss 圖在 335 px 高的實機卡上偏下 5–14 px。`isHideLogo`：不畫 Limbus Company logo（`MainUI_MirrorDungeon4_4_16`，錨點 (0.34, 0.26)–(0.66, 0.34)）。`isShowBaton`：疊 `Sprite/UI/ThemePack/Baton.png`（「CHAIN BATTLE」三角與青色虛線）和「Long Battle」標籤（`mirror_theme_pack_baton`，Pretendard，`#73fbed`，自動縮放 5–35）。外框是 `_4_8`（塑膠膜），輪廓遮罩是 `_4_7`，警告三角是 `_4_6`，徽章底是 `_4_4`。這些精靈圖按名稱抽並檢查尺寸，客戶端改編號時工具會報錯。
    - 徽章：`[Rect]Attributes` 是一個 GridLayoutGroup，格子 96 × 96、左上起、無間距：`attackType` 的圖示（`Icon_AttackType_pierce/hit/slash`，`sharedassets1`）在第一格，顏色是 `mapOptions` 的 `SetColor_Cleared`（1204 的 `a16a3b`，和截圖上量到的完全一致）；`attributeType` 的圖示是 `Icon_evil_2_8`–`14`，只有屬性的包放第一格，兩者都有時放第二格（順序 unverified）。
    - 標題（`[Text]Name`，TextMeshProUGUI）：矩形錨點 (0.15, 0.17)–(0.85, 0.255)、sizeDelta (9, 0)、anchoredPosition (4.5, 0)；自動縮放 1–65、換行開、置中、垂直置中、overflow、字距 −2、字間 1、行距 −5、行高 1.09 em（字型資產 `Mikodacs SDF` 的 FaceInfo：點數 195、lineHeight 212.55），字型資產另有 `normalSpacingOffset` 6，所以每個字多 +0.04 em；材質 `Mikodacs SDF UnderLine` 只有 Underlay（深色 `#040001`、偏移 (1, −1)、柔化 0，一個硬陰影），沒有外框、沒有光暈；`m_enableVertexGradient` 是關的，沒有漸層。英文名稱取自 `EN_MirrorDungeonTheme-1`（有 `specialName` 的用它，TMP 的 `<color>` 標籤分段上色，`1119` 的粉、藍兩色就是這樣來的），顏色取 `uiConfigs.textColor`，沒有時是 `ebcaa2`（截圖上量到 `ebcaa2`）。字型 Mikodacs（OFL 1.1）從玩家資料讀，不進 repo，見 NOTICE.md。
  - 量自截圖（prefab 讀不到或和 prefab 不同）：
    - 卡片根的寬度是 680，prefab 寫 650：徽章格的位置（`0.128 × 寬 + 48`）和標題的最大寬度（485）兩項獨立量測都指向 680；高度照 prefab 的 1069。原因 unverified。
    - 自動縮放的 `lineSpacingMax`（−20）沒套用：套用的話 `Flat-broke Gamblers` 會排成兩行，和截圖不符；不套用的結果（`Flat-broke Gamblers` 一行、`Charm, Wander, Doubt` 兩行、`Nest, Workshop, and / Technology` 兩行）和截圖一致。TMP 實際的規則 unverified。
    - 警告三角（`isShowWarning`）不在卡片 prefab 裡，位置 (0.38, 0.79)–(0.62, 0.92) 是對照兩張截圖估的；徽章比 96 格大約 12 %；`attributeType` 的四個（`CRIMSON`、`AMBER`、`SHAMROCK`、`VIOLET`）圖示和填色是對照截圖認的（火焰、裂岩、葉、荊棘圈），`SCARLET`、`AZURE`、`INDIGO` 的圖示和填色是猜的（unverified）。
  - `isShowBaton` 的「Long Battle」疊圖：位置、字級照 prefab。`Baton` 精靈圖也是 tight-packed，和 boss 圖一樣補回整個 rect 再排。2026-10-22 實機的 Line 1、3、4 卡對照過：三角、標籤和青色虛線的位置都和合成卡一致，縮圖相關係數 0.99。
  - 沒做：頂端吊夾、放大鏡紅章、傾斜；依帳號狀態變的部分：截圖裡的 `1404`、`1412` 實機把 boss 圖畫成黑色剪影（bundle 裡有 `<boss>_silhouette` 精靈圖；什麼條件換成剪影 unverified，推測是帳號還沒見過那個 boss），縮圖畫完整的 boss；卡片左上角的紅點（`[Script]RedDot`，新包提示）也不畫；`iconYPos`（全部 121 個資料項裡只有 6 個有，用途 unverified）；`uiRotation`、`unlockHintTextKey`、`sidePopupUnlockHintTextKey`、`nextImageColor`（地圖節點和鎖定提示用，不影響卡片外觀，unverified）；卡片上的 `Chip`、`rect_level`（執行中才出現的提示，沒有截圖）。
  - 同一份封面的 `1201`／`1203`／`1205`（`AttackType_normal`）和 `1202`／`1204`／`1206`（`AttackType_effective`）靠 boss 圖、攻擊類型圖示和標題分辨。版權屬 © Project Moon（NOTICE.md）。
- 標題藝術字（`title_art`，#246）：卡面藝術字拼不出包名時，OCR 讀到的字 → 那個包。比對規則和包名相同，比的是左邊的字（同分時算它的長度），比到後換成右邊的包名。1.117.0 有三個，前兩個從 2026-10-22 的實機錄影確認：S.E.A. 卡面寫 `The Magic Hello Bus`（讀成 `HellOBus`、`HellBus`）；The Noon of Violet 名稱上方有 `Walpurgis Night`，常讀成 `WalpurgisN The Noon of`；Line 1 的藝術字是大寫的 `LINE 1 MADNESS`，只讀得到 `MADNESS`（#266）。每季換資料時，從 log 裡比對不到的標題找新的。
- 一張卡怎麼認（#274，`run_start.pack_cards`／`rank_packs`、`pack_cover.py`）：
  - 文字框分組與過濾：OCR 框重疊或相距 < 15 px 併成一張卡，兩段文字的中心距離 < 105 px（`CARD_SPAN`；卡片寬 182、間距 211）也算同一張，所以單獨的雜訊框（`M`、等級徽章的 `IV`）不會自成一張。**只丟掉完全等於已知非標題字詞的框**（`NOT_TITLE`：`LIMBUS`、`COMPANY`、`LIMBUS COMPANY`、`CAUTION`、`CLEAR BONUS`、`LV`，只比英數字、不分大小寫）；其餘大寫字都留作那張卡的一行，交給下面各條路判斷。以前的規則是「沒有小寫字母就丟掉」（#270 另留下寬 ≥ 80 px 的大寫框），會把大寫的標題字（`MADNESS`、`THE DUSK OF AMBER`、`WARP EXPRESS`）一起丟掉；logo 第二個字讀壞的雜訊（`WOPIS` 之類）現在留著：在標題行的前面時，名稱比對從各行起點試，會跳過；夾在標題行中間的雜訊（112 頁裡 1 張 Miracle in District 20 的 `OROAOZO`、`中R电`）會讓整標題比對失敗，由關鍵字接手。112 頁的詞表與兩種過濾的比較在 [theme-pack-recognition.md](../perf/data/05-game-data/theme-pack-recognition.md)。
  - 認的路徑（每張卡取第一個認出的，log 的 `floor N card reads` 一行寫每張卡走哪條）：`name` 整個標題（上面的標題比對）→ `title_art` → `keyword` → `cover N` → `shared`（標題像好幾個包而它們分數相同）→ `unread`（用「沒列出的包」分數）。
  - `keyword`：每個包取一個全表唯一的關鍵字（`run_start.pack_keywords`）：名稱裡最短、且沒有其他名稱（含 `title_art` 的字）包含它的單字（至少 4 個英數字），沒有這樣的單字時取名稱裡最短的唯一片段（`Line 1` → `ine1`）；全表沒有的包就沒有（`S.E.A.`：`sea` 在 `Mountain of Corpses, Sea of Blood` 裡）。OCR 只讀到一部分標題時，卡片文字裡找到關鍵字就認那個包（`match_keyword`：關鍵字原樣出現的優先，同一張卡有兩個包的關鍵字就不猜；沒有原樣的，7 個字以上的關鍵字容許錯一個字，相似度 ≥ 0.85，覆蓋字數最多的贏）。112 頁 531 張卡掃過，關鍵字從沒指向別的包（誤認 0）。
  - `cover`：整個標題都對不上時，用卡面圖案比對封面（#241 的縮圖）。`data/theme_pack_signatures.json` 每個包一張彩色縮圖（BGR，12 欄）：卡面圖案區（卡高 0.18–0.62，16 列）接上標題區（0.74–0.90，6 列），兩塊的格子都約 9 px 高（`pack_cover.BANDS`）；畫面上的卡切同樣兩塊、同樣縮圖，比相關係數；最高的 ≥ 0.5 且領先第二名 ≥ 0.1 才算（`pack_cover.read_cover`），標題已經縮小範圍（`Line` 像 Line 1–3、5）時只在那幾個包裡比。卡片位置取標題中心貼齊以 x = 640 為中心、半個間距（105 px）為格的格線。限制：boss 還沒見過的包，實機把 boss 畫成黑色剪影，封面是彩色的，相關性低，這種卡 cover 不出聲；圖案相同、標題也幾乎一樣的包分不出（`Line 4 - Section #3`／`#4`、`Repressed Wrath`／`Unbound Wrath`；EXTREME 專用的 `A Beautiful Voice`／`Bearers of Weight` 兩張都是暗紅剪影，封面本身貼回畫面也不出聲，#387）；圖案相同、標題不同的包（The Outcast／The Dream Ending）靠標題區分得出。112 頁 531 張卡：讀對 516、不出聲 15（含剪影卡、圖案相同的包和其他沒有領先 0.1 的卡，沒有逐張分類）、讀錯 0，8 張復刻版卡都讀成自己的復刻版；復刻版還沒有自己的封面時（同樣以復刻版為正確答案）是 508／21／2（8 張復刻版卡：2 張讀成原包或 Miracle in District 20，6 張不出聲），只比圖案區時是 490／41／0，修正封面 boss 圖層的位置之前不出聲 64 張。實機上只有標題 OCR 對不上的卡才走 cover，所以標題區常常也是讀不清的那一塊，這個數字是卡片全部照得清楚時的上限；卡片左右搖擺時重疊的卡不出聲（傾斜但完整的卡可能讀對），所以先等卡片停下再讀（spec 03 第 6 節）。
- 使用者的主題包方案不在資料檔，存在設定檔，格式見 [04-settings.md](04-settings.md#8-主題包方案theme_pack_plans)。方案裡沒列出的主題包（例如新一季才出現的）用方案的「沒列出的包」分數；空的方案等於全部用這個分數，不報錯。（#11、#19，2026-10-14 定案；#240）

**範例**（主題包名稱取自先前季節，僅示意；「燒傷隊」是使用者在設定檔建立的方案）：

| 主題包 | 預設（資料檔） | 燒傷隊（設定檔） |
|---|---|---|
| `Burning Haze` | −5 | 8 |
| `Sinking Deluge` | −5 | 3 |
| `Hell's Chicken` | 1 | 0 |
| 刷新門檻 | 0 | 3 |

**使用規則**（#11）：

- 選分數最高的，同分選最左邊。（#240）
- 卡片上標記 NEW，或標題比對不到清單的，用方案的「沒列出的包」分數。
- 標題比對（`run_start.match_title`，#89）：只比英數字、不分大小寫。每個主題包名稱在 OCR 文字裡找一段同樣長度、最像它的片段，相似度 ≥ 0.8 才算候選；所以標題上方的 logo 碎字、沒讀到的第二行都不影響，短標題錯一兩個字（`Lime 2`、`Lake Wor1d`）仍比對得到。候選之中取「相似度 × 名稱長度」最大的，而且要比第二名多 1 個字以上：`Mountain of Corpses, Sea of Blood` 裡的 `Sea` 不會被認成 `S.E.A.`；`Line` 這種分不出 Line 1–3 的就算比對不到；6 個字以內的名稱錯一個字時，只有 OCR 文字不到名稱 3 倍長才算候選（`SHORT_NAME`、`SHORT_READ_TIMES`，#615）：長的讀法裡差一個字的片段多半是別的標題的碎片，例如合成卡 `Murder on the WARP Express` 的 `ON THE` 加 `EX` 拼成 `theex`，和 `The B.E.` 的 `thebe` 只差一字，而 `The B.E.` 是預設方案分數最高的包（10）；分不出的幾個包分數相同時，用那個分數（預設方案的 Line 1–5 都是 −5），否則用「沒列出的包」的分數。
  - 離線檢查（#240，2026-10-22）：用現行的標題 OCR 與比對跑 `tests/screens/` 與實機截圖的 10 張主題包頁（其中 3 張是同一個畫面），32 張卡全部比對正確，包括有 logo 碎字（`LImBUS`、`enUPAm`）和標題分兩行的卡。以前實機 log 的 353 張卡中有 21 張比對不到：BokGak 後綴與 logo 前綴（共 4 張）是舊版比對造成的，現行比對已經比得到；`World Lake`／`Abyss Crawling`（共 3 張）是兩行標題的順序讀反（推測是卡片傾斜，unverified）；`HellOBus`、`Mirac inDistrict…`、`WalpurgisN The Noon of`、`Emotio`（共 10 張）是藝術字標題讀錯或讀不完整；2 張 `Time` 是同一張卡的標題被拆成兩欄；2 張 `Line` 分不出是哪個 Line 包，照它們共同的分數。AALC 的片段只救得回順序讀反的 3 張（`lake`、`abyss`），救不回藝術字那幾張，還會把拆出來的 `Time` 當成 `Timekilling Time`，所以不加片段比對當後備。順序讀反改成各行也倒過來比一次、取名稱較長的那個（`run_start.match_card`，#240）：第 5 層最左邊的一般包要是讀反，否則會被當成資料檔沒收錄的活動包。逐卡的 OCR 原文與比對結果、比對不到的 log 讀法在 [theme-pack-ocr.md](../perf/data/05-game-data/theme-pack-ocr.md)；截圖、實機 log 和離線檢查用的腳本留在本機。
  - 錄影檢查（#246，2026-10-22）：49 次讀包的錄影逐幀重跑 OCR。卡片發下後先滑入再左右搖擺，約 2.8 s 才停；bot 原本在標題出現後 0.6–1.1 s 就讀，搖擺中單幀只有 75% 的畫面每張卡都對，停下後 43/43 幀全對。所以先等卡片停下才讀（spec 03 第 6 節）。上面的推測更正：`HellOBus` 是 S.E.A. 不是 Hell's Chicken，`WalpurgisN The Noon of` 是 The Noon of Violet（兩者改用 `title_art` 認）；`Emotio` 是第三張卡還沒滑進來就讀了，漏掉整張 Hell's Chicken；`Time` 是卡片傾斜時同一行標題拆成兩個框。比較表與方法在 [theme-pack-ocr.md](../perf/data/05-game-data/theme-pack-ocr.md)。
- 畫面上最好的包分數低於方案的刷新門檻時，才用免費刷新，次數照鏡牢任務選項 `run.theme_pack_refresh`；刷新用完後選分數最高的，絕不卡住。（#11、#19、#240）

## 3. 事件覆寫表

**用途**：只放例外。沒列出的事件照通用規則處理：一般選項依事件表（第 7 節）的實際效果排序，比不到事件表時照提示文字套同樣的 5 級（03 第 10 節）；技能判定選成功率等級最高的罪人。通用規則見 [03-decisions.md](03-decisions.md)。（#11、#93）

**內容**：問題文字 → 選項文字。問題文字用模糊比對；選項用選項文字指定，不用位置。一開始是空的，依 `runs.jsonl` 與錯誤截圖逐步補充。不為每個事件寫動作腳本。（#11，[ADR 0005](../adr/0005-game-data-files-separate-from-user-settings.md)）

**檔案**：`resource/base/data/events.yaml`，問題文字 → 選項文字。選項文字出現在畫面上某個選項裡就選它。（#28）

**使用者覆寫**：在 GUI 的表格編輯，存在設定檔的 `event_overrides`；同一個問題文字兩邊都有時以設定檔為準（[04-settings.md](04-settings.md#10-事件覆寫event_overrides)）。（#11、#19，2026-10-14 定案）

**範例**（虛構內容，僅示意）：

| 問題文字 | 選項 |
|---|---|
| `What will you do with the box?` | `Leave it` |

**目前的例外**：強化人工廠事件的按鈕頁（801202–801204，戰鬥中途）問 `<DO YOU LOVE THE CITY YOU LIVE IN?>`，固定選 `No.`：按三次會停掉工廠，機械人不再復活；選 `Yes.` 的結果之一是工廠爆炸，罪人被波及。三頁的兩個選項在事件表都是 `other`，通用規則會選第一個 `Yes.`，靠這條覆寫選 `No.`。（#959、#969）

## 4. 試煉表

**用途**：Boss 後的選擇評分：選項分數 = 飾品分數 −（試煉分 + `level` × `Enemy Level Up` 的 N），`level` 是 0.36，規則見 [03](03-decisions.md#12-選飾品boss-後的選擇與試煉)。（#17、#381）

**檔案**：`resource/base/data/trials.yaml`，由 `tools/trial_table.py` 從拆包的客戶端資料產生，不手改。檔頭寫客戶端版本、產生方式與 © Project Moon（NOTICE.md 同）。（#381）

- `model`：`early_pools`（第 1–4 池用另一組權重）、`level`（`Enemy Level Up` 每級的 pt：`late` 的攻擊等級加防禦等級，0.34 + 0.02）、`coin_budget`、`coin_in`、`coin_over`（第 5 池起硬幣威力在本局預算內與超出時每單位的 pt）。`weights`：兩組詞條權重，`early`（第 1–4 池）與 `late`。權重只寫在 `tools/trial_table.py` 一處，產生時寫進檔案。
- `pools`：第 n 池的試煉數。第 n 池是打完第 n 層 Boss 後的選擇，四個模式（NORMAL、HARD、INFINITY、EXTREME）第 n 層用同一個池，共 14 池（第 15 層沒有），池大小 6,7,8,9,8,8,8,8,8,7,7,7,7,7。
- `trials`：試煉名稱 → `{id, pool, effects, score}`，105 個，名稱不重複。`effects` 是加在敵方的詞條（`offense`／`defense` 攻擊／防禦等級、`hp`／`boss_hp` 血量／Boss 血量 %、`clash`／`final`／`base` 拼點／最終／基礎威力、`coin` 正負硬幣威力、`taken` 受到傷害 −%、`dealt` 造成傷害 +%、`defskill` 防禦技最終威力）；`score` 是 pt，第 5 池起的硬幣按預算內算，執行時超出 `coin_budget` 的單位再加 `coin_over − coin_in`。

例：

```yaml
model: {early_pools: 4, level: 0.36, coin_budget: 0, coin_in: 1.5, coin_over: 3}
trials:
  Growth II: {id: MD526, pool: 2, effects: {hp: 10}, score: 0.05}
  Brutality: {id: MD548, pool: 4, effects: {coin: 1}, score: 4}
  Brutality II: {id: MD558, pool: 5, effects: {coin: 1, dealt: 5}, score: 2}
```

**來源**：名稱與說明取自 `EN_Bufs_Mirror5.json`（MD511–MD598）與 `EN_Bufs_Mirror6.json`（MD6101–MD6147）；數值取自靜態資料 `buff/mirror-dungeon-5-floor-buff.json`、`mirror-dungeon-5-infinite-floor-buff.json`、`mirror-dungeon-6-infinite-floor-buff.json`；池取自 `mirrordungeon/mirrordungeon-08*.json` 的 `floors[i].enemyBuffPool`。池裡是隱藏飾品，沒有連到試煉的欄位：第 n 池的第 k 個對應第 n 階的第 k 個試煉，依據是每池數量與每階試煉數相同，實機 28 張卡（第 1–4 池）也全部符合；第 5 池以後沒有實機對照。（#381）

**產生時的檢查**（資料改版時失敗，要人工看）：四個模式同層同池；第 n 池大小等於第 n 階的試煉數；靜態數值與英文說明一致（說明用 Agent 讀效果行的同一個解析器讀，所以也檢查了它；唯一例外 Body Up II 的 Max HP 靜態 12.5%、說明與畫面 10%，以靜態為準）；正負硬幣威力成對；沒有不認得的能力名；名稱不重複。`tests/test_trials.py` 在本機有拆包資料時跑 `tools/trial_table.py --check`，確認提交的檔案就是資料算出的結果。（#381）

**使用者覆寫**：在 GUI 的「試煉分數覆寫」表格編輯，存在設定檔的 `trial_risk_overrides`，以英文名稱取代 `score`；名稱不在試煉表裡的覆寫不起作用（[04-settings.md](04-settings.md#11-試煉分數覆寫trial_risk_overrides)）。（#17、#19，2026-10-14 定案；#381）

## 5. 選路權重

**用途**：地圖頁只看相鄰一欄，依權重貪婪選擇，越低越優先。（#12）

**內容與預設值**（#12）：

| 節點類型 | 普通 | 困難 |
|---|---|---|
| 事件 | 1 | 1 |
| 普通戰鬥 | 2 | 2 |
| Focused 集中（`AB_BATTLE`） | 4 | 4 |
| 異想體戰 Abnormality（`HARD_AB_BATTLE`） | 5 | 5 |
| Risky 精銳（`HARD_BATTLE`） | 6 | 8 |
| 無法辨識 | 9 | 9 |

- 困難模式的權重和普通模式相同，只把 Risky 改為 8，所以無法辨識仍然排最後。（#12、#19）
- 商店不在上表：bot 不特地找商店，所以資料檔給它 7，排在可辨識的戰鬥之後、無法辨識之前，兩種難度相同。資料檔是 `resource/base/data/map_weights.yaml`。（#26）
- Boss 只在它是唯一可走的節點時才走；這是規則，不是權重。（#12）
- Hidden Battle 不在上表：它不在地圖上，點了事件節點（不是戰鬥節點）之後才跳出它的確認視窗（使用者 2026-11-22，#868）。資料檔的 `hidden: 10`（#849）沒有程式讀，留著是為了維持資料格式 2 的欄位結構（拿掉要換格式版本，[ADR 0012](../adr/0012-resource-package-hot-update.md)）。
- 同權重時選下一欄可走路線最多的節點，見 [03-decisions.md](03-decisions.md)。（#12）

## 6. Cost 對照表與商店數字

這些數字放在資料檔，不寫成程式常數。（#19）

**節點 Cost**：戰鬥節點與 Boss 的種類由 Cost 數字＋難度查這張表（資料檔 `map_weights.yaml` 的 `node_costs`，#91，2026-10-21；原本只供參考；Boss 自 #284 起）。同一難度內各不相同；外圈與禮物盒只在數字讀不到時才用，見 [03-decisions.md](03-decisions.md) 第 7 節。

| 節點類型 | 普通 | 困難 | 外圈 | 禮物盒 |
|---|---|---|---|---|
| 普通戰鬥 Regular（`battle`） | 75 | 85 | – | – |
| Focused 集中（`focused`） | 100 | 120 | – | ✔ |
| Risky 精銳（`risky`） | 120 | 150 | ✔ | ✔ |
| 異想體戰 Abnormality（`abno`） | 150 | 180 | ✔ | ✔ |
| Boss（`boss`），第 1／2／3／4–5 層 | 200／240／300／400 | 250／300／375／500 | – | – |
| Boss（`boss`），第 6–15 層（第 6、7 層實機，8–15 層推論） | 400 | 500 | – | – |

Boss 的 Cost 是遊戲資料 `mirror-dungeon-common-data-md8.json` 的 BOSS cost（`originbattlevictorycostvalueList` 200、`…HardLevel` 250）乘 `battleCostWeightsByFloor` 的 BOSS 權重（第 1–5 層 1、1.2、1.5、2、2）。2026-10-23 實機的節點面板：普通 200／240／300（第 1–3 層），困難 250／300／375／500（第 1–4 層）；普通第 4、5 層的 400 和困難第 5 層的 500 還沒在實機看過。

第 6 層以後（#849）：`battleCostWeightsByFloor` 只有第 1–5 層（`floor` 0–4）五列，第 6 層以後沿用第 5 層那一列是推論，第 1、2 步探路局（#854、#856）核對。第 6 層以後一定是 HARD（推論：進第 6 層的條件是第 1–5 層全 HARD），所以實際只會看到困難欄的值；普通欄補上是為了表完整。照這個推論，第 6 層以後的 Boss 是 500，表裡已有，不改。第 6、7 層核對過（#854，#853 那局 2026-11-27）：兩層 Boss 的節點面板都是 Clear Rewards Cost 500，第 6 層地圖的普通戰鬥 85、Focused 120、Risky 150，和困難欄相同；第 8 層以後還沒走到。

Hidden Battle 不在上表（#868）：遊戲資料的 `HIDDEN_BATTLE` cost（普通 400、困難 500）乘它的權重（`battleCostWeightsByFloorIdx` 5，每一列都是 2）是 800／1000，`hiddenBattleInfo` 的 `minFloorCondition` 是 11、`probInfo` 每層 0.1（只在第 11–15 層，每層 10%）。但它不在地圖上：地圖上看起來就是一般事件節點，點了事件節點（不是戰鬥節點）之後才跳出它的確認視窗（使用者 2026-11-22），所以地圖上不會有這個 Cost：`node_costs` 沒有 800／1000，地圖上讀到它們也不當成任何節點類型（由外圈、禮物盒決定），Cost 數字只讀三位數的裁切範圍一次。

**困難模式的實測 Cost**：下表是 2026-10-13 困難鏡牢實機看到的節點 Cost 標記，不是資料檔的預設值，也不是 wiki 的數字。節點欄是當時的稱呼；照上表（#91）重新對照後與上表一致：外圈 150 是困難 Risky、180 是困難 Abnormality，禮物盒無外圈的 120 是困難 Focused。

| 節點 | 實測 Cost | 實機截圖 |
|---|---|---|
| 普通戰鬥 | 85 | `captures/23_after_pack_pull.png`、`178_f3_map.png` |
| 橘色 `WARNING` 外圈（當時稱 Focused；Risky、Abnormality） | 150、180 | `captures/152_focused_node_selected.png`、`178_f3_map.png`、`223_f5_map.png` |
| 禮物盒、無外圈（當時稱異想體戰；Focused） | 120 | `captures/179_f3_abno_node_selected.png`、`225_f5ev_map.png` |
| 事件、商店 | 沒有 Cost 標記 | `captures/131_f2_event_selected.png`、`74_battle4_map.png` |
| Boss | 第 1–4 層依序 250、300、375、500；第 5 層沒有標記 | `captures/74_battle4_map.png`、`175_f2_map_after_supershop.png`、`196_f3_map_before_boss.png`、`216_f4_map_before_boss.png`、`230_f5abno_rewards_map.png` |

商店節點的選取面板顯示的是下一個 Boss 的 Cost，不是商店本身的。

**商店數字**（#10、#19）

| 項目 | 值 |
|---|---|
| 普通刷新費用 | 15 起，每次 +15 |
| 定向刷新費用 | 90 起，每次 +15 |
| 刷新條件 | Cost ≥ 刷新費用 + 120（定向與普通刷新相同） |
| 全體治療門檻 | 100 |

**檔案**：`resource/base/data/shop.yaml`，放全體治療（每項治療）費用 `heal_cost`、刷新條件的 `refresh_margin`、合成點數（`fusion_points`、`fusion_tiers`）和技能替換的換法（`skill_replacement`，下表）。刷新費用 bot 從商店按鈕下方讀，不放資料檔。（#29）

**技能替換**（#264、#454）：`skill_replacement` 列三種換法。換法 `a_b` 把一張技能 a 換成技能 b。設定檔只寫目標張數，要用哪幾種換法由目標推得（[04](04-settings.md) 第 9 節），所以設定裡不出現這些鍵。價格取自遊戲資料的 `upgradePersonality`（#264 查證）；bot 點之前照樣讀畫面上的價格，以畫面為準。GUI 用這份的 `from`、`to` 標出換法（不標價格），GUI 在建置時把這個 YAML 一起打包。商店（#455，`Shop.replace_skill`）用 `from`、`to` 判斷哪些換法讓張數更接近目標、算出換後的張數；要付多少只看對話框上讀到的價格，`shop` 這欄不拿來預測或決定，只由測試核對它等於 #453 實機對話框的 45／75／120（`tests/test_shop_skill.py`）。`id_search` 兩欄是 ID Skill Search（#456）的價格，同樣不拿來預測或決定要付多少（付的是對話框讀到的價格）：只用來認出對話框現在付哪一種（`shop.pay_mode`：三個價格等於 `cost` 欄是 Cost、等於 `starlight` 欄是星光，[03](03-decisions.md) 第 13 節「ID Skill Search」）。#456 實機的對話框是 90／150／240 與 25／50／75，和這兩欄一致（`tests/test_shop_skill_screens.py`）。

| 換法 | 鍵 | `from` → `to` | 替換格（Cost）`shop` | ID Skill Search（Cost）`id_search.cost` | ID Skill Search（星光）`id_search.starlight` |
|---|---|---|---|---|---|
| 技能 1 → 3 | `s1_s3` | 1 → 3 | 120 | 240 | 75 |
| 技能 2 → 3 | `s2_s3` | 2 → 3 | 75 | 150 | 50 |
| 技能 1 → 2 | `s1_s2` | 1 → 2 | 45 | 90 | 25 |

實機的刷新費用（普通 15 → 30、定向 90 → 105）與治療費用（每項 100）和上表一致（實機：captures/107_shop_after_refresh.png、captures/82_shop_heal_page.png）。

## 7. 事件表

**用途**：事件頁依每個選項的實際效果排序（規則見 [03-decisions.md](03-decisions.md) 第 10 節）。（#93）

**檔案**：`resource/base/data/event_table.json`，由 `tools/event_table.py` 從拆包的事件表（`tools/events_md8.py` 產生的 `events-md8.json`，遊戲客戶端 1.121.1 的靜態資料與英文在地化）裁出。檔頭的 `note` 與 `client` 寫來源與版本。使用者不能修改；例外改用事件覆寫表。

**內容**：每個有敘事文字的選擇事件一筆（1.121.1 是 219 筆，同一頁不同 id 的合併），只留 bot 要用的欄位：

| 欄位 | 內容 |
|---|---|
| `id` | 遊戲的事件 id，只供查閱 |
| `key` | 故事文字的最後 60 個英數字（小寫）：敘事框顯示的是故事結尾 |
| `options[].text`、`hint` | 選項文字與下方提示（去掉 `<i>` 這類標籤；角括號裡的字遊戲照樣顯示，留著，如 801203 的 `<DO YOU LOVE THE CITY YOU LIVE IN?>`，#959）；畫面上的選項靠這兩項對到表上 |
| `options[].kind` | `direct`、`random`、`check`、`check_fail_gift`、`followup`、`battle`、`check_other`、`followup_other`、`other`；`random` 的提示是 `???`（971055）或寫明機率（971003），兩者在 03 第 10 節分屬不同級 |
| `options[].gifts` | `[體系, 取得方式]`，取得方式如 `direct`、`check_pass`、`check_fail`、`win_battle`、`later_direct` |
| `options[].gift_ids` | `[飾品 id, 取得方式]`，與 `gifts` 同一批飾品、同樣的取得方式，但留下 id，供依想要類別（03 第 10 節）判斷；id ≥ 990000 的是隱藏的戰鬥 buff，不算飾品，不收 |
| `options[].odds` | 結果不確定的選項（隨機選項，或看隊伍 SP 的選項）的各分支，見下方「分支」；結果確定的選項沒有這欄。bot 目前不用（#234） |
| `options[].fail` | 選項開始的判定失敗時的各分支（HP、SP、開戰、Cost 增減等），見下方「分支」；不開判定、或資料裡判定沒有失敗結果的選項沒有這欄（失敗什麼都不發生寫 `[{"p": 1, "gets": []}]`）。bot 目前不用（#234） |
| `options[].next` | 選項通往的、沒有敘事文字的後續頁 id（在 `pages`） |
| `pages` | 沒有敘事文字的 5 個選擇頁（Boss 戰中途與部分後續頁）：`id` 與 `options`，選項欄位同上；沒有 `key`，bot 比不到，只供查閱（例如 90102301 每選一次機率加 12.5%） |

取得方式共八種，對到 #420 列的六類：`direct` 直接給；`check_pass` 判定通過才給；`check_fail` 判定失敗才給；`win_battle` 打贏才給；`direct_random` 機率給；`later_direct`、`later_direct_random`、`later_win_battle` 下一頁才給（之後那一頁再依自己的條件給）。表內存原本的八種，六類是讀取端的對照。

飾品的體系取自靜態資料 `ego-gift-mirrordungeon` 的 `keyword`：`events_md8.py` 取到的是同 id 第一筆、沒有 keyword 的紀錄，會把 Grimy Iron Stake 這類飾品讀成 Keywordless，`tools/event_table.py` 重新查一次。沒有敘事文字的 5 個選擇頁（Boss 戰中途與部分後續頁）不在 `events`，照提示文字規則處理；它們的選項寫在 `pages`。

事件的故事與選項文字取自英文在地化的 `EN_ActionEvents*` 與 `EN_AbEvents*`。同一個 id 兩邊都有時，用有故事或選項的那筆，不論檔名排序；在它之前讀到的那筆（`EN_AbEvents` 檔名排在前面）只補它沒有的欄位（如 863301 的標題）：`EN_AbEvents` 裡有 9 筆只有 `prevDesc`，檔名又排在前面，先前這 9 個事件因此沒有選項文字，只能落到 `pages`（#969）。選項文字依選項在 `eachOptionList` 裡的位置取，不依 `index`：863301 的 `index` 是 0、1、3、4，在地化依序列了 4 個選項（依位置對應是推論，遊戲實際顯示待實機確認，#969）。

**分支**（`odds`、`fail` 的每一項）：`{"p": 機率, "gets": [...]}`；機率隨選過的次數累加時寫 `{"p_per_pick": 每次的增量, ...}`（另一分支寫負的增量，表示其餘）；其他條件（如隊伍平均 SP）寫 `{"if": "遊戲的條件", ...}`。`gets` 是效果：`[hp|sp|hp%|sp%, 量, 對象]`（`%` 是佔最大值的比例）（扣為負，`max` 為補滿）、`[cost, 量]`、`[gift|win_gift|buff|win_buff, id]`（`win_` 打贏才給，`buff` 是隱藏的戰鬥 buff）、`[battle, 戰鬥 id]`（開戰）、`[next, 事件 id]`；`Nothing` 不寫，效果本身的條件（如只對沒有某罪孽 affinity 攻擊技能的人格）不留。例：971055 `???` 是 `[{"p": 0.01, "gets": [["gift", 9800]]}, {"p": 0.99, "gets": [["cost", 50]]}]`。`tools/event_table.py` 遇到不認得的效果就停下，換季時補上。

## 8. 每季更新檢查清單

新一季鏡牢開始時，開發者依序：

0. 遊戲改版（模擬器上的版本和資料檔的 `client` 不同）時，先用 `tools/game_data.py` 拉新資料並重產（#625）：
   - `uv run python tools/game_data.py status`：印出模擬器、`.local/unpack/` 與資料檔各自的版本；模擬器和資料檔不同時結束碼是 1。只讀 `adb shell dumpsys` 與快取的資料夾清單，不需要號碼牌。
   - `uv run python tools/live/queue.py run --resource bench --name game_data -- uv run --group unpack python tools/game_data.py update`：唯讀 `adb pull` 版本資料夾變了的 UnityCache bundle、`Localize`（英、日、韓）、Addressables 目錄、`global-metadata.dat` 與 APK（解出 `apk-data/`），拆出靜態資料，放進 `.local/unpack/`（被換掉的舊檔搬到 `.local/unpack/prev/<舊版本>/`，`client.json` 記版本），再依序跑下面各步的產生工具（中文名用 LLC 最新 release），最後印出每個資料檔的差異（JSON 表列出新增、刪掉、改了的 id）和靜態資料改了哪些檔。各步也可分開跑：`pull`、`install`、`regen`、`diff`。
   - 不動遊戲：不啟動、不點擊，只讀 `/sdcard/Android/data/com.ProjectMoon.LimbusCompany/files/` 和已安裝的 APK。
   - 模擬器沒更新或沒開時，加 `--cdn`（`tools/game_cdn.py`，#1021）：`status --cdn` 比 APKPure 上最新 XAPK 的版本；`pull --cdn --localize <資料夾>` 從 XAPK 用 HTTP Range 取 APK（`base` 與 `UnityDataAssetPack`），從資產包的 `assets/aa/settings.json` 讀出這一版的 Addressables 遠端路徑（`https://downloadaos.limbuscompanycdn.org/a<日期>_<id>/`），下載 catalog 與版本變了的 bundle，放成和 `adb pull` 相同的結構。catalog 列了但 CDN 回 404 的 bundle（1.121.1 有 20 個）不下載：本機有舊版的維持舊版，沒有的就沒有；`install` 把它們記在 `client.json` 的 `not_on_cdn`。其中 `fmodtitle_*`、`scriptableobject_*` 是 APK 資產包 `assets/aa/<遠端資料夾>/` 內建的，其餘 18 個（16 個 `mp4_*`、`prefab_*`、`archive_*`）沒查原因；1.121.1 的 `regen` 沒有因為少了它們而停下。英文等文字 Localize 不在 CDN 上，是遊戲啟動後向伺服器下載的，所以 `--localize` 指向啟動過一次的客戶端的 `Localize` 資料夾（Steam 版是 `LimbusCompany_Data/Assets/Resources_moved/Localize`；它的 JSON 換行是 LF，模擬器的是 CRLF，內容相同）。Steam 版要點過標題畫面、確認下載、進到大廳才會寫入 Localize；啟動它要 `emulator` 號碼牌（同一個帳號）。
   - 差異要人看：新主題包要搬到該在的分段（下面第 1 步），事件、試煉、飾品的差異寫進 PR，影響 bot 的列進下一批實機。釘了數量的測試（飾品數、配方數、預設清單的個數）和預設飾品清單（第 9 節的規則：新的無體系主題包飾品要加進 `want`）要手動跟著改。
   - 接到每日任務：每日任務跑完後執行 `status`；結束碼 1（模擬器的版本和資料檔不同）時，主線程派一個任務跑 `update`、更新上面要手動改的部分並開 PR。`status` 只讀 `adb`，不需要號碼牌，也不動遊戲。LLC 的新 release 通常比改版晚幾小時：`gift_recipes.py` 遇到 release 裡沒有的新飾品名會停下，這時等 LLC 出新版再跑 `regen`。
1. 更新主題包清單（含樓層），並提供這一季的預設主題包方案。使用者方案裡沒有的新主題包自動用方案的「沒列出的包」分數，不必改設定檔。（#11、#19、#240）
   - 樓層與 id：`uv run python tools/theme_pack_floors.py`（讀 `.local/unpack/` 的靜態資料與英文在地化，不需要 `bench` 號碼牌）。新包接在 `packs` 最後，名稱是資料的名稱：搬到它該在的分段、實機標題不同時改名（`pack_ids` 跟著改），再跑一次 `--check` 確認沒有差異。（#387）
   - 重產卡片縮圖：先把新版客戶端的 `UnityCache`、APK 玩家資料（`apk-data/assets/bin/Data`）、靜態資料與英文在地化拆到 `.local/unpack/`（見 `docs/agents/local-dev.md`），再 `uv run python tools/live/queue.py run --resource bench --name theme_covers -- uv run --group unpack python tools/theme_pack_covers.py --contact-sheet <檔名>.png`（要 `bench` 號碼牌：讀玩家資料與 bundle 索引列出的 bundle；新版客戶端的 bundle 要先整個讀過一次，約 12 GB，才進索引）。工具依 `theme_packs.yaml` 的 `pack_ids` 找資料，印出 `no cover:` 的包（新包沒有封面時 GUI 顯示名稱）；卡片零件的精靈圖名稱或尺寸對不上時直接報錯，表示客戶端改了圖集編號，要重讀卡片 prefab（`MirrorDungeonThemeCardUI`，在 `sharedassets7`）。`tests/test_theme_pack_covers.py` 檢查每個包都有檔、寬度和總量。（#241）
   - 重產卡片縮圖之後，再跑 `uv run python tools/theme_pack_signatures.py` 更新 `theme_pack_signatures.json`（只讀縮圖，不需要遊戲檔）；`tests/test_pack_cover.py` 檢查檔案和縮圖一致。新一季的 `NOT_TITLE`、關鍵字和 cover 效果用 `uv run python tools/pack_stats.py <截圖資料夾> --glob "*raw*.png"` 重跑（離線 OCR）。（#274）
2. 重產試煉表：`uv run python tools/trial_table.py`（讀 `.local/unpack/`），檢查失敗時先看資料改了什麼；NOTICE.md 的版本一併更新。（#17、#381）
3. 檢查選路權重、Cost 對照表與商店數字是否仍符合遊戲。（#10、#12）
4. 依上一季的記錄補充事件覆寫表。（#11）
5. 拆包新版客戶端，重跑 `events_md8.py`（換成這一季的鏡牢編號）與 `tools/event_table.py` 更新事件表（`tests/test_rewards.py` 有拆包時會比對重產結果與已提交的檔案，不一致就失敗），NOTICE.md 的版本一併更新。（#93）
   - 重產合成飾品表（連 `extra_gifts`，和每個主題包的專屬飾品池 `pack_gifts`：主題包 id → 它的 `specificEgoGiftPool`，想要類別 `want_kind` 用它，#417；換季先看遊戲資料 9000–9999 的飾品 id 有沒有新增，重產後 `tests/test_gift_cells.py` 會對照）：`uv run python tools/live/queue.py run --resource bench --name gift_recipes -- uv run --group unpack python tools/gift_recipes.py`（用法見工具檔頭）。（#277）
   - 更新中文名：`uv run --group unpack python tools/llc_text.py --release <LLC 最新 release>`，改寫 `gift_search.json`、`gift_recipes.json`、`assets/resource/base/data/graces.json` 的中文名與星之恩惠的中英文效果文字（英文取自 `.local/unpack/` 的 `EN_DungeonStartBuffs_MD7.json`，#751），`assets/resource/base/data/theme_pack_names.json` 的主題包中文名（依 `theme_packs.yaml` 的 `pack_ids`，所以換季時排在主題包清單之後；release 沒有的新包列在 `missing`，GUI 顯示英文名，#899），以及 `assets/resource/base/data/gift_effects.json` 的飾品效果文字（GUI 顯示的每個飾品，一段段文字加上狀態詞表；中文取自 LLC，英文取自 `.local/unpack/` 的 `EN_EGOgift_*`，狀態詞的顏色與圖示名取自靜態資料 `buff/*.json`，每個飾品的罪孽屬性 `sin` 取自 `ego-gift*` 的 `attributeType`（#786）；飾品資料換季後也要重跑，`tests/test_llc_text.py` 檢查飾品和 GUI 的目錄一致，#721、#764），並記下所用 release；NOTICE.md 的 release 一併更新。（#280）
   - 預設飾品清單：確認 `gift_lists.yaml` 的 id 都還在 `gift_search.json`、`gift_recipes.json`、殘影裡（`tests/test_gift_lists.py` 會檢查，也檢查內容符合第 9 節）；重產 GUI 圖示：`uv run python tools/live/queue.py run --resource bench --name gift_icons -- uv run --group unpack python tools/gift_icons.py`。（#293）
   - 狀態圖示：`llc_text.py` 之後，`uv run --group unpack python tools/buf_icons.py` 重產 `assets/resource/base/data/buf_icons/<圖示名>.webp`（`gift_effects.json` 的狀態詞用到的 `Assets/Resources_moved/Buf/<圖示名>.png`，32 px）；索引 `.local/unpack/out/sprite-index.tsv` 還沒有新客戶端的包時，第一次要讀完所有包，那時用 bench 佇列跑；`game_data.py regen` 也會跑它。找不到某個圖示時工具直接報錯，表示客戶端搬了狀態圖示；`tests/test_buf_icons.py` 檢查檔案正好是資料用到的那些、總量在 200 KB 以內。（#764）
   - 名稱牌：`llc_text.py` 之後（它把每個飾品的罪孽屬性寫進 `gift_effects.json` 的 `sin`），`uv run --group unpack python tools/gift_plates.py` 重產 `assets/resource/base/data/gift_plates/`（只讀玩家資料，約 10 秒，不用 bench 佇列；`game_data.py regen` 也會跑它）：`level7` 飾品說明面板 `NamePanel/img_namePlate` 的精靈圖乘上 `level1` `UIColorManager` 的罪孽色，墨色與對比記在 `plates.json`。面板的牌不只一種精靈圖、Image 的欄位或白色變了、`UIColorManager` 的顏色清單不在原位時工具直接報錯，要重讀那個類別；`tests/test_gift_plates.py` 檢查每個罪孽都有牌、名稱在牌上 4.5:1 以上、總量在 48 KB 以內，並對照 `tests/screens/` 的遊戲畫面確認顏色。（#786）
   - 星之恩惠圖示：`uv run python tools/live/queue.py run --resource bench --name grace_icons -- uv run --group unpack python tools/grace_icons.py` 重產 `assets/resource/base/data/grace_icons/<編號>.webp`（遊戲的 `StartBuffIcon_<id>`，依英文名稱對到 `graces.json` 的編號），和 `assets/resource/base/data/grace_card/` 的卡片零件（星光頁 prefab `[Script]StartBuffCardUIWithLevel_MD7` 與 `Prefab_MirrorDungeonStartBuffCardUIPanel` 用的精靈圖，從 APK 玩家資料依名稱找、對尺寸）；`game_data.py regen` 也會跑它。零件的名稱或尺寸對不上時工具直接報錯，表示客戶端改了圖集編號，要重讀這兩個 prefab；`tests/test_grace_icons.py` 檢查每個零件的尺寸和總量（400 KB 以內）。（#719、#726）
   - 罪人卡面：`uv run python tools/live/queue.py run --resource bench --name sinner_cards -- uv run --group unpack python tools/sinner_cards.py`（要 `bench` 號碼牌：bundle 索引沒有的版本資料夾要讀過）。預設人格是靜態資料 `personality` 裡 `unitKeywordList` 有 `BASE_APPEARANCE` 的那一個，罪人照 `EN_Characters` 的英文名稱對到設定的罪人名稱；卡面是人格清單用的 `Sprite/Unit/Info/Normal/<id>_normal_info.png`（537 × 827，和遊戲人格清單的卡面相同；`UnitCgThumbnail` 是 256 × 144 的橫幅、`Unit/CG` 是 1920 × 1080 的全身圖，都不是），縮成寬 240（卡面在格子的卡框開口裡最寬 143 px，150% 縮放下是 215 px）、WebP quality 80，`index.json` 是罪人名稱 → 檔名。同一次也寫出 `assets/resource/base/data/sinner_frame/` 的編隊卡零件（#732），從 APK 玩家資料依名稱找、對尺寸：卡框 `frame`（`GacksungLevelFrame_Rank1` 的同步 3 那一張，LCB 罪人是一星，人格清單也是畫這個藤蔓框）、在順序裡的光圈 `glow`（編隊卡的 `IsPartipating`，格子 prefab 把它畫在卡面和卡框上面、沒有遮罩；圖裡光圈內整片有一層 20% 的橘色罩，編隊畫面上的卡面卻幾乎看不出橘色，藏起它的是遊戲程式，IL2CPP 沒讀。工具把這層罩從透明度扣掉，只留光圈，`ring_only`，#756）、上場牌 `plate-deployed` 與替補牌 `plate-backup`（遊戲的 SELECTED／BACKUP 牌，工具把中間的英文字拿掉，GUI 自己寫上場、替補）。它們讀自編隊面板 `[UIPanel]PersonalityFormationUIPanel` 的格子 prefab `PersonalityFormationSlot_<罪人>` 和卡框表 `GacksungLevelFrame_Rank<星數>`；名稱或尺寸對不上時工具直接報錯，要重讀它們。找不到預設人格或精靈圖時工具直接報錯。`tests/test_sinner_cards.py` 檢查 12 位罪人都有、卡面與卡框零件的尺寸與總量（卡面 600 KB、零件 60 KB 以內），以及光圈中間沒有橘色罩。（#718、#732、#756）
   - 罪人圖示與飾品格底板：`uv run python tools/live/queue.py run --resource bench --name sin_icons -- uv run --group unpack python tools/sin_icons.py`，與同樣方式的 `tools/gift_slot.py`（`game_data.py regen` 也會跑它們）。Agent 與設定 GUI 都不讀這兩份輸出，讀者是 lc-helper（經資源包，ADR 0012、#752）。`sin_icons.py` 從玩家資料 `level1` 場景的 `UISpriteDataManager`（依 MonoScript 的類別名稱找；path id 每版會變，1.119.0 是 1906、1.121.1 是 1918）取 `totalAttributeSpriteList`，七個 `BattleUI_Choice 1_<顏色>` 精靈圖依 ATTRIBUTE_TYPE 0–6（CRIMSON 到 VIOLET）寫成 `sin_icons/<Wrath|Lust|Sloth|Gluttony|Gloom|Pride|Envy>.png`；`EN_AttributeText` 的罪人順序或精靈圖名稱的顏色對不上時工具直接報錯。`gift_slot.py` 從玩家資料的 prefab `EgoGiftIconPrefab` 找 `img_basePanel` 的 `DUISpriteSetter` 鍵，從 Legacy 主題的 `MirrorDungeon/EgoGift` 圖集切出底板 `EgoGift_bg1`，寫成 `gift_slot/plate.png`；prefab 的格子（350）、圖片（256，上移 8）與體系圖示（100，內縮 5）尺寸或位置改變時工具直接報錯（這些數字是工具的常數 `SLOT`，lc-helper 照它畫）。兩個工具只讀 `.local/unpack/`，不碰模擬器。`tests/test_sin_icons.py`、`tests/test_gift_slot.py` 檢查檔案、尺寸與總量（圖示 100 KB、底板 30 KB 以內）。（#752）
6. 重截約 20 個關鍵畫面加進測試，跑 `maa-tools test`；分數餘裕小於 0.05 的節點標出來檢查。（#13）
7. 截圖必須經 MaaFramework 控制器縮到短邊 720，遮掉 UID 與帳號名稱。（#13）

這一季 Mirror of Names and Spiders 在 2026-10-15 結束；主題包頁、事件頁、獎勵卡頁、地圖頁的實機截圖要等新一季開始再截。（#11、#12）主題包清單已依 1.117.0 客戶端資料更新（#89），1.119.0 的新包 1129 也已加入（#773）。

## 9. 預設飾品清單與圖示

**用途**：設定的飾品清單（[04-settings.md](04-settings.md)，#291）有一份唯讀的「預設」，使用者只能複製；設定 GUI 的飾品格要顯示每個飾品的圖示。（#291、#293）

**預設清單**：`resource/base/data/gift_lists.yaml` 的 `default_list`，欄位同設定檔 v14 `gift_lists[]` 的一項去掉 `id`、`name`（格式由 #292 寫進 04-settings.md）（`order`、`want`、`keep`、`gorder`、`fusion_condition`）。預設清單只放無體系飾品（2026-11-11 起加上月之記憶的 10 個材料，見下面的 `want`），其他由使用者自己設定（使用者 2026-10-30 決定：「預設清單應該只放 keywordless，其他由 user 設定」；無體系「先做成保留就好」；同一天又決定「把需合成的無體系改回想要」，再決定「照你的建議，預設的想要只加無體系」：加上主題包專屬飾品池裡、商店有賣的無體系飾品）。2026-10-23 到 10-30 它是原本的預設隊伍轉成的清單：想要 Burn 在商店買得到的 22 個與月之記憶。

- `order`：Gift Search 頁的分頁順序，Burn 第一、`Keywordless` 最後。
- `want`，58 個：先是 `gift_recipes.json` 裡無體系的合成品，月之記憶除外（3 個），再是主題包專屬飾品池裡商店有賣（`gift_recipes.json` 的 `shop.sells`，#626）的 55 個無體系飾品（1.118.1 多了 9302，1.119.0 多了 9292）。飾品池來自解包的 `mirrordungeon-theme-floor-*.json` 各主題包的 `specificEgoGiftPool`（1.121.1，所有包合起來 193 個，無體系 55 個，全都在商店的飾品池裡；其中 7 個 9208、9209、9246、9752、9754、9758、9797 是 `extra_gifts`，#626 以前當成商店不賣而留在 `keep`）。解包資料不在 repo 也不在 CI 上，所以 `tests/test_gift_lists.py` 直接列出這 55 個 id 核對，並對照 `gift_recipes.json` 的 `pack_gifts`（換季重產時一起更新，#417）確認它們都在某個包的飾品池裡。3 個合成品：9249 A Small, Lovely Violin、9764 Gift、9780 High-risk Operational Gear。商店會買它們缺、商店有賣的材料（9249：9706、9707、9431；9764：9762、9763；9780：9778、9779；三個都是主題包專屬，只在本局拉到它們的主題包時才買；Agent 中途重啟、主題包不知道時照樣買，使用者 2026-10-30 決定：寧願多花錢，也不要錯過。這些材料除了 9706（Tremor）都在 55 個想要裡，所以本來就照想要買；只有 9706 是為了合成品買的），材料湊齊就合成，標「保留」的材料也會用掉。月之記憶 9083（V 階）不想要，它的 10 個材料（7 個殘片 9105、9110、9116、9121、9126、9131、9136，3 個記憶 9142、9147、9152）標「保留」：商店不為它們購買或刷新，它們不會被賣掉，一般合成也不用（使用者 2026-11-11 決定，#626 的選項 C）。原因：這些材料自 #626 起都算商店可能賣（實機看過殘片以 400 Cost 上架），想要月之記憶就要買 5 個 IV 階材料，每個約 400 Cost；而它的配方要 5 個材料一起合，只有 Super Shop 能這樣合。除了這 10 個材料，Burn 和其他體系一樣是 `drop`。
- `keep`：共 77 個。其餘的無體系飾品 67 個：`gift_search.json` 的另外 36 個、月之殘影（9995）、29 個無體系 `extra_gifts`（1.119.0 多了 9294、9295，1.121.1 多了 9303–9307）、月之記憶 9083；再加月之記憶的 10 個材料（上面）。不賣，一般合成也不用（想要的合成品可以用）。月之殘影是 V 階，本來就永遠不當合成材料，所以保留；殘影 I–IV（9991–9994）是 `drop`，讓用預設清單的隊伍照舊把它們當合成材料（出售仍看隊伍的「可以出售殘影」）。（#292，使用者 2026-10-23 決定；2026-10-30 接受 115 → 116）
- 其餘是 `drop`。9706（Tremor）被想要的 9249 鎖住，合成品到手後解鎖。`gorder`：每個體系商店可能賣的飾品，IV、III、II、I 階，階內照 `gift_search.json`、再照 `gift_recipes.json` 的順序（#626）。`want`、`keep`、`gorder` 由 `tools/default_gift_list.py` 照上面的規則寫入。`fusion_condition`：`any`。

**圖示**：`resource/base/data/gift_icons/<id>.webp` 與 `index.json`（`{id: 檔名}`），由 `tools/gift_icons.py` 產生。涵蓋 `gift_search.json` 的 333 個、`gift_recipes.json` 的 61 個合成品、13 個材料與 74 個 `extra_gifts`、5 個殘影，共 486 個，GUI 清單全部列出（`extra_gifts` 只能保留或不要）。圖示取自遊戲的 EgoGiftIcon 精靈圖，保留透明，縮成 112 px（最長邊）、WebP quality 72；整批 1,631,694 位元組（1.121.1），平均約 3.4 KB。GUI 的飾品格把圖示畫成 52 CSS px，2 倍縮放的螢幕上是 104 px：原本的 56 px 在那裡放大後發糊，所以改成 112 px（#721）。`image/GiftSearch/`、`image/GiftRecipe/` 的綠底模板是 Agent 比對用，不動。`tests/test_gift_lists.py` 檢查預設清單的 id 與內容、圖示齊全與總量。（#293）

## 10. 資源包的更新

`assets/resource/base/` 的 `data/`、`image/`、`pipeline/` 是資源包（ADR 0012、#759）。已安裝的 bot 在 `TaskStart`（`agent/resource_update.py`）照 `manifest.json` 向 maalc-resource 更新：

- 本機 manifest 的 `sources` 是空的（`tools/install.py` 的開發安裝）就不更新；release zip 附的 manifest 帶 `resource_package.SOURCES`。
- 取遠端 manifest（`<來源>/main/manifest.json`）整個檢查最多 10 秒（`CHECK_SECONDS`）；下載有變動的檔另外最多 60 秒（`DOWNLOAD_SECONDS`，所有檔合計）。逾時或失敗就沿用手上的檔，記一行 log，任務照跑。
- 版本號是 UTC 的發佈日期（`2026.11.16`，同一天第二次 `.2`）：`tools/build_resource_package.py`（release zip）與 `tools/publish_resource.py`（發佈）都用 UTC 日，兩者的版本才比得起來。
- 程式只套用自己認得的格式版本（`FORMAT`，欄位結構，`tests/data_structure.json` 記錄）與模板版本（`TEMPLATE`）；空的 dict 或 list 在結構快照裡寫成 `?`，第一筆資料不算結構改變。
- manifest 記每個檔的 sha256，所以 `assets/resource/base/data/`、`pipeline/` 的文字檔在 `.gitattributes` 固定 LF，Windows 與 Linux 的 runner 算出同一個雜湊。
- 設定 GUI 在執行時從 `resource/base/data/` 讀遊戲資料與圖（`gui/src/api.ts`、`gui/src/gameData.ts`），不再在 build 時打包。
