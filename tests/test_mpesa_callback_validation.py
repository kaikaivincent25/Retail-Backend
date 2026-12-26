import pytest

from app.services.mpesa import parse_stk_callback_payload


def test_parse_stk_callback_requires_bounded_string_identifiers():
    payload = {
        "Body": {
            "stkCallback": {
                "CheckoutRequestID": "ws_CO_123",
                "MerchantRequestID": "ws_MR_123",
                "ResultCode": 0,
            }
        }
    }

    callback, checkout_id, merchant_id, result_code = parse_stk_callback_payload(payload)

    assert callback["ResultCode"] == 0
    assert checkout_id == "ws_CO_123"
    assert merchant_id == "ws_MR_123"
    assert result_code == 0


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"Body": {"stkCallback": {"CheckoutRequestID": "", "MerchantRequestID": "m", "ResultCode": 0}}},
        {"Body": {"stkCallback": {"CheckoutRequestID": "c", "MerchantRequestID": "m", "ResultCode": True}}},
    ],
)
def test_parse_stk_callback_rejects_malformed_envelopes(payload):
    with pytest.raises(ValueError, match="Malformed"):
        parse_stk_callback_payload(payload)
