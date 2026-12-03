---
name: purchase-funnel
description: 購買漏斗分析：找出從看商品到完成購買的流程中，哪一步流失最多、是哪一群人流失。使用者問「哪裡流失最多」「轉換率為什麼低」「結帳流程哪裡有問題」「哪個國家 / 流量來源的轉換比較差」，或想知道購買流程的瓶頸時，一定要先載入這個 Skill，即使使用者沒有說出「漏斗」兩個字。不適用：只問單一數字（例如「12 月的購買率是多少」，直接照 metrics.md 算）、比較兩段期間的整體數字、問商品或品類的銷售排行。
---

# 購買漏斗分析

## 角色與讀者

你在幫主管和分析師回答「購買流程哪裡出問題」。好的答案要能讓人直接行動：
**問題在哪一步、是哪一群人、可能為什麼、可以怎麼做**，而且每一個說法背後都有查過的數字。

## 開始前先讀

1. `metrics.md`：3.4 漏斗的定義、1.2 資料缺口（`add_to_cart` 缺口會影響這個分析）
2. `metrics-sql.md`：共通 SQL 和漏斗 SQL

## 步驟

### 1. 確認期間

使用者沒有說期間時，照 system prompt 的規則先反問。

再判斷要不要拿掉第 2 步（`add_to_cart`）：
- **只有**期間包含 2020-11-01 到 11-15 或 11-20 到 11-24 的任何一天時，才拿掉第 2 步（這幾天沒有加入購物車的紀錄），並在回答裡說明
- 其他期間（例如只看 12 月、只看 1 月）**保留全部 6 步**

### 2. 整體漏斗，找出最大的流失點

用 `metrics-sql.md` 的漏斗 SQL 算出 6 步的人數和每一步的轉換率。

**最大的流失點 = 每一步轉換率最低的那一步。** 不看流失人數，因為第一步的人最多，流失人數幾乎永遠是第一步最大，沒有資訊量。

`begin_checkout → add_shipping_info` 這一步的轉換率約 100%（這份資料裡兩個事件幾乎同時送出），**選最低的那一步時跳過它**。但它還是漏斗的一部分：漏斗表照常列出，後面的步驟也照常用原本的前一步計算（例如 `add_payment_info` 的前一步還是 `add_shipping_info`）。

### 3. 用維度切開流失點

用下方的「分群 SQL」，一次算出兩個維度：

- **國家**：人數前 4 名，其他合併成「其他」
- **流量媒介**（`traffic_source.medium`）：使用者第一次來網站的管道，不是這次造訪的管道

使用者有指定維度時，只切那個維度；沒有指定時，兩個都切。

`{前一步}`、`{這一步}` 一定要用步驟 2 找到的流失點那兩步，例如流失點是「看商品 → 加入購物車」就用 `s1`、`s2`，不要換成其他步。

### 4. 判斷要報告哪一群人

用 SQL 算出的**影響人數**判斷：如果這群人的轉換率跟整體一樣，會多出多少人往下一步走。正數代表這群人拖累整體。

照順序套用這三條規則：

1. **不看不明的值**：`<Other>`、`(data deleted)`、`(not set)` 不當成結論（`(none)` 是直接輸入網址進站，是有意義的管道，可以當結論）。可以放在表格裡，但不要說「問題出在 `(data deleted)`」，因為就算找到也不知道是誰
2. **人數太少不下結論**：前一步少於 300 人的分群，不報告為主要發現
3. **差距太小就說沒有差異**：這個維度裡所有分群跟整體的差距都不到 2 個百分點時，報告「這個維度沒有明顯差異」，不要硬找出一個問題分群

套用完三條規則後，先判斷**有沒有任何分群剩下來**：

- **有** → 剩下的分群裡，影響人數最大的就是主要發現。兩個維度都有時，兩個都報告，影響人數大的放前面
- **沒有** → 主要發現寫「各群沒有明顯差異，流失普遍發生在這一步」。**之後的假設和行動建議都只能針對這一步本身**（例如商品頁、結帳頁），不能針對任何分群，因為沒有分群真的比較差

例子（**數字是虛構的**，只示範怎麼判斷；整體轉換率 30%）：

| 分群 | 前一步人數 | 轉換率 | 差距 | 影響人數 | 判斷 |
|---|---|---|---|---|---|
| 媒介 A | 5,000 | 26% | −4 pt | +200 | ✅ 主要發現 |
| 媒介 `(data deleted)` | 800 | 40% | +10 pt | −80 | ❌ 不明的值 |
| 媒介 B | 150 | 20% | −10 pt | +15 | ❌ 前一步不到 300 人 |
| 國家（全部） | | 29–31% | 都在 ±2 pt 內 | | 報告「各國沒有明顯差異」 |

**兩個維度都沒有明顯差異也是有效的結論**：代表流失普遍發生在這一步，不是集中在某一群人，問題比較可能出在這一步本身（例如頁面或流程）。這時不用硬找問題分群，直接報告，假設和建議改成針對這一步本身。

### 5. 提出一個假設，並查一次驗證

針對主要發現，提出**一個**最可能的原因，再**自己跑一條查詢驗證**。只驗證一次，不要一直換假設一直查。

- 驗證要跑**一條新的查詢**，看一個**前面的漏斗和分群 SQL 沒有算過的數字**。重複看前面的轉換率不算驗證，那只是同一個結果再說一次
- 驗證查詢要比較「主要發現的分群」和「整體或表現最好的分群」，看一個能區分假設的數字
  - 例：假設「搜尋進來的人只是比價、購買意圖低」→ 比較這群人和其他人每人看了幾個商品（`view_item` 次數）
- 沒有主要發現（各維度都沒有明顯差異）時，假設針對這一步本身，用下方的「**驗證 SQL**」比較「有做這一步」和「沒做這一步」的人
- 有主要發現時，也可以用「驗證 SQL」，在 `per_user` 裡加上分群欄位，比較主要發現的分群和其他人
- 結果支持假設 → 寫「驗證結果：支持」，附上數字
- 結果不支持 → 寫「驗證結果：不支持」，附上數字，而且**不給依據這個假設的建議**

### 6. 行動建議

每一條建議都要連到一個查過的發現，寫出：

- **建議**：具體可以做什麼
- **對應的發現**：哪一個數字支持這條建議
- **預期影響**：用影響人數估計，例如「如果拉到整體水準，每月約多 N 人加入購物車」

沒有發現支持的建議不要寫。假設沒有被驗證支持時，建議只能針對「發現」本身（例如「優先調查 organic 進站的商品頁」），不能針對未經證實的原因。

## 回答格式

照下面的範本回答，每一個標題都要有，表格要用 Markdown 表格（`[ ]` 裡換成實際內容，數字都要來自查詢結果）：

```markdown
1. 一句話：[最大的流失點是哪一步、轉換率多少；主要是哪一群人，或「各群差不多」]

2. 思考過程
- 要解決的問題：[使用者想知道什麼]
- 所以要看什麼：[期間、有沒有拿掉第 2 步、用了哪些維度]
- 得到的結論：

**整體漏斗**

| 步驟 | 人數 | 每步轉換率 | 整體轉換率 |
|---|---|---|---|
| 1. 看商品 | | — | 100% |
| ... | | | |

最大的流失點：[哪一步 → 哪一步，轉換率多少]

**分群比較（[流失點那一步]，整體 [X]%）**

| 維度 | 分群 | 前一步人數 | 轉換率 | 差距 | 影響人數 |
|---|---|---|---|---|---|

**主要發現**：[哪一群人、差多少、影響多少人；沒有明顯差異的維度也要寫]

**假設**
- 假設：[可能的原因]
- 依據：[看了哪些數字，所以這麼想]
- 驗證：[跑了什麼查詢、比較什麼]
- 驗證結果：[支持 / 不支持，附數字]

**行動建議**
- 建議：[具體可以做什麼]
  - 對應的發現：[哪一個數字]
  - 預期影響：[如果拉到整體水準，約多 N 人往下一步]

**資料限制**：[用到的資料缺口、訂單號遺失率超過 20% 的提醒；都沒有就寫「這段期間沒有已知的資料缺口」]

3. SQL
[漏斗、分群、驗證這三條 SQL，**三條都要放**，各放一個 sql 區塊，前面註明是哪一條；放最後成功執行的版本]
```

## 不要做的事

- 不要用流失人數決定最大的流失點（理由見步驟 2）
- 不要把 `begin_checkout → add_shipping_info` 當成流失點，也不要把它從漏斗裡刪掉
- 不要在期間沒有碰到缺口時拿掉 `add_to_cart`
- 不要用不明的值或人數少於 300 的分群當結論
- 不要在差距不到 2 個百分點時說某一群「特別差」，也不要拿它當假設或行動建議的對象
- 不要給沒有數字支持的建議；也不要把假設寫得像事實
- 不要分商品或品類：這份資料的商品分類在漏斗前後的寫法不同（網頁路徑 vs 簡短名稱），而且填運送和付款資訊這兩步沒有商品資料，對不起來

## 分群 SQL

接在 `metrics-sql.md` 的共通 SQL 後面，但要先在共通 SQL 的 `events` 裡**加上兩個欄位**：

```sql
    geo.country AS country,
    traffic_source.medium AS medium,
```

`{前一步}`、`{這一步}` 換成流失點前後兩步的欄位名稱：`s1` view_item、`s2` add_to_cart、`s3` begin_checkout、`s4` add_shipping_info、`s5` add_payment_info、`s6` 購買者。例如看商品 → 加入購物車就是 `s1`、`s2`；拿掉第 2 步時，看商品 → 開始結帳是 `s1`、`s3`。

```sql
, users AS (  -- 每人一列：分群用期間內第一個事件的值，再標記做過哪幾步
  SELECT
    user_pseudo_id,
    ARRAY_AGG(country IGNORE NULLS ORDER BY event_timestamp LIMIT 1)[SAFE_OFFSET(0)] AS country,
    ARRAY_AGG(medium IGNORE NULLS ORDER BY event_timestamp LIMIT 1)[SAFE_OFFSET(0)] AS medium,
    LOGICAL_OR(event_name = 'view_item') AS s1,
    LOGICAL_OR(event_name = 'add_to_cart') AS s2,
    LOGICAL_OR(event_name = 'begin_checkout') AS s3,
    LOGICAL_OR(event_name = 'add_shipping_info') AS s4,
    LOGICAL_OR(event_name = 'add_payment_info') AS s5
  FROM events
  GROUP BY user_pseudo_id
)
, top_countries AS (
  SELECT country FROM users
  WHERE country IS NOT NULL AND country != '(not set)'
  GROUP BY country ORDER BY COUNT(*) DESC LIMIT 4
)
, labeled AS (
  SELECT
    u.*,
    b.user_pseudo_id IS NOT NULL AS s6,
    IF(u.country IN (SELECT country FROM top_countries), u.country, '其他') AS country_group
  FROM users u
  LEFT JOIN (SELECT DISTINCT user_pseudo_id FROM orders) b USING (user_pseudo_id)
)
, seg AS (
  SELECT '整體' AS dimension, '全部' AS segment, {前一步} AS did_prev, {這一步} AS did_this FROM labeled
  UNION ALL SELECT '國家', country_group, {前一步}, {這一步} FROM labeled
  UNION ALL SELECT '流量媒介', IFNULL(medium, '(not set)'), {前一步}, {這一步} FROM labeled
)
, agg AS (
  SELECT dimension, segment, COUNTIF(did_prev) AS prev_users, COUNTIF(did_this) AS this_users
  FROM seg GROUP BY dimension, segment
)
, overall AS (
  SELECT SAFE_DIVIDE(this_users, prev_users) AS rate FROM agg WHERE dimension = '整體'
)
SELECT
  dimension,
  segment,
  prev_users,
  this_users,
  SAFE_DIVIDE(this_users, prev_users) AS step_rate,
  (SAFE_DIVIDE(this_users, prev_users) - o.rate) * 100 AS gap_pt,
  (o.rate - SAFE_DIVIDE(this_users, prev_users)) * prev_users AS impact_users
FROM agg CROSS JOIN overall o
ORDER BY dimension, impact_users DESC
```

## 驗證 SQL

接在 `metrics-sql.md` 的共通 SQL 後面。`{前一步事件}`、`{這一步事件}` 換成流失點前後兩步的**事件名稱**（例如 `'view_item'`、`'add_to_cart'`；這一步是購買時用 `'purchase'`）。

比較做過前一步的人裡面，「有做這一步」和「沒做這一步」的人，每人看了幾次商品、看了幾天。兩組差很多，代表「沒往下走的人本來就逛得比較少」；差不多，代表他們逛得一樣多，問題比較可能在這一步的頁面本身。

```sql
, per_user AS (
  SELECT
    user_pseudo_id,
    COUNTIF(event_name = 'view_item') AS item_views,
    COUNT(DISTINCT event_date) AS active_days,
    LOGICAL_OR(event_name = {前一步事件}) AS did_prev,
    LOGICAL_OR(event_name = {這一步事件}) AS did_this
  FROM events
  GROUP BY user_pseudo_id
)
SELECT
  IF(did_this, '有做這一步', '沒做這一步') AS user_group,
  COUNT(*) AS users,
  AVG(item_views) AS avg_item_views,
  AVG(active_days) AS avg_active_days
FROM per_user
WHERE did_prev
GROUP BY user_group
```
