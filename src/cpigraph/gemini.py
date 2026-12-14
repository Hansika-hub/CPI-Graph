"""Gemini REST planner for the official CPI snapshot."""
import json
import os
import re
import ssl
from socket import gaierror
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import certifi

MODEL = os.getenv("CPIGRAPH_GEMINI_MODEL", "gemini-3.5-flash-lite")


class GeminiError(RuntimeError):
    """Safe to display without exposing provider messages or credentials."""


class GeminiClient:
    def __init__(self, api_key=None, model=MODEL, *, timeout=35):
        self._key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if not self._key:
            raise GeminiError("Enter a Gemini API key.")
        if not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", model):
            raise GeminiError("Check CPIGRAPH_GEMINI_MODEL.")
        self.model = model
        self.timeout = timeout
        self.usage = {}

    def complete(self, role, system, user):
        if role != "planner":
            raise GeminiError("Gemini is configured for question planning only.")
        schema = {"type":"OBJECT","properties":{
            "tool":{"type":"STRING","enum":["driver","rate","path","clarify","outside"]},
            "code":{"type":"STRING"},
            "month":{"type":"STRING","enum":["2026-09","2026-10"]}},
            "required":["tool","code","month"]}
        return self.generate(system, user, schema)

    def check_connection(self):
        schema = {"type": "OBJECT", "properties": {"status": {"type": "STRING", "enum": ["ok"]}},
                  "required": ["status"]}
        response = self.generate("Return a JSON object with status set to ok.", "Connection check.", schema)
        try:
            valid = json.loads(response) == {"status": "ok"}
        except ValueError:
            valid = False
        if not valid:
            raise GeminiError("Google responded, but the connection check returned unexpected content.")

    def generate(self, system, user, schema):
        self.usage = {}
        body = {"systemInstruction":{"parts":[{"text":system}]},
                "contents":[{"role":"user","parts":[{"text":user}]}],
                "generationConfig":{"responseMimeType":"application/json",
                                    "responseSchema":schema,"maxOutputTokens":1024}}
        request = Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "x-goog-api-key": self._key},
            method="POST",
        )
        try:
            try:
                tls_context = ssl.create_default_context(cafile=certifi.where())
                response = urlopen(request, timeout=self.timeout, context=tls_context)
                status = response.status
                raw_response = response.read()
            except HTTPError as error:
                status = error.code
                raw_response = error.read()
            if status != 200:
                message = {400:"Google rejected the request. Check the key and request configuration.",
                           401:"Check your Gemini API key.",403:"Check Gemini project permissions.",
                           404:"The selected model is unavailable. Check CPIGRAPH_GEMINI_MODEL.",
                           429:"Gemini quota reached. Wait or switch to Local examples.",
                           503:"Gemini is busy. Try later or switch to Local examples."}
                try:
                    error = json.loads(raw_response).get("error", {})
                    if error.get("status") == "INVALID_ARGUMENT" and "API key not valid" in error.get("message", ""):
                        message[status] = "Google rejected the API key as invalid."
                except (ValueError, AttributeError, TypeError):
                    pass
                raise GeminiError(f"Gemini HTTP {status}. " + message.get(status, "Try again later."))
            try:
                data = json.loads(raw_response)
            except ValueError:
                raise GeminiError("Google responded with unreadable data.") from None
            self.usage = data.get("usageMetadata", {})
            candidates = data.get("candidates") or []
            if not candidates or candidates[0].get("finishReason") != "STOP":
                raise GeminiError("Google responded, but Gemini did not finish generating a result.")
            parts = candidates[0].get("content",{}).get("parts",[])
            return "".join(p.get("text","") for p in parts if not p.get("thought"))
        except gaierror:
            raise GeminiError("The dashboard server could not resolve generativelanguage.googleapis.com.") from None
        except TimeoutError:
            raise GeminiError("The request timed out before the dashboard received a complete response from Google.") from None
        except URLError as error:
            reason = error.reason
            if isinstance(reason, gaierror):
                raise GeminiError("The dashboard server could not resolve generativelanguage.googleapis.com.") from None
            if isinstance(reason, TimeoutError):
                raise GeminiError("The request timed out before the dashboard received a complete response from Google.") from None
            raise GeminiError("The dashboard server could not complete the connection to Google. Check its proxy/network settings.") from None
        except OSError:
            raise GeminiError("The dashboard server could not complete the connection to Google.") from None
