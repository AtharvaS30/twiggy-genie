# AI notes

- Claude wrote the first version of db.py, seed.py, guardrails.py and its tests.
- What I changed:
- What broke and how I fixed it:
- Gemini returned 503 (overloaded) on the live site, and the chat lost its context. Added retries, a backup model, and saving of history on errors. Also had no reply to one first message; cause not confirmed.
