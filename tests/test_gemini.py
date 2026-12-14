import json
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError
import pytest
from cpigraph.gemini import GeminiClient, GeminiError


@pytest.mark.parametrize("status",[200,403,429,503])
def test_gemini(status):
    payload=json.dumps({"candidates":[{"finishReason":"STOP","content":{"parts":[
        {"thought":True,"text":"hidden"},{"text":"plan"}]}}]}).encode()
    response=type("Response",(),{"status":200,"read":lambda self:payload})()
    error=HTTPError("https://generativelanguage.googleapis.com/",status,"failed",{},BytesIO(b'{"error":{}}'))
    with patch("cpigraph.gemini.urlopen",return_value=response if status==200 else None,
               side_effect=None if status==200 else error) as open_url:
        client=GeminiClient("fake-secret")
        if status==200:
            assert client.complete("planner","instructions","question")=="plan"
        else:
            with pytest.raises(GeminiError,match=str(status)):
                client.complete("planner","instructions","question")
        request=open_url.call_args.args[0]
        assert request.full_url.endswith(":generateContent") and request.get_method()=="POST"
        assert "fake-secret" not in request.full_url+request.data.decode()
        assert request.get_header("X-goog-api-key")=="fake-secret"
        assert json.loads(request.data)["generationConfig"]["responseSchema"]["required"]==["tool","code","month"]
        tls_context=open_url.call_args.kwargs["context"]
        assert tls_context.check_hostname and tls_context.verify_mode==2


def test_blocked():
    response=type("Response",(),{"status":200,"read":lambda self:b'{"candidates":[]}'})()
    with patch("cpigraph.gemini.urlopen",return_value=response):
        with pytest.raises(GeminiError):
            GeminiClient("fake").complete("planner","system","question")
