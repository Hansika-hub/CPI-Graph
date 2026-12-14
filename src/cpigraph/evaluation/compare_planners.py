"""Run the same historical benchmark with a chosen live planner."""
import argparse
import os
import json
from cpigraph.evaluation.holdout import evaluate,ROOT
from cpigraph.gemini import GeminiClient
from cpigraph.llm import AnthropicClient,ROLE_MODELS


class Claude:
    model=ROLE_MODELS["planner"]

    def __init__(self):
        self.client=AnthropicClient()

    def generate(self,system,question,schema):
        return self.client.complete("planner",system+"\nReturn JSON matching "+json.dumps(schema),question)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("provider",choices=["gemini","claude"])
    parser.add_argument("--limit",type=int,choices=range(1,15),default=14)
    args=parser.parse_args()
    client=Claude() if args.provider=="claude" else GeminiClient(os.environ["GEMINI_API_KEY"])
    for rows in evaluate(client,args.limit,ROOT/"reports"/"provider_runs"/args.provider):
        print(f"{len(rows)//3} cases", {arm:sum(r['correct'] for r in rows if r['mode']==arm) for arm in ("raw","tools","graph")})
