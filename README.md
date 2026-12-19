# Pilgrim pack review

The first working example reads real artwork pixels and checks the price against the product master. This command only covers rule 1.3. Other checks and the review application are pending.

## Run on Windows

For a fresh checkout with Python 3.13, create an isolated environment once.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Run this from the project directory. No API key is required.

```powershell
.\.venv\Scripts\python.exe check_price.py P2 data/artworks/A02_Rosemary_Hair_Growth_Oil.png data/artworks/A02_v2_Rosemary_Hair_Growth_Oil.png
.\.venv\Scripts\python.exe -m unittest -v
```

The original should report MRP_MISMATCH and the revision MRP_MATCH. Neither result grants print approval. See [the interview walkthrough](INTERVIEW.md) for how to trace the code and practise changing it.
