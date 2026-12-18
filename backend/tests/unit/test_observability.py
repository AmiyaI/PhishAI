from botocore.exceptions import ClientError

from phishai.observability import error_fields

SECRET = "PASTED-SECRET-9031"


def _raise_chain() -> None:
    try:
        raise ClientError(  # noqa: TRY301
            {"Error": {"Code": "AccessDenied", "Message": f"denied for {SECRET}"}}, "HeadObject"
        )
    except ClientError as error:
        raise ValueError(SECRET) from error


def test_error_fields_keep_types_codes_and_frames_but_no_messages() -> None:
    try:
        _raise_chain()
    except ValueError as error:
        fields = error_fields(error)
    assert fields["error"] == "ValueError"
    assert "error_code" not in fields
    stack = fields["stack"]
    assert SECRET not in str(fields)
    assert stack.startswith("Traceback (most recent call last):")
    assert "in _raise_chain" in stack
    assert "Caused by:" in stack
    assert "botocore.exceptions.ClientError [AccessDenied]" in stack


def test_error_fields_report_the_aws_error_code_of_the_error_itself() -> None:
    error = ClientError({"Error": {"Code": "ThrottlingException"}}, "PutItem")
    assert error_fields(error)["error_code"] == "ThrottlingException"
    assert "error_code" not in error_fields(ClientError({"Error": {}}, "PutItem"))


def test_suppressed_context_is_not_reported() -> None:
    try:
        try:
            raise KeyError(SECRET)  # noqa: TRY301
        except KeyError:
            raise RuntimeError(SECRET) from None
    except RuntimeError as error:
        fields = error_fields(error)
    assert "KeyError" not in fields["stack"]
    assert SECRET not in str(fields)


def test_implicit_context_is_reported() -> None:
    try:
        try:
            raise KeyError(SECRET)  # noqa: TRY301
        except KeyError:
            raise RuntimeError(SECRET)  # noqa: B904
    except RuntimeError as error:
        fields = error_fields(error)
    assert "KeyError" in fields["stack"]
    assert SECRET not in str(fields)
