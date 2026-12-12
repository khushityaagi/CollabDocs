from django.core.exceptions import ObjectDoesNotExist, ValidationError as DjangoValidationError
from django.db import IntegrityError
from rest_framework import status
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler


class SimulatedFailure(APIException):
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    default_detail = "Simulated failure - the transaction was rolled back."
    default_code = "simulated_failure"


def custom_exception_handler(exc, context):
    """Every error leaves the API as {"error": <message>, "details": ..., "status_code": n}."""
    if isinstance(exc, IntegrityError):
        return Response(
            {
                "error": "Conflict: the data violates a uniqueness or integrity rule.",
                "details": str(exc),
                "status_code": status.HTTP_409_CONFLICT,
            },
            status=status.HTTP_409_CONFLICT,
        )
    if isinstance(exc, DjangoValidationError):  # e.g. a malformed UUID in a query param
        exc = ValidationError(exc.messages)
    if isinstance(exc, ObjectDoesNotExist):
        exc = NotFound(f"{exc.__class__.__qualname__.split('.')[0]} not found.")

    response = exception_handler(exc, context)
    if response is None:
        return None

    original = response.data
    if response.status_code == status.HTTP_400_BAD_REQUEST:
        message = "Validation failed."
    elif isinstance(original, dict) and "detail" in original:
        message = str(original["detail"])
    else:
        message = "Request failed."
    response.data = {"error": message, "details": original, "status_code": response.status_code}
    return response
