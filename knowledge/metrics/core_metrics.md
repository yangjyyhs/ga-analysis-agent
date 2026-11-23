# 核心指標定義

## 使用者數 Users
定義：期間內不重複的 `user_pseudo_id` 數。
```sql
COUNT(DISTINCT user_pseudo_id)
```

## 新使用者 New Users
定義：期間內有 `first_visit` 事件的不重複使用者數。

## Session 數 Sessions
一個 session 由 `user_pseudo_id` + `ga_session_id` 共同識別，**不能只用 ga_session_id**（不同使用者可能重複）。
```sql
COUNT(DISTINCT CONCAT(
  user_pseudo_id, '-',
  CAST((SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING)
))
```

## 互動 Session Engaged Sessions
定義：`session_engaged` 參數為 '1' 的 session。
互動率（Engagement Rate）= 互動 session 數 / session 數。

## 轉換率 Conversion Rate（session 層級）
定義：有 `purchase` 事件的 session 數 / 總 session 數。
- 分子分母都用 session 識別方式計算，不要用事件數
- 結果應介於 0 到 1；欄位命名用 `conversion_rate`

## 購買數 Purchases 與營收 Revenue
- 購買數：`event_name = 'purchase'` 的事件數，或不重複的 `ecommerce.transaction_id` 數
- 營收：`SUM(ecommerce.purchase_revenue_in_usd)`，只在 purchase 事件上有值
- 去識別化資料中部分 transaction_id 是 `(not set)`，計算訂單數時要說明

## 漏斗步驟 Funnel Steps
電商標準漏斗（以「有做過該事件的使用者數」計算）：
1. `view_item` 瀏覽商品
2. `add_to_cart` 加入購物車
3. `begin_checkout` 開始結帳
4. `purchase` 購買
步驟轉換率 = 該步驟人數 / 上一步驟人數。
