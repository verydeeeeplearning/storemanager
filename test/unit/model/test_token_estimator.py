import json

from src.domain.services.model_token_estimator import (
    INPUT_TOKEN_ESTIMATOR_VERSION,
    OUTPUT_TOKEN_ESTIMATOR_VERSION,
    estimate_input_tokens,
    estimate_output_tokens,
)


def test_utf8_json_estimator_is_versioned_and_conservative():
    payload = {"prompt": "안녕"}

    version, estimated = estimate_input_tokens(payload)

    expected = len(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    )
    assert version == INPUT_TOKEN_ESTIMATOR_VERSION == "utf8-json-bytes-v1"
    assert estimated == expected
    assert estimated >= len(payload["prompt"].encode("utf-8"))


def test_utf8_output_estimator_is_versioned_and_conservative():
    text = "안녕하세요"

    version, estimated = estimate_output_tokens(text)

    assert version == OUTPUT_TOKEN_ESTIMATOR_VERSION == "utf8-text-bytes-v1"
    assert estimated == len(text.encode("utf-8"))
