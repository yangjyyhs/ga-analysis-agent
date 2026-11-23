# GA4 事件資料表

## 資料集概覽
- 資料表：`bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
- 內容：Google Merchandise Store 的 GA4 事件資料，已去識別化
- 期間：20201101 到 20210131，每天一張表（events_20201101、events_20201102……）
- 一列 = 一個事件（event），不是一個 session 或一個使用者
- 去識別化造成部分欄位是 NULL 或 `<Other>`，分析時要說明這個限制

## 日期分表與 _TABLE_SUFFIX
查詢 `events_*` 時一定要用 `_TABLE_SUFFIX` 限制日期，否則會掃描整個資料集。
```sql
WHERE _TABLE_SUFFIX BETWEEN '20210101' AND '20210131'
```
`event_date` 是 STRING，格式 YYYYMMDD；要轉成日期用 `PARSE_DATE('%Y%m%d', event_date)`。

## 時間欄位
- `event_timestamp`：INT64，微秒（microseconds），轉換用 `TIMESTAMP_MICROS(event_timestamp)`
- `user_first_touch_timestamp`：使用者第一次造訪的時間，同樣是微秒

## event_params（巢狀欄位）
`event_params` 是 ARRAY<STRUCT<key STRING, value STRUCT<string_value, int_value, float_value, double_value>>>，
要用子查詢 UNNEST 取值。
```sql
(SELECT value.int_value FROM UNNEST(event_params) WHERE key = 'ga_session_id') AS ga_session_id
(SELECT value.string_value FROM UNNEST(event_params) WHERE key = 'page_location') AS page_location
```
常見的 key：`ga_session_id`（int）、`ga_session_number`（int）、`page_location`（string）、
`page_title`（string）、`session_engaged`（string，'1' 表示互動 session）、`engagement_time_msec`（int）。

## 使用者欄位
- `user_pseudo_id`：裝置層級的匿名使用者 ID，計算使用者數用 `COUNT(DISTINCT user_pseudo_id)`
- `user_id`：登入後的使用者 ID，這個資料集幾乎都是 NULL

## device 與 geo
- `device.category`：desktop / mobile / tablet
- `device.operating_system`、`device.web_info.browser`
- `geo.country`、`geo.region`、`geo.city`

## traffic_source
`traffic_source.source`、`traffic_source.medium`、`traffic_source.name`（campaign）。
注意：這是使用者**第一次被獲取**時的來源（user-level），不是每個 session 的來源。

## ecommerce 與 items
- `ecommerce.transaction_id`、`ecommerce.purchase_revenue_in_usd`、`ecommerce.total_item_quantity`
- `items` 是 ARRAY，每個元素有 `item_id`、`item_name`、`item_category`、`price`、`quantity`、`item_revenue`
- 商品層級分析要 `CROSS JOIN UNNEST(items) AS item`

## 常見 event_name
`session_start`、`first_visit`、`page_view`、`user_engagement`、`scroll`、`view_item_list`、
`select_item`、`view_item`、`add_to_cart`、`begin_checkout`、`add_shipping_info`、`add_payment_info`、`purchase`
