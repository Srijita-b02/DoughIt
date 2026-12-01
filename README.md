# Flour & Fable bakery chatbot

A local customer support chatbot for a fictional bakery. FastAPI serves the chat interface and API, BM25 retrieves relevant sections from `data/`, and Ollama runs `qwen2.5:3b` on your computer.

## Run on Windows

Install [Python 3.13](https://www.python.org/downloads/) and [Ollama for Windows](https://ollama.com/download/windows). Enable the Python PATH option if offered and open a new **Command Prompt**.

Run these commands from Command Prompt:

```cmd
cd /d C:\doughIt
python --version
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
ollama pull qwen2.5:3b
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Check that `python --version` reports 3.13.x before creating the environment. If the Windows Python launcher is installed and another version is on PATH, create it with `py -3.13 -m venv .venv`.

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). If Ollama cannot connect, open the Ollama app or run `ollama serve` in a separate Command Prompt before pulling the model or asking a question. If `ollama` is missing from PATH after a default per-user installation, invoke `"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"` in place of `ollama`. The first answer can take longer while the model loads. Press **Ctrl+C** in the Uvicorn window to stop the web app.

Internet access is needed for the initial dependency and model downloads. Questions, retrieval, and generation stay on this computer during normal use.

## Ask a question

- “How much is the pastry box and what comes in it?”
- “How far ahead do I have to order a celebration cake?”
- “Can I get a refund if I cancel a cake two days before pickup?”
- “What is the capital of Iceland?” should return the coverage fallback.

For a preorder, include the item and pickup date, such as “When should I book a cake for 17th Dec?” Include the quantity if you’re ordering 24 or more pastries or cookies. The app uses the next occurrence if you omit the year. Include a pickup time for an exact cutoff, or ask “exact time?” and reply with a pickup time such as “10 a.m.” The chat can use the item from your preceding question.

Click a citation to read its exact source section. The chatbot provides information about ordering and policies. It has no access to live inventory or order records.

## Update the bakery guides

Edit the Markdown files in `data/`. Use a first-level title followed by second-level headings, with one topic per section. Restart the app to rebuild the in-memory BM25 index. The four guides cover menu and pricing, FAQs, ordering, and policies.

For each question, BM25 selects up to five sections that score at least 40% of the best match. The model receives numbered sentences from those sections and uses [Ollama structured outputs](https://ollama.com/blog/structured-outputs) to select the sentences that answer the question. FastAPI validates the selected IDs, quotes the original text, and links to the corresponding sections. If retrieval finds no match or the model supplies no usable selection, the app returns the same coverage fallback. An unavailable model returns a separate service error.

Before retrieval, a local NLP layer maps common paraphrases and spellings to the vocabulary used in the guides. It can also recover a single product from the previous questions for follow-ups like “How long does it stay fresh?” Try asking “Do you drop my order off?”, “Can I buy a gift voucher?”, or “Can my friend collect my order?”

## API example

```cmd
curl.exe -X POST http://127.0.0.1:8000/api/chat -H "Content-Type: application/json" -d "{\"question\":\"What is in the pastry box?\"}"
```
