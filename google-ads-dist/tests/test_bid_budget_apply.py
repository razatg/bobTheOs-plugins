"""Bid and budget changes go live campaign by campaign: a held or failed campaign never blocks the others,\nand a retry never resends a field that is live."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from apply import bid_budget
from apply.guards import CampaignState
from apply.main import Report


class Reports(Report):
    """Keeps every report, so a test can see what was reported before a request was sent."""

    def __init__(self):
        super().__init__(None)
        self.written = []

    def write(self, receipts, complete=False, summary=""):
        self.written.append([dict(item) for item in receipts])


class FakeGoogleAdsFailure:
    def __init__(self, errors=None):
        self.errors = errors or []

    @classmethod
    def deserialize(cls, value):
        return value


class PartialBidApplyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.account = '1234567890'
        self.plan = {'customer_id': self.account, 'applied': False, 'changes': [
            {'campaign_id': str(cid), 'campaign_name': f'Campaign {cid}',
             'current_target_cpa': 100, 'proposed_target_cpa': 110,
             'campaign_budget_id': str(cid), 'proposed_daily_budget': 1100 if cid < 3 else None}
            for cid in range(1, 4)]}
        self.live = {str(cid): CampaignState(str(cid), True, 200 if cid == 2 else 100,
                    1000, None, None, None, str(cid)) for cid in range(1, 4)}
        self.reject_third = True
        self.bids = Mock(side_effect=self.mutate_bids)
        self.budgets = Mock(side_effect=lambda request: self.response(request))
        self.client = NS(get_service=self.service, get_type=self.protobuf)

    def response(self, request, reject=None):
        self.assertTrue(request['partial_failure'])
        errors = [] if reject is None else [NS(message='bid rejected by Google Ads',
            location=NS(field_path_elements=[NS(field_name='operations', index=reject)]))]
        return NS(results=[NS(resource_name='' if index == reject else op.update.resource_name)
                           for index, op in enumerate(request['operations'])],
                  partial_failure_error=NS(code=3 if errors else 0,
                    details=[NS(value=FakeGoogleAdsFailure(errors))] if errors else []))

    def mutate_bids(self, request):
        reject = next((i for i, op in enumerate(request['operations'])
                       if self.reject_third and op.update.resource_name.endswith('/3')), None)
        return self.response(request, reject)

    def service(self, name):
        if name == 'CampaignService':
            return NS(campaign_path=lambda account, cid: f'customers/{account}/campaigns/{cid}',
                      mutate_campaigns=self.bids)
        if name == 'CampaignBudgetService':
            return NS(campaign_budget_path=lambda account, bid: f'customers/{account}/campaignBudgets/{bid}',
                      mutate_campaign_budgets=self.budgets)
        raise AssertionError(name)

    def protobuf(self, name):
        if name == 'GoogleAdsFailure':
            return FakeGoogleAdsFailure()
        self.assertIn(name, {'CampaignOperation', 'CampaignBudgetOperation'})
        return NS(update=NS(resource_name='', target_cpa=NS(target_cpa_micros=0), amount_micros=0), update_mask=Mock())

    def apply(self, plan=None):
        report = Reports()
        with patch.object(bid_budget, 'read_live_state', return_value=self.live):
            receipts, complete, summary = bid_budget.apply(self.client, plan or self.plan,
                                                           {'google_ads_customer_id': self.account}, report)
        return receipts, complete, summary, report

    def test_live_hold_and_api_failure_do_not_block_other_campaigns_and_retry_preserves_success(self):
        receipts, complete, summary, _ = self.apply()
        results = {(r['campaign_id'], r['field']): r for r in receipts}
        self.assertEqual(results['1', 'target_cpa']['status'], 'ok')
        self.assertEqual(results['1', 'daily_budget']['status'], 'ok')
        self.assertEqual(results['2', 'target_cpa']['status'], 'held')
        self.assertEqual(results['2', 'daily_budget']['status'], 'held')
        self.assertEqual(results['3', 'target_cpa']['status'], 'error')
        self.assertIn('saved=100, proposed=110, live=200', results['2', 'target_cpa']['error'])
        self.assertIn('bid rejected by Google Ads', summary)
        self.assertFalse(complete)
        self.live['2'] = CampaignState('2', True, 100, 1000, None, None, None, '2')
        self.reject_third = False
        retried, complete, _, _ = self.apply(dict(self.plan, apply_results=receipts))
        self.assertTrue(complete)
        requested = [op.update.resource_name.rsplit('/', 1)[-1]
                     for op in self.bids.call_args.kwargs['request']['operations']]
        self.assertEqual(requested, ['2', '3'])
        requested_budgets = self.budgets.call_args.kwargs['request']['operations']
        self.assertEqual([op.update.resource_name.rsplit('/', 1)[-1] for op in requested_budgets], ['2'])
        self.assertEqual({r['status'] for r in retried}, {'ok'})
        self.assertEqual(len(retried), 5)

    def test_a_budget_only_change_goes_live_without_touching_the_bid(self):
        self.plan['changes'] = [{'campaign_id': '1', 'campaign_name': 'Campaign 1', 'campaign_budget_id': '1',
                                 'current_daily_budget': 1000, 'proposed_daily_budget': 2500}]
        receipts, complete, _, _ = self.apply()
        self.assertTrue(complete)
        self.assertEqual([(r['field'], r['status']) for r in receipts], [('daily_budget', 'ok')])
        self.bids.assert_not_called()

    def test_all_campaigns_held_sends_no_mutation(self):
        self.live = {}
        receipts, complete, _, _ = self.apply()
        self.assertFalse(complete)
        self.bids.assert_not_called()
        self.budgets.assert_not_called()
        self.assertEqual({r['status'] for r in receipts}, {'held'})

    def test_unmapped_provider_failure_stops_budget_and_stays_pending(self):
        def ambiguous(request):
            response = self.response(request)
            response.partial_failure_error = NS(code=3, details=[])
            return response
        self.bids.side_effect = ambiguous
        receipts, complete, _, report = self.apply()
        self.assertFalse(complete)
        statuses = {(r['campaign_id'], r['field']): r['status'] for r in receipts}
        self.assertEqual(statuses['1', 'target_cpa'], 'pending')     # Bob records it as unknown: no blind retry
        self.assertEqual(statuses['1', 'daily_budget'], 'not_sent')
        self.assertIn('pending', {r['status'] for r in report.written[1]})   # reported before the request
        self.budgets.assert_not_called()

    def test_a_timed_out_live_read_sends_nothing(self):
        with patch.object(bid_budget, 'read_live_state', side_effect=TimeoutError('current settings timed out')), \
                self.assertRaises(TimeoutError):
            bid_budget.apply(self.client, self.plan, {'google_ads_customer_id': self.account}, Reports())
        self.bids.assert_not_called()

    def test_a_lost_answer_leaves_the_request_pending_and_keeps_earlier_receipts(self):
        report = Reports()
        operation = NS(update=NS(resource_name='customers/123/campaigns/1'))
        prior = [{'campaign_id': '2', 'field': 'target_cpa', 'status': 'ok'},
                 {'campaign_id': '1', 'field': 'daily_budget', 'status': 'not_sent'}]

        def lost(**kwargs):
            self.assertEqual(report.written[-1][-1]['status'], 'pending')
            raise TimeoutError('response unavailable')
        results = bid_budget._mutate_checkpointed(lost, '123', [('Campaign', '1', 'target_cpa', 110, operation)],
                                                  prior, report, self.client)
        self.assertEqual([r['status'] for r in results], ['ok', 'not_sent', 'pending'])

    def test_native_google_partial_failure_response_maps_to_exact_receipts(self):
        from google.ads.googleads.client import GoogleAdsClient
        from google.auth.credentials import AnonymousCredentials
        from google.protobuf.any_pb2 import Any
        client = GoogleAdsClient(credentials=AnonymousCredentials(), developer_token='test', version='v23', use_proto_plus=True)
        operations = []
        response = client.get_type('MutateCampaignsResponse')
        for cid in ('1', '3'):
            operation = client.get_type('CampaignOperation')
            operation.update.resource_name = f'customers/{self.account}/campaigns/{cid}'
            operations.append((cid, cid, 'target_cpa', 110, operation))
            response.results.append({'resource_name': operation.update.resource_name if cid == '1' else ''})
        error = client.get_type('GoogleAdsError')
        error.message = 'Exact failed operation'
        error.location.field_path_elements.append({'field_name': 'operations', 'index': 1})
        failure = client.get_type('GoogleAdsFailure')
        failure.errors.append(error)
        response.partial_failure_error.code = 3
        response.partial_failure_error.details.append(Any(value=type(failure).serialize(failure)))
        results = bid_budget._mutate_checkpointed(Mock(return_value=response), self.account, operations, [], Reports(), client)
        self.assertEqual([r['status'] for r in results], ['ok', 'error'])
        self.assertEqual(results[1]['error'], 'Exact failed operation')
