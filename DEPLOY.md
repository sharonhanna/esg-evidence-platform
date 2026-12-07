# Deploy (free, ~15 min)

## Option A (recommended): Hugging Face Spaces (free, 16 GB RAM, no card)
1. Create account at huggingface.co -> New Space -> SDK **Docker** -> Blank -> Public. Name e.g. `esg-platform`.
2. Create a token: Settings -> Access Tokens -> role **Write**.
3. From the project folder:
   ```bash
   git init && git add . && git commit -m "ESG platform"
   git remote add space https://USER:HF_TOKEN@huggingface.co/spaces/USER/esg-platform
   git push space HEAD:main --force
   ```
4. Wait for "Building" -> "Running" (~5 min). Live URL: `https://USER-esg-platform.hf.space`
5. (Optional) Space Settings -> Secrets: `GEMINI_API_KEY` (free key from aistudio.google.com) so the Research agent logs real tokens/latency.
6. Open the URL -> Documents page -> **Load demo dataset** -> run the workflow once to confirm.

Note: free Spaces sleep when idle and storage is ephemeral; open it once before recording/submitting.

## Option B: Render (free tier is 512 MB RAM — may run out of memory)
New -> Blueprint -> connect GitHub repo (uses `render.yaml`).

## GitHub (public)
```bash
git remote add origin https://github.com/USER/esg-evidence-platform.git
git branch -M main && git push -u origin main
```
Check it is Public, includes tests, `esg_platform/db/schema.sql`, and the architecture diagram (Mermaid in README).

## Local pre-flight (do before pushing)
```bash
python -m pip install -r requirements.txt
python -m pytest -q
python -m benchmark.evaluate
python -m benchmark.stress_test        # paste table into README
docker build -t esg . && docker run -p 7860:7860 esg
```
