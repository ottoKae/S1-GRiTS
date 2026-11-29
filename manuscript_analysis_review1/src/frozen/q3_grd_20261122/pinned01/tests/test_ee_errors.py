import ee
import httplib2
from googleapiclient.errors import HttpError
import pytest
import requests

from s1_grits_grd.download import classify_error


@pytest.mark.parametrize("status,retryable", [(429, True), (503, True), (403, False)])
def test_ee_http_wrapper_keeps_implicit_error_context(status, retryable):
    class FailedCall:
        def execute(self, **kwargs):
            assert kwargs == {"num_retries": 0}
            response = httplib2.Response({"status": str(status), "content-type": "application/json"})
            raise HttpError(response, b'{"error":{"message":"test response"}}')

    with pytest.raises(ee.EEException) as caught:
        ee.data._execute_cloud_call(FailedCall(), num_retries=0)
    assert caught.value.__cause__ is None
    assert isinstance(caught.value.__context__, HttpError)
    assert classify_error(caught.value) == (retryable, status)


def test_connection_wrapper_retains_outer_retryable_type():
    inner = requests.exceptions.ConnectionError("test connection interruption")
    try:
        raise ConnectionError(inner) from inner
    except ConnectionError as wrapped:
        assert classify_error(wrapped) == (True, None)
