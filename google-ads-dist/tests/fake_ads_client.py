"""A Google Ads client for the tests: Google's real request types, a fake service behind them.

Searches answer from rows given per table; every mutate request is recorded, and answered with ids for what it
creates, Google's refusal (with the operations it names) or no answer at all."""

from types import SimpleNamespace as NS

from google.ads.googleads.client import GoogleAdsClient
from google.oauth2.credentials import Credentials


class Refused(Exception):
    """Google's refusal, shaped as GoogleAdsException is: a failure with errors naming operations."""

    def __init__(self, indexes, text="refused", code="test: REFUSED"):
        super().__init__(text)
        self.failure = NS(errors=[NS(message=f"{text} {index}", error_code=code, location=NS(
            field_path_elements=[NS(field_name="mutate_operations", index=index)])) for index in indexes])


class Service:
    def __init__(self, tables=None):
        self.tables = tables or {}
        self.requests = []
        self.refuse = None        # a function(request) -> indexes to refuse (or (indexes, error code)), or None
        self.no_answer = False
        self.next_id = 9000

    def search(self, customer_id, query, **kwargs):
        table = query.split(" FROM ", 1)[1].split()[0]
        return list(self.tables.get(table, []))

    def mutate(self, *, request):
        self.requests.append(request)
        refused = self.refuse(request) if self.refuse else None
        if refused:
            indexes, code = refused if isinstance(refused, tuple) else (refused, "test: REFUSED")
            raise Refused(indexes, code=code)
        if self.no_answer and not request.validate_only:
            raise ConnectionError("connection reset")
        responses = []
        for operation in request.mutate_operations:
            kind = operation._pb.WhichOneof("operation")
            self.next_id += 1
            name = f"customers/1234567890/{kind}/{self.next_id}"
            responses.append(NS(**{kind.replace("_operation", "_result"): NS(resource_name=name)}))
        return NS(mutate_operation_responses=[] if request.validate_only else responses, partial_failure_error=None)

    def sent(self):
        """The requests that changed something (not Google's checks)."""
        return [request for request in self.requests if not request.validate_only]


class Places:
    def __init__(self, places):
        self.places = places      # name -> [(id, canonical name)]

    def suggest_geo_target_constants(self, *, request):
        return NS(geo_target_constant_suggestions=[
            NS(search_term=name, geo_target_constant=NS(id=place_id, name=name, canonical_name=canonical,
                                                        target_type="City"))
            for name in request.location_names.names for place_id, canonical in self.places.get(name, [])])


def client(service, places=None):
    google = GoogleAdsClient(Credentials(token="test"), "test", use_proto_plus=True)
    services = {"GoogleAdsService": service, "GeoTargetConstantService": Places(places or {})}
    google.get_service = lambda name, **kwargs: services[name]
    return google


def kinds(request):
    """Which operation each MutateOperation of a request is, e.g. ['asset_operation', 'ad_operation']."""
    return [operation._pb.WhichOneof("operation") for operation in request.mutate_operations]


def png(width, height):
    return b"\x89PNG\r\n\x1a\n" + b"\0" * 8 + width.to_bytes(4, "big") + height.to_bytes(4, "big") + b"\0" * 8
