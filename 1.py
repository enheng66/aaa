-- user2up trigger计算：视频 + 直播合并

WITH
-- ========== 视频部分 ==========
raw_daily_video AS (
  SELECT
    log_date,
    cast(mid AS string) AS mid,
    cast(up_id AS string) AS up_id,
    SUM(COALESCE(valid_vt, 0)) AS daily_dur
  FROM
    ai.play_click_duration_all_detail_source
  WHERE
    log_date > '<%=log_date-365%>'
    AND log_date <= '<%=log_date%>'
    AND cast(mid AS string) != ''
    AND cast(mid AS string) != '0'
    AND up_id > 0
    AND valid_vt > 120
  GROUP BY
    log_date, mid, up_id
),

daily_video_score AS (
  SELECT
    mid,
    up_id,
    log_date,
    daily_dur,
    LN(1 + daily_dur/60) * EXP(
      -0.1 * DATEDIFF(
        to_date('<%=log_date%>', 'yyyyMMdd'),
        to_date(log_date, 'yyyyMMdd')
      )
    ) AS daily_total_score
  FROM raw_daily_video
),

user_video_score AS (
  SELECT
    mid,
    up_id,
    SUM(daily_total_score) AS total_weight_score,
    MAX(log_date) AS last_watch_date,
    SUM(daily_dur) AS total_dur
  FROM daily_video_score
  GROUP BY mid, up_id
),

-- ========== 直播部分 ==========
raw_daily_live AS (
  SELECT
    log_date,
    cast(mid AS string) AS mid,
    cast(up_id AS string) AS up_id,
    SUM(COALESCE(watch_duration, 0)) AS daily_dur
  FROM
    b_dws.dws_flow_live_room_pv_click_1d_d
  WHERE
    log_date > '<%=log_date-365%>'
    AND log_date <= '<%=log_date%>'
    AND cast(mid AS string) != ''
    AND cast(mid AS string) != '0'
    AND watch_duration > 60
  GROUP BY
    log_date, mid, up_id
),

daily_live_score AS (
  SELECT
    mid,
    up_id,
    log_date,
    daily_dur,
    LN(1 + daily_dur/60) * EXP(
      -0.1 * DATEDIFF(
        to_date('<%=log_date%>', 'yyyyMMdd'),
        to_date(log_date, 'yyyyMMdd')
      )
    ) AS daily_total_score
  FROM raw_daily_live
),

user_live_score AS (
  SELECT
    mid,
    up_id,
    SUM(daily_total_score) AS total_weight_score,
    MAX(log_date) AS last_watch_date,
    SUM(daily_dur) AS total_dur
  FROM daily_live_score
  GROUP BY mid, up_id
),

-- ========== 合并 ==========
user_combined_score AS (
  SELECT mid, up_id, total_weight_score, last_watch_date, total_dur
  FROM user_video_score
  UNION ALL
  SELECT mid, up_id, total_weight_score, last_watch_date, total_dur
  FROM user_live_score
),

user_final_score AS (
  SELECT
    mid,
    up_id,
    SUM(total_weight_score) AS total_weight_score,
    MAX(last_watch_date) AS last_watch_date,
    SUM(total_dur) AS total_dur
  FROM user_combined_score
  GROUP BY mid, up_id
),

footprint_truncated AS (
  SELECT
    mid, up_id, last_watch_date, total_dur, total_weight_score, rnk
  FROM (
    SELECT
      mid, up_id, last_watch_date, total_dur, total_weight_score,
      ROW_NUMBER() OVER (PARTITION BY mid ORDER BY total_weight_score DESC) AS rnk
    FROM user_final_score
  ) tmp
  WHERE rnk <= 100
)

INSERT OVERWRITE TABLE ai.history_up_watch_ranked_v2 PARTITION (log_date = '<%=log_date%>')
SELECT mid, up_id, last_watch_date, total_dur, total_weight_score, rnk
FROM footprint_truncated;
