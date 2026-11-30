"""Build the canonical OpenAI-compatible body shared by estimation and transport."""
import hashlib
import json
from typing import Any


def build_model_request_payload(request:Any)->dict[str,Any]:
	body={"model":request.model,"messages":list(request.messages),"tools":list(request.tools)}
	if request.max_output_tokens is not None:
		body["max_tokens"]=request.max_output_tokens
	if request.response_format=="json_object":
		body["response_format"]={"type":"json_object"}
	return body


def fingerprint_payload(payload:dict[str,Any])->str:
	canonical=json.dumps(payload,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)
	return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
