SELECT customer.id AS customer_id, campaign.id AS campaign_id, campaign.name AS campaign_name,
  campaign_criterion.criterion_id AS criterion_id,
  campaign_criterion.type AS criterion_type,
  campaign_criterion.negative AS negative,
  campaign_criterion.location.geo_target_constant AS geo_target_constant,
  campaign_criterion.language.language_constant AS language_constant
FROM campaign_criterion
WHERE campaign.advertising_channel_type = "MULTI_CHANNEL"
  AND campaign.advertising_channel_sub_type IN ("APP_CAMPAIGN", "APP_CAMPAIGN_FOR_ENGAGEMENT")
  AND campaign.status != "REMOVED"
  AND campaign_criterion.type IN ("LOCATION", "LANGUAGE");
