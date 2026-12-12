"""Google Ads' final checks on a plan before it may go live: bids and budgets, copy, protected campaigns.
Moved from Bob's tests when Google Ads left Bob."""

import datetime as dt
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from google_ads.tools.bid_budget.guards import CampaignState, plan_hash, validate_plan
from google_ads.tools.creative_copy.rules import validate_copy


class FinalPlanTests(unittest.TestCase):
    def test_undefined_budget_utilisation_is_not_reported_as_zero(self):
        from google_ads.tools.performance.adhoc import DATASETS, normalize_source_rows
        rows = normalize_source_rows(DATASETS['bid_budget_inputs'], [
            {'customer_id': '123', 'campaign_id': '1', 'daily_budget': '0', 'budget_utilization_pct': 'NA'}], '123')
        self.assertIsNone(rows[0]['budget_utilization_pct'])
    def setUp(self):
        self.profile = {'google_ads_customer_id': '123', 'cac_ceiling': 200,
                        'bid_budget_change_pct': 10, 'bid_budget_cooldown_days': 14}
        self.live = {'1': CampaignState('1', True, 100, 1000, 50, 80, None, '2')}
        self.plan = {'customer_id': '123', 'changes': [{'campaign_id': '1', 'action': 'increase_bid',
                                                     'proposed_target_cpa': 110}]}

    def check(self):
        return validate_plan(self.plan, self.profile, self.live, on_date=dt.date(2026, 9, 20), permission='read_write')

    def test_changed_plan_is_checked_against_live_value_not_embedded_flags(self):
        self.assertTrue(self.check()[0].allowed)
        self.plan['changes'][0]['proposed_target_cpa'] = 150
        self.plan['changes'][0]['cac_guard_passed'] = True
        self.assertFalse(self.check()[0].allowed)
        self.plan['changes'][0].update(rationale='Evidence supports testing a larger step; risk is higher cost.',
                                       forecast='Review CPA after seven mature days.')
        self.assertTrue(self.check()[0].allowed)
        self.assertTrue(self.check()[0].warnings)
        self.plan['changes'][0]['proposed_target_cpa'] = float('nan')
        self.assertFalse(self.check()[0].allowed)

    def test_marketing_departures_need_explanation_but_disabled_targets_still_fail(self):
        for fields in ({'last_change': dt.date(2026, 9, 19)}, {'installs': 0},
                       {'actual_cpa': 300}):
            self.live['1'] = replace(CampaignState('1', True, 100, 1000, 50, 80, None, '2'), **fields)
            self.plan['changes'][0].pop('rationale', None)
            self.assertFalse(self.check()[0].allowed)
            self.plan['changes'][0].update(rationale='Cited evidence supports this experiment; risk discussed.',
                                           forecast='Review against prediction after seven days.')
            self.assertTrue(self.check()[0].allowed)
            self.assertTrue(self.check()[0].warnings)
        self.live['1'] = replace(self.live['1'], enabled=False)
        self.assertFalse(self.check()[0].allowed)

    def test_account_permission_duplicate_and_daily_cap_fail_closed(self):
        with self.assertRaises(PermissionError):
            validate_plan(self.plan, self.profile, self.live, on_date=dt.date(2026, 9, 20))
        self.plan['customer_id'] = '999'
        with self.assertRaises(ValueError):
            self.check()
        self.plan['customer_id'] = '123'
        self.plan['changes'] *= 2
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            self.check()
        self.plan['changes'] = self.plan['changes'][:1]
        self.profile['daily_change_cap'] = 0
        self.assertTrue(self.check()[0].allowed)

    def test_approval_hash_binds_values_but_not_execution_receipts(self):
        approved = plan_hash(self.plan)
        self.plan['apply_results'] = []
        self.assertEqual(plan_hash(self.plan), approved)
        self.plan['changes'][0]['proposed_target_cpa'] = 105
        self.assertNotEqual(plan_hash(self.plan), approved)

    def test_copy_names_and_duplicates_are_checked_but_style_is_advisory(self):
        self.assertEqual(validate_copy('Try the app', 'DESCRIPTION'), ())
        self.assertEqual(validate_copy('Try it!!', 'HEADLINE'), ())
        self.assertTrue(validate_copy('Explore a new place.', 'DESCRIPTION', protected_terms=('Landmark',)))
        self.assertTrue(validate_copy(' TRY IT ', 'HEADLINE', existing_good=('Try it',)))
        self.assertEqual(validate_copy('Try the app.', 'DESCRIPTION'), ())

    def test_creative_final_plan_rejects_changed_or_disabled_live_text(self):
        from google_ads.tools.creative_copy.rules import validate_plan as validate_copy_plan
        plan = {'customer_id': '123', 'changes': [{'ad_group_id': '10', 'ad_id': '20',
            'field_type': 'HEADLINE', 'action': 'replace', 'current_text': 'Old text', 'suggested_text': 'New text'}]}
        live = [{'ad_group_id': '10', 'ad_id': '20', 'enabled': True,
                 'headlines': ['Old text'], 'descriptions': []}]
        self.assertTrue(validate_copy_plan(plan, '123', live)[0]['allowed'])
        live[0]['headlines'] = ['Changed text']
        self.assertFalse(validate_copy_plan(plan, '123', live)[0]['allowed'])
        live[0].update(headlines=['Old text'], enabled=False)
        self.assertFalse(validate_copy_plan(plan, '123', live)[0]['allowed'])

    def test_excluded_campaign_and_shared_budget_are_protected(self):
        self.profile['goals'] = {'excluded_entities': ['1']}
        self.assertFalse(self.check()[0].allowed)
        self.profile['goals'] = {'excluded_entities': ['2']}
        self.live['2'] = CampaignState('2', True, 100, 1000, 50, 80, None, '2')
        self.plan['changes'][0].update(action='increase_bid_and_budget', campaign_budget_id='2', proposed_daily_budget=1100)
        verdict = self.check()[0]
        self.assertFalse(verdict.allowed)
        self.assertIn('budget change would affect an excluded campaign', verdict.reasons)

    def test_nonfinite_business_limits_fail_closed(self):
        self.profile['bid_budget_change_pct'] = float('nan')
        with self.assertRaisesRegex(ValueError, 'finite'):
            self.check()

    def test_live_copy_peers_and_protected_names_override_plan_assertions(self):
        from types import SimpleNamespace
        from google_ads.tools.creative_copy.rules import refresh_copy_evidence
        row = SimpleNamespace(ad_group=SimpleNamespace(id=10), asset=SimpleNamespace(text_asset=SimpleNamespace(text='Existing winner')),
            ad_group_ad_asset_view=SimpleNamespace(field_type=SimpleNamespace(name='HEADLINE'),
                                                   performance_label=SimpleNamespace(name='BEST')))
        service = SimpleNamespace(search=lambda **kwargs: [row])
        client = SimpleNamespace(get_service=lambda name: service)
        plan = {'changes': [{'ad_group_id': '10', 'field_type': 'HEADLINE', 'current_text': 'Visit Landmark', 'existing_good': []}]}
        refresh_copy_evidence(client, '123', plan, {'goals': {'protected_names': ['Landmark']}})
        self.assertEqual(plan['changes'][0]['existing_good'], ['Existing winner'])
        self.assertEqual(plan['changes'][0]['protected_terms'], ['Landmark'])


if __name__ == "__main__":
    unittest.main()
