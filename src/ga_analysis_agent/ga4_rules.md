資料集：`bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
- Google Merchandise Store（電商）的 GA4 事件資料，期間 2020-11-01 到 2021-01-31，每天一張表
- 查詢時一定要用 `_TABLE_SUFFIX` 限制日期範圍，例如 `_TABLE_SUFFIX BETWEEN '20210101' AND '20210131'`
- 事件參數在 `event_params` 陣列裡，要用 `UNNEST(event_params)` 取值
- `event_timestamp` 是 UTC 的微秒，要換成時間請用 `TIMESTAMP_MICROS(event_timestamp)`
- 常用事件：`page_view`、`session_start`、`view_item`、`add_to_cart`、`begin_checkout`、`purchase`
- 營收在 `ecommerce.purchase_revenue`；商品明細在 `items` 陣列
- 這是經過混淆的範例資料，有些值會顯示成 `<Other>` 或 `(data deleted)`
- `LIMIT` 不會減少 BigQuery 的掃描量；要減少掃描量，請縮短日期範圍或只選需要的欄位
