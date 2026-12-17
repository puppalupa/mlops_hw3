import hashlib
import os

import yaml

raw = open('configs/' + os.environ['CONFIG'] + '.yaml').read()
cfg = yaml.safe_load(raw)
prompt = open(cfg['prompt']).read()
tools_raw = open('configs/tools.yaml').read()

TOKENS = {}
for pair in os.environ['TOKENS'].split(','):
    user_id, token = pair.split('=')
    TOKENS[token] = user_id


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()[:12]


VERSIONS = {'config': cfg['version'], 'config_sha': sha(raw), 'prompt_sha': sha(prompt), 'tools_sha': sha(tools_raw),
            'corpus_sha': sha(open('data/knowledge.jsonl').read()), 'model': os.environ['LLM_MODEL'],
            'git_commit': os.environ['GIT_COMMIT']}
