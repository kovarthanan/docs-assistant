import os

# Tests never call OpenAI; a dummy key lets the settings load.
os.environ.setdefault("OPENAI_API_KEY", "test-key")