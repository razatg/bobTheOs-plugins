SELECT customer.id AS customer_id, campaign.id AS campaign_id, campaign.name AS campaign_name,
  ad_group.id AS ad_group_id, ad_group.name AS ad_group_name,
  ad_group_ad.ad.id AS ad_id, ad_group_ad.status AS ad_status,
  asset.id AS asset_id, asset.name AS asset_name,
  asset.youtube_video_asset.youtube_video_id AS youtube_video_id,
  asset.youtube_video_asset.youtube_video_title AS youtube_video_title
FROM ad_group_ad_asset_view
WHERE campaign.advertising_channel_type = "MULTI_CHANNEL"
  AND campaign.advertising_channel_sub_type IN ("APP_CAMPAIGN", "APP_CAMPAIGN_FOR_ENGAGEMENT")
  AND campaign.status = "ENABLED"
  AND ad_group.status = "ENABLED"
  AND ad_group_ad_asset_view.enabled = TRUE
  AND ad_group_ad.status != "REMOVED"
  AND asset.type = "YOUTUBE_VIDEO";
