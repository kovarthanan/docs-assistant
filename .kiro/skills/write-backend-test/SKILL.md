---
name: write-backend-test
description: Use when adding or changing a FastAPI endpoint or backend function in docs-assistant
---
# Write backend tests

1. Put tests in backend/tests/, file name test_<module>.py
2. Use pytest and FastAPI TestClient
3. Never call real OpenAI — mock the LLM and vector store
4. For every endpoint write:
   - one success case
   - one invalid-input case (expect 4xx)
   - one failure case (mocked dependency raises error)
5. Run `pytest -v` and fix failures before finishing