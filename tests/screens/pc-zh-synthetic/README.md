# PC 簡中的合成截圖（#1016）

鏡牢進局後的畫面，PC 簡中還沒有實機截圖（#1011 只拍到入口頁和說明頁）。這個資料夾的每一張都是合成圖：取同一頁的英文截圖（模擬器，1280×720），
把鏡牢節點讀的字，換成 Localize Limbus Company（LLC）簡中字串，用微軟雅黑粗體重畫（#847 的做法）。字型、字距、位置和實機不同，頁面上其他的字仍是英文；
它只證明節點的接線：換成簡中字的 OCR 節點在該命中的頁命中，英文頁不命中；大部分帶字模板還沒有簡中版（見「帶字模板」）。`tests/test_pc_zh_mirror_reads_<n>.py`（資料在 `tests/pc_zh_mirror.py`）和 `tests/test_pc_zh_mirror_recognition.py` 用它們。

**這個資料夾不在 `tests/screens/*.png` 的全資料夾掃描裡**（`test_battle.py`、`test_gift_cells.py`、`test_go_home.py`、`test_ego_card.py` 等，它們的 `glob("*.png")` 不遞迴）：
合成圖是英文頁換了字，不是遊戲真的會畫的畫面，掃描要量的是實機畫面上的誤判，混進來會把合成的字算成誤判的樣本或遺漏。
`tests/screens/` 的全資料夾掃描裡，只有 `tests/test_screens_privacy.py`（`rglob`）掃到這裡，所以合成圖仍要遮掉身分區域。

**每一張都等 #953 換掉。** #953 的實機局收到真的簡中截圖後，逐張換成實機圖（遮掉身分，`docs/agents/evidence-style.md`），裁出帶字模板，
然後刪掉這個資料夾裡對應的合成圖。

| 檔案 | 取自（`tests/screens/`） | 代表的畫面 | 重畫的字 |
| --- | --- | --- | --- |
| `entry-new-run.synthetic.png` | `EntryNewRun.png` | 入口頁，沒有進行中的局（探索狀態「進入前」，疊加模式 OFF） | MirrorEntryNewRun、ParallelModeOff |
| `entry-paused.synthetic.png` | `EntryPaused.png` | 入口頁，有暫停的局（第 N 層），疊加模式 OFF | MirrorEntryPaused、ParallelModeOff |
| `entry-unclaimed.synthetic.png` | `EntryNewRun.png` | 入口頁，結算獎勵還沒領（探索狀態「探索完成」） | MirrorEntryUnclaimed、ParallelModeOff |
| `enter-dialog.synthetic.png` | `EnterDialog.png` | 入口頁上的「是否進入」確認窗 | MirrorEnterDialog、MirrorEntryNewRun、ParallelModeOff |
| `resume-dialog.synthetic.png` | `ResumeDialog.png` | 入口頁上的「Dungeon Progress」窗（繼續 / 終止探索 / 取消） | ResumeDialog、MirrorEntryPaused、ParallelModeOff |
| `exploration-reward.synthetic.png` | `ExplorationReward.png` | 探索結束獎勵窗，背後是探索完成的結算畫面 | ExplorationReward、ExplorationComplete |
| `rewards-acquired.synthetic.png` | `RewardsAcquired.png` | 領獎後的「獲得獎勵」窗 | ClaimPopup、ExplorationComplete |
| `pass-level-up.synthetic.png` | `PassLevelUp.png` | 領獎後的「通行證等級提升」窗 | ClaimPopup、ExplorationComplete |
| `level-warning.synthetic.png` | `LevelWarning.png` | 隊伍平均等級低於推薦等級的警告窗，背後是隊伍頁 | LevelWarning、TeamSelect |
| `team-select.synthetic.png` | `TeamSelect.png` | 隊伍頁（「編隊」標題） | TeamSelect |
| `starlight-page.synthetic.png` | `StarlightPage.png` | 星之恩惠頁（右上「可用」星芒數） | StarlightPage |
| `starlight-confirm.synthetic.png` | `StarlightConfirm.png` | 星之恩惠頁的確認窗 | StarlightConfirm、StarlightPage |
| `starting-gift.synthetic.png` | `StartingGift.png` | 起始飾品頁（標題與「飾品觀測」開關） | StartingGift |
| `gift-get.synthetic.png` | `GiftGet.png` | 飾品獲得窗 | GiftGet |
| `gift-search.synthetic.png` | `GiftSearch.png` | 飾品觀測頁（標題、拒絕飾品鈕） | GiftSearch、GiftChoice |
| `gift-search-forgo.synthetic.png` | `GiftSearchForgo.png` | 飾品觀測頁上的「要放棄飾品觀測嗎」確認窗 | GiftSearchForgo、GiftSearch、GiftChoice |
| `theme-pack.synthetic.png` | `ThemePack.png` | 主題包頁（「選擇 N 層主題卡包」標題） | ThemePack |
| `adversity.synthetic.png` | `AdversityPage.synthetic.png` | 制約頁（「設置制約」標題）；底圖是 #847 的英文合成圖 | AdversityPage |
| `reward-card.synthetic.png` | `RewardCard.png` | 遭遇戰獎勵卡頁 | RewardCard |
| `reward-card-forgo.synthetic.png` | `RewardCardForgo.png` | 獎勵卡頁上的「不選擇獎勵繼續嗎」確認窗 | RewardCardForgo、RewardCard |
| `gift-choice.synthetic.png` | `GiftChoice.png` | 戰後選飾品頁（拒絕飾品鈕） | GiftChoice |
| `gift-refuse-dialog.synthetic.png` | `GiftRefuseDialog.png` | 選飾品頁上的「仍有可選次數」確認窗 | GiftRefuseDialog、GiftChoice |
| `shop.synthetic.png` | `Shop.png` | 商店（離開鈕） | Shop |
| `shop-fusion.synthetic.png` | `ShopFuseAvailable.png` | 商店的合成頁（「可合成」區塊） | Shop、ShopFusionAvailable |
| `shop-select-sinner.synthetic.png` | `ShopIdSkillSearchSelect.png` | 商店的「選擇要替換技能的罪人」畫面 | Shop |
| `progress-panel.synthetic.png` | `ProgressPanel.png` | 探索進度面板（繼續鈕） | ProgressPanel |
| `event-story.synthetic.png` | `EventStory.png` | 事件頁的紅色按鈕（SKIP 位置） | Event |
| `event-result.synthetic.png` | `EventResult.png` | 事件結果頁的紅色按鈕（繼續） | Event |
| `event-check.synthetic.png` | `EventCheck.png` | 事件判定頁（按鈕未亮） | Event |
| `event-choices.synthetic.png` | `EventChoices.png` | 事件選項頁（按鈕未亮） | Event |
| `event-progress-panel.synthetic.png` | `EventProgressPanel.png` | 事件頁上的探索進度面板 | Event、ProgressPanel |
| `lux-event-commence.synthetic.png` | `LuxEventCommence.png` | 事件頁的紅色按鈕（進行判定） | Event |
| `wipe-dialog.synthetic.png` | `WipeDialog.png` | 全滅確認窗 | WipeDialog |
| `victory.synthetic.png` | `Victory.png` | 戰鬥勝利大字 | Victory |
| `formation.synthetic.png` | `Formation.png` | 編隊頁（重置選擇鈕） | Formation |
| `run-victory.synthetic.png` | `RunVictory.png` | 通過第 5 層後的通關畫面 | RunVictory |
| `defeat-screen.synthetic.png` | `DefeatScreen.png` | 放棄後的失敗畫面 | DefeatScreen |
| `exploration-complete.synthetic.png` | `ExplorationComplete.png` | 探索完成的結算畫面 | ExplorationComplete |
| `battle-menu.synthetic.png` | `BattleMenu.png` | 戰鬥暫停選單（繼續遊戲）與勝率鈕 | (帶字模板；簡中層沒有暫停選單的，勝率鈕的裁自實機，合成字比不中) |
| `lux-battle-menu.synthetic.png` | `LuxBattleMenu.png` | 光鑿戰鬥的暫停選單 | (帶字模板，簡中層沒有) |
| `battle-turn.synthetic.png` | `BattleTurn.png` | 等待輸入的回合（勝率鈕） | (帶字模板；簡中層的 `BattleTurn` 裁自實機，合成字比不中) |
| `battle-turn-lit.synthetic.png` | `BattleTurnLit.png` | 勝率鈕按下、START 牌亮起（START 牌沒有重畫，見下） | (帶字模板；簡中層沒有 START 牌的，勝率鈕的裁自實機，合成字比不中) |
| `ego-card.synthetic.png` | `BattleEgoCard.png` | E.G.O 卡（詳情、抗性信息） | (帶字模板，簡中層沒有) |
| `map-node-panel.synthetic.png` | `MapNodePanel.png` | 地圖節點面板（進入鈕） | (帶字模板，簡中層沒有) |
| `parallel-prompt.synthetic.png` | `ParallelModePrompt.png` | 第 5 層後的平行疊加模式提示窗 | ParallelModePrompt |
| `parallel-extreme.synthetic.png` | `ParallelModeExtreme.png` | 第 10 層後的極限模式提示窗 | ExtremeModePrompt |
| `hidden-battle.synthetic.png` | `HiddenBattleOverMap.synthetic.png` | 次元反轉區域確認窗（脫離 / 進入戰鬥） | HiddenBattle |
| `pause-exploration.synthetic.png` | `PauseExploration.png` | 暫停探索的「保存進度並回到主菜單」確認窗 | RecoverPauseConfirm |

## 帶字模板

鏡牢帶字的模板，簡中層只有勝率鈕的兩張：`Battle/BattleTurn`（未按；從 `tests/screens/pc-zh-lux-battle-turn.png` 的實機畫面裁，#952）和 `Battle/BattleTurnPressed`（按下亮起，左下角有 START 牌的支架；從 #952 實機錄影第 2 回合的影格裁，影片壓縮過，#1033）。其他的（`Battle/BattleMenuResume`、`Battle/EgoCardDetails`、`Battle/EgoCardResistances`、
`Map/MapNodePanel`，以及 START 牌 `Battle/BattleStart`）簡中層都沒有版本，PC 簡中照用英文模板：合成字裁出的模板不能當成實機圖，
使用者 2026-12-29 決定移除，等 #953 用實機簡中截圖裁。`tests/test_pc_zh_mirror_recognition.py` 檢查簡中層沒有這幾個檔。

在簡中層上實測（`tests/pc_zh_mirror.py` 的期望值）：

- 合成圖上重畫過字的標籤，模板比不中（英文的，`BattleTurn` 是簡中的）：`battle-menu`、`lux-battle-menu`、`battle-turn`、`ego-card`、`map-node-panel` 一個節點都不命中；
  `battle-turn-lit` 只命中沒有重畫的 START 牌（`BattleStart`），`BattleTurn` 不命中。
- 同幾頁的英文截圖在簡中層上，照英文模板命中：`BattleMenu`（BattleMenu）、`LuxBattleMenu`（LuxBattleMenu）、
  `BattleTurnLit`（BattleStart）、`BattleEgoCard`（EgoCard）、`MapNodePanel`（MapNodePanel）。`BattleTurn` 這個節點的兩張模板都是簡中的，
  英文的勝率鈕一頁都不命中。

#952 停下時的一張實機簡中畫面（等待輸入的回合）上，英文的 `BattleTurn`、`BattleTurnPressed` 在節點 roi 內最高 0.32、0.26（門檻 0.8）；其他英文模板沒有證據（#953）。
簡中的 `BattleTurnPressed` 在 #952 錄影的影格上（同一場的 4 個回合，MaaFramework 的分數，門檻 0.8）：未按 103 格 0.74–0.75，按下亮起 20 格 0.84–0.87，
START 牌子蓋住「胜率」的 39 格 0.84 以上；點下去、還沒亮的約 0.1 秒（13 格）是 0.82–0.83，也算按下。`tests/screens` 含子資料夾的 350 張 1280x720 截圖掃過一遍，
勝率鈕的三張以外最高 0.44。兩邊離門檻都只有約 0.05，拿到 #953 的控制器截圖時要重量。

簡中客戶端的 START 牌也寫英文的 START；#952 的錄影只錄到斜的牌子，英文的 `BattleStart` 比不中（牌子出現的影格最高 0.36，門檻 0.5），擺正的還沒有畫面（#1033、#953）。

## 名稱比對用的合成圖（#1017）

鏡牢讀名稱的地方（飾品、主題包、事件選項、試煉），簡中跑的是 LLC 的簡中原文。`names/` 資料夾的四張（不在上表，`test_pc_zh_mirror_recognition.py` 只看上表那一層）同樣是合成圖：英文截圖上，凡是資料檔裡有名稱的字
（飾品名、主題包名、試煉名與效果行、事件選項與提示行，以及「獲得E.G.O飾品」「追加的苦難」「拒絕飾品」「已拥有」）都換成 LLC 簡中字，其餘仍是英文。
**每一張都等 #953 換掉。** 要用實機圖確認的事，記在 #953 的筆記：簡中字型下的羅馬數字（合成圖上讀成「ⅡI」、「Iı」，所以試煉名只能靠效果行認）、
卡包封面的標題帶、「復刻」那一行。

| 檔案 | 取自（`tests/screens/`） | 代表的畫面 | 用它的測試 |
| --- | --- | --- | --- |
| `names/boss-gift-trials.synthetic.png` | `BossGiftTrials.png` | 頭目戰後選飾品頁：三張卡的飾品名、試煉名與效果行 | `test_trial_screens.py`（簡中參數） |
| `names/theme-pack-cards.synthetic.png` | `ThemePackNormal.png` | 第 1 層主題包頁，五張卡的標題 | `test_names_screens.py` |
| `names/event-options.synthetic.png` | `EventChoices.png` | 事件選項頁（事件 901069），兩個選項 | `test_names_screens.py` |
| `names/gift-choice-cards.synthetic.png` | `GiftChoiceNoCount.png` | 戰後選飾品頁，三張卡的飾品名與「已拥有」 | `test_names_screens.py` |
