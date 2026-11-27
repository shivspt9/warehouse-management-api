from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


def _extract_first_error_message(data) -> str:
    if isinstance(data, str):
        return data
    if isinstance(data, list) and data:
        return _extract_first_error_message(data[0])
    if isinstance(data, dict):
        if "detail" in data and isinstance(data["detail"], str):
            return data["detail"]
        for key, value in data.items():
            msg = _extract_first_error_message(value)
            if msg:
                if key in ("non_field_errors", "detail"):
                    return msg
                label = key.replace("_", " ").capitalize()
                return f"{label}: {msg}"
    return "Request could not be processed."


def wms_exception_handler(exc, context):
    """Return consistent JSON error payloads with a clear detail summary."""
    response = exception_handler(exc, context)
    if response is None:
        return Response(
            {"detail": "An unexpected internal error occurred."},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    payload = {}
    if isinstance(response.data, dict):
        if isinstance(exc, ValidationError) or "detail" not in response.data:
            payload["detail"] = _extract_first_error_message(response.data)
            payload["errors"] = response.data
        else:
            payload = dict(response.data)
            if not isinstance(payload.get("detail"), str):
                payload["detail"] = _extract_first_error_message(payload["detail"])
    elif isinstance(response.data, list):
        payload = {
            "detail": _extract_first_error_message(response.data),
            "errors": response.data,
        }
    else:
        payload = {"detail": str(response.data)}

    response.data = payload
    return response
