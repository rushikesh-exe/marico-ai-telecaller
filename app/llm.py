"""Claude client factory: first-party API or Amazon Bedrock (Mantle Messages endpoint)."""
import os

import anthropic

from app import config

_client = None


def get_client():
    global _client
    if _client is not None:
        return _client
    if config.CLAUDE_PROVIDER == "bedrock":
        bearer = os.getenv("AWS_BEARER_TOKEN_BEDROCK")      # Bedrock API key, if used instead of IAM keys
        if bearer:
            _client = anthropic.AsyncAnthropicBedrockMantle(aws_region=config.AWS_REGION, api_key=bearer)
        else:                                               # SigV4 from AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
            _client = anthropic.AsyncAnthropicBedrockMantle(aws_region=config.AWS_REGION)
    else:
        _client = anthropic.AsyncAnthropic()
    return _client
