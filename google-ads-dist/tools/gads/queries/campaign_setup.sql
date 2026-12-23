SELECT customer.id AS customer_id, campaign.id AS campaign_id, campaign.name AS campaign_name,
  campaign.status AS campaign_status,
  campaign.advertising_channel_sub_type AS subtype,
  campaign.app_campaign_setting.app_id AS app_id,
  campaign.app_campaign_setting.app_store AS app_store,
  campaign.app_campaign_setting.bidding_strategy_goal_type AS goal,
  campaign.target_cpa.target_cpa_micros / 1000000 AS target_cpa,
  campaign.target_roas.target_roas AS target_roas,
  campaign_budget.amount_micros / 1000000 AS daily_budget,
  campaign.start_date_time AS start_date_time,
  campaign.end_date_time AS end_date_time,
  campaign.selective_optimization.conversion_actions AS conversion_actions
FROM campaign
WHERE campaign.advertising_channel_type = "MULTI_CHANNEL"
  AND campaign.advertising_channel_sub_type IN ("APP_CAMPAIGN", "APP_CAMPAIGN_FOR_ENGAGEMENT")
  AND campaign.status != "REMOVED";
