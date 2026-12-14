# core package

- `router.py` — rules router + TF-IDF hook (SPEC "How a turn works").
- `dialogue.py` — short-lived dialogue state, separate from workflows.
- `workflow.py` — durable engine; transition table implemented, SQLite transactions.
- `policy.py` / `executor.py` — authority chain (ADR 0011) and privileged playbook runner (ADR 0013).
- `grounding.py` / `writer.py` — card/fact/template-first answering; localhost writer client.
M1 fills these in — for now the stubs raise `NotImplementedError` (workflow table excepted).
