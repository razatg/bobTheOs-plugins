"""The Google Ads client the ad-text apply tests talk to (from google-ads' tests)."""

import types


class FakeGoogle:
    """A Google Ads client that answers ad reads from given rows and records every mutate request."""
    class RepeatedAssets(list):
        """A protobuf-like repeated field that intentionally has no add()."""

    class MaskTarget:
        def __init__(self):
            self.paths = []

        def CopyFrom(self, mask):
            self.paths = list(mask.paths)

    class FakeGoogleAdsFailure:
        def __init__(self, errors=None):
            self.errors = errors or []

        @classmethod
        def deserialize(cls, value):
            return value

    class FakeGoogleAdsService:
        def __init__(self, rows, fail_validation=False, fail_actual=False,
                     validation_error_indexes=None, actual_error_indexes=None):
            self.rows = rows
            self.queries = []
            self.mutate_calls = []
            self.fail_validation = fail_validation
            self.fail_actual = fail_actual
            self.validation_error_indexes = set(validation_error_indexes or [])
            self.actual_error_indexes = set(actual_error_indexes or [])

        def search(self, customer_id, query, **kwargs):
            self.queries.append(query)
            if 'FROM ad_group_ad_asset_view' in query:
                return []
            return self.rows

        def mutate(self, *, request):
            self.mutate_calls.append(request)
            if self.fail_validation and request.validate_only:
                raise RuntimeError("validation rejected")
            if self.fail_actual and not request.validate_only:
                raise RuntimeError("mutation response unavailable")
            indexes = self.validation_error_indexes if request.validate_only else self.actual_error_indexes
            errors = [types.SimpleNamespace(
                message=f"operation {index} rejected",
                error_code="test_error: REJECTED",
                location=types.SimpleNamespace(field_path_elements=[
                    types.SimpleNamespace(field_name="mutate_operations", index=index)
                ]),
            ) for index in sorted(indexes)]
            failure = FakeGoogle.FakeGoogleAdsFailure(errors)
            status = types.SimpleNamespace(
                code=3 if errors else 0,
                details=[types.SimpleNamespace(value=failure)] if errors else [],
            )
            return types.SimpleNamespace(mutate_operation_responses=[], partial_failure_error=status)

    class FakeClient:
        def __init__(self, rows, fail_validation=False, fail_actual=False,
                     validation_error_indexes=None, actual_error_indexes=None):
            self.google_ads_service = FakeGoogle.FakeGoogleAdsService(
                rows, fail_validation=fail_validation, fail_actual=fail_actual,
                validation_error_indexes=validation_error_indexes,
                actual_error_indexes=actual_error_indexes,
            )

        def get_service(self, name):
            if name == "GoogleAdsService":
                return self.google_ads_service
            if name == "AdService":
                return types.SimpleNamespace(
                    ad_path=lambda customer_id, ad_id: f"customers/{customer_id}/ads/{ad_id}"
                )
            raise AssertionError(f"unexpected service {name}")

        def get_type(self, name):
            if name == "AdTextAsset":
                return types.SimpleNamespace(text="")
            if name == "AdOperation":
                app_ad = types.SimpleNamespace(
                    headlines=FakeGoogle.RepeatedAssets(),
                    descriptions=FakeGoogle.RepeatedAssets(),
                )
                update = types.SimpleNamespace(resource_name="", app_ad=app_ad)
                return types.SimpleNamespace(update=update, update_mask=FakeGoogle.MaskTarget())
            if name == "MutateOperation":
                return types.SimpleNamespace(ad_operation=None)
            if name == "MutateGoogleAdsRequest":
                return types.SimpleNamespace(
                    customer_id="", mutate_operations=FakeGoogle.RepeatedAssets(),
                    partial_failure=None, validate_only=None,
                )
            if name == "GoogleAdsFailure":
                return FakeGoogle.FakeGoogleAdsFailure()
            raise AssertionError(f"unexpected protobuf type {name}")

    @staticmethod
    def row(ad_group_id, ad_id, headlines, descriptions):
        app_ad = types.SimpleNamespace(
            headlines=[types.SimpleNamespace(text=text) for text in headlines],
            descriptions=[types.SimpleNamespace(text=text) for text in descriptions],
        )
        ad_group_ad = types.SimpleNamespace(
            resource_name=f"customers/1234567890/adGroupAds/{ad_group_id}~{ad_id}",
            status=types.SimpleNamespace(name="ENABLED"),
            ad=types.SimpleNamespace(id=ad_id, app_ad=app_ad),
        )
        return types.SimpleNamespace(
            campaign=types.SimpleNamespace(id=1),
            ad_group=types.SimpleNamespace(id=ad_group_id),
            ad_group_ad=ad_group_ad,
        )

    @staticmethod
    def change(index, ad_group_id, ad_id, asset_id, field, current, proposed):
        return {
            "change_index": index,
            "campaign_name": "Generic App Campaign",
            "ad_group_id": str(ad_group_id),
            "ad_id": str(ad_id),
            "asset_id": str(asset_id),
            "field_type": field,
            "current_text": current,
            "suggested_text": None,
            "action": "replace",
        }
