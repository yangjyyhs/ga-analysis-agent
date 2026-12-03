# 指標 SQL

> 指標的定義和注意事項在 `metrics.md`，這份只放 SQL。
> 每個指標都是「共通 SQL」+ 下面對應的那一段。日期的寫法：`{開始}`、`{結束}` 是 `YYYYMMDD`；其他日期是 `YYYY-MM-DD`。

## 共通 SQL

只選需要的欄位，不要用 `SELECT *`（掃描量會變大）。

```sql
WITH events AS (
  SELECT
    user_pseudo_id,
    event_name,
    event_timestamp,
    PARSE_DATE('%Y%m%d', event_date) AS event_date,
    ecommerce.transaction_id AS transaction_id,
    ecommerce.purchase_revenue AS revenue
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '{開始}' AND '{結束}'
),
orders AS (  -- 有效訂單：一列一張訂單
  SELECT
    IF(transaction_id IS NULL OR transaction_id = '(not set)',
       CONCAT('no_id:', user_pseudo_id, ':', CAST(event_timestamp AS STRING)),
       transaction_id) AS order_key,
    MIN(user_pseudo_id) AS user_pseudo_id,
    MIN(event_date) AS order_date,
    MAX(revenue) AS revenue
  FROM events
  WHERE event_name = 'purchase'
    AND ((transaction_id IS NOT NULL AND transaction_id != '(not set)') OR revenue IS NOT NULL)
  GROUP BY order_key
)
```

## 基礎指標、購買率

`{開始}`、`{結束}` = 使用者問的期間。

```sql
SELECT
  (SELECT COUNT(DISTINCT user_pseudo_id) FROM events) AS users,
  (SELECT COUNT(DISTINCT user_pseudo_id) FROM events WHERE event_name = 'first_visit') AS new_users,
  (SELECT COUNT(DISTINCT user_pseudo_id) FROM orders) AS buyers,
  (SELECT COUNT(*) FROM orders) AS orders,
  (SELECT SUM(revenue) FROM orders) AS revenue,
  (SELECT SAFE_DIVIDE(SUM(revenue), COUNT(*)) FROM orders) AS aov,
  SAFE_DIVIDE(
    (SELECT COUNT(DISTINCT user_pseudo_id) FROM orders),
    (SELECT COUNT(DISTINCT user_pseudo_id) FROM events)) AS purchase_rate
```

## 首購率（30 天觀察窗）

`{開始}`、`{結束}` 一律用 `20201101`、`20210131`：觀察窗會超出期間，而且要從頭找「第一次」。
`{期間開始}`、`{期間結束}` = 使用者問的期間。

```sql
, first_visits AS (
  SELECT user_pseudo_id, MIN(event_date) AS first_visit_date
  FROM events WHERE event_name = 'first_visit' GROUP BY user_pseudo_id
)
, first_orders AS (
  SELECT user_pseudo_id, MIN(order_date) AS first_order_date
  FROM orders GROUP BY user_pseudo_id
)
, cohort AS (  -- 期間內的新使用者，而且資料夠 30 天
  SELECT user_pseudo_id, first_visit_date FROM first_visits
  WHERE first_visit_date BETWEEN DATE '{期間開始}' AND DATE '{期間結束}'
    AND DATE_ADD(first_visit_date, INTERVAL 29 DAY) <= DATE '2021-01-31'
)
SELECT
  COUNT(*) AS new_users,
  COUNTIF(f.first_order_date BETWEEN c.first_visit_date
          AND DATE_ADD(c.first_visit_date, INTERVAL 29 DAY)) AS converted_30d,
  SAFE_DIVIDE(
    COUNTIF(f.first_order_date BETWEEN c.first_visit_date
            AND DATE_ADD(c.first_visit_date, INTERVAL 29 DAY)),
    COUNT(*)) AS first_purchase_rate_30d
FROM cohort c LEFT JOIN first_orders f USING (user_pseudo_id)
```

## 回購率（30 天觀察窗）

日期的寫法跟首購率一樣。

```sql
, first_orders AS (
  SELECT user_pseudo_id, MIN(order_date) AS first_order_date
  FROM orders GROUP BY user_pseudo_id
)
, cohort AS (  -- 第一張訂單在期間內，而且資料夠 30 天
  SELECT user_pseudo_id, first_order_date FROM first_orders
  WHERE first_order_date BETWEEN DATE '{期間開始}' AND DATE '{期間結束}'
    AND DATE_ADD(first_order_date, INTERVAL 29 DAY) <= DATE '2021-01-31'
)
, orders_30d AS (
  SELECT c.user_pseudo_id, COUNT(*) AS n_orders
  FROM cohort c JOIN orders o
    ON o.user_pseudo_id = c.user_pseudo_id
   AND o.order_date BETWEEN c.first_order_date AND DATE_ADD(c.first_order_date, INTERVAL 29 DAY)
  GROUP BY c.user_pseudo_id
)
SELECT
  COUNT(*) AS buyers,
  COUNTIF(n_orders >= 2) AS repeat_buyers_30d,
  SAFE_DIVIDE(COUNTIF(n_orders >= 2), COUNT(*)) AS repeat_rate_30d
FROM orders_30d
```

## 漏斗各步轉換率

`{開始}`、`{結束}` = 使用者問的期間。期間碰到 `add_to_cart` 缺口時，刪掉 `step 2` 那一行。

```sql
, steps AS (
  SELECT 1 AS step, 'view_item' AS name, COUNT(DISTINCT user_pseudo_id) AS users FROM events WHERE event_name = 'view_item'
  UNION ALL SELECT 2, 'add_to_cart', COUNT(DISTINCT user_pseudo_id) FROM events WHERE event_name = 'add_to_cart'
  UNION ALL SELECT 3, 'begin_checkout', COUNT(DISTINCT user_pseudo_id) FROM events WHERE event_name = 'begin_checkout'
  UNION ALL SELECT 4, 'add_shipping_info', COUNT(DISTINCT user_pseudo_id) FROM events WHERE event_name = 'add_shipping_info'
  UNION ALL SELECT 5, 'add_payment_info', COUNT(DISTINCT user_pseudo_id) FROM events WHERE event_name = 'add_payment_info'
  UNION ALL SELECT 6, 'purchase', COUNT(DISTINCT user_pseudo_id) FROM orders
)
SELECT step, name, users,
  SAFE_DIVIDE(users, LAG(users) OVER (ORDER BY step)) AS step_rate,
  SAFE_DIVIDE(users, FIRST_VALUE(users) OVER (ORDER BY step)) AS overall_rate
FROM steps ORDER BY step
```

## RFM

`{開始}`、`{結束}` = 使用者問的期間；`{基準日}` = 期間的最後一天。

```sql
SELECT
  user_pseudo_id,
  DATE_DIFF(DATE '{基準日}', MAX(order_date), DAY) AS recency_days,
  COUNT(*) AS frequency,
  SUM(revenue) AS monetary
FROM orders
GROUP BY user_pseudo_id
```

## 訂單號遺失率

`{開始}`、`{結束}` = 使用者問的期間。

```sql
SELECT SAFE_DIVIDE(
  COUNTIF(transaction_id IS NULL OR transaction_id = '(not set)'),
  COUNT(*)) AS missing_order_id_rate
FROM events
WHERE event_name = 'purchase'
```
