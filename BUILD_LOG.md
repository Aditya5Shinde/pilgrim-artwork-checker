# Pilgrim pack review · Build log

Designers and reviewers need to locate errors before printing and trace the decisions made on each revision. We started with one price discrepancy where the original and corrected images give a controlled comparison.

## First working check

```text
Product code → product master → expected Decimal ─┐
PNG → local OCR → recognised lines → price parser ├→ rule 1.3 → status and source line
                                                 ┘
```

RapidOCR runs locally using ONNX models. Its output includes positions, which the CLI can use to point to evidence. Deterministic Python compares currency. A generative model would add latency and cost to this exact comparison. The current example has zero external API spend and uses local CPU time.

On the two P2 examples, OCR correctly read 499.00 and 449.00. It also merged words in the tax statement and dropped a letter on the revision. A literal string comparison would have produced a false alarm. The tax check remains separate work. No LLM was used for extraction.

The current version requires product selection. An unreadable price prompts human verification. It can still misinterpret a rupee amount mentioned in promotional copy. The remaining rules, actual third-party HTTP integration, persistent review history, permissions, UI, report export and live deployment are pending.
