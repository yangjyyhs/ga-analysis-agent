# 範例 SQL

## 範例：某段期間各裝置類型的 session 數
問題：2021 年 1 月，各裝置類型的 session 數是多少？
```sql
SELECT
  device.category AS device_category,
  COUNT(DISTINCT CONCAT(
    user_pseudo_id, '-',
    CAST((SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING)
  )) AS sessions
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
WHERE _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'
GROUP BY device_category
ORDER BY sessions DESC
```

## 範例：各流量來源的 session 轉換率
問題：2020 年 12 月，各流量來源（source / medium）的轉換率？
```sql
WITH sessions AS (
  SELECT
    CONCAT(traffic_source.source, ' / ', traffic_source.medium) AS source_medium,
    CONCAT(
      user_pseudo_id, '-',
      CAST((SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS STRING)
    ) AS session_key,
    MAX(IF(event_name = 'purchase', 1, 0)) AS converted
  FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
  WHERE _TABLE_SUFFIX BETWEEN '20201201' AND '20201231'
  GROUP BY source_medium, session_key
)
SELECT
  source_medium,
  COUNT(*) AS sessions,
  SUM(converted) AS converted_sessions,
  SAFE_DIVIDE(SUM(converted), COUNT(*)) AS conversion_rate
FROM sessions
GROUP BY source_medium
HAVING sessions >= 100
ORDER BY sessions DESC
```

## 範例：電商漏斗
問題：2021 年 1 月的購買漏斗，每一步有多少使用者？
```sql
SELECT
  COUNT(DISTINCT IF(event_name = 'view_item', user_pseudo_id, NULL)) AS view_item_users,
  COUNT(DISTINCT IF(event_name = 'add_to_cart', user_pseudo_id, NULL)) AS add_to_cart_users,
  COUNT(DISTINCT IF(event_name = 'begin_checkout', user_pseudo_id, NULL)) AS begin_checkout_users,
  COUNT(DISTINCT IF(event_name = 'purchase', user_pseudo_id, NULL)) AS purchase_users
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
WHERE _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'
```
