# AI, document reading and hybrid RAG

What the AI parts do, how they are limited and how well they did in tests. All data is synthetic.

Details per phase: [classification and evidence](denial-assistant/phase-3-classification-and-evidence.md), [explanations](denial-assistant/phase-4-explanations.md),
[test report](denial-assistant/phase-7-report.md).

## 1. Which models are used

| Task | Model or method | Runs | Tested |
|---|---|---|---|
| Meaning of texts (embeddings) | `BAAI/bge-small-en-v1.5` through FastEmbed, 384 numbers | On this computer, CPU | Yes, real model |
| Reading printed scans | RapidOCR | On this computer | Yes, on a few scans |
| Reading handwriting | TrOCR (`microsoft/trocr-base-handwritten`), ONNX | On this computer | Partly. Experimental |
| Printed scans in the Docker image | Tesseract | On this computer | Adapter tested with a stand-in. **The program itself was never run here** |
| Voice questions | TinyASR (Telegram), one small model per language | On this computer | Smoke test with synthesized voices |
| Reasons for denial, routing of questions, facts | Rules in Python | – | Yes |
| Wording of assistant answers | Quotes from sources (default), or Claude through the Anthropic SDK | Claude: external service | **Claude only with simulated replies, never live** |
| Rewording of denial explanations | Off. Claude if switched on | External service | **Simulated only.** The checks proved too weak, see section 6 |
| Finding fields that the rules missed | Off. In Claude mode the page text of an upload is sent, marked as untrusted, and only exact quotes are accepted | External service | **Simulated only** |
| Translation of free text | Off. Claude if switched on and approved | External service | **Simulated only** |
| Second ranking step (cross-encoder) | `ms-marco-MiniLM-L-6-v2`, off | On this computer | Tried. It wasn't better, so it stays off |

By default nothing leaves the computer. **With `LLM_PROVIDER=anthropic` it does:** questions with the passages found for them, and the page text of uploads whose fields weren't all found, go to
Anthropic. That needs an approved privacy and security design before any real data is used.

## 2. From document to passage

There are two kinds of documents. They are never mixed.

| | Plan documents (knowledge) | Uploaded documents |
|---|---|---|
| Content | 15 general and 13 denial-policy documents, all fictional | What members and providers upload |
| Added by | `python -m scripts.ingest_knowledge_base`, only files named in a manifest | The owner |
| Text | Markdown, text, PDF text layer | PDF text layer, otherwise OCR |
| Stored | Passages with vectors | Details with page and position. The full text isn't stored |
| Can be found by the search | Yes | No. It is read only for its owner |

**Passages.** General documents are cut at headings into about 160 words with 30 words overlap. Policies are cut by clause: a passage stays in one section and one page,
lists and numbered clauses stay whole, and a table row carries its column names. A policy is quoted by clause, so a passage has to be a place that someone can look up.

**Kept with each passage:** document, version, type, audience, plan, start and end date, policy number, heading, page and character position.

**Text from a page.** A page with at least 50 characters of text is used as it is. Otherwise it is drawn at 300 dpi and read by OCR. Words that were read with low confidence are marked.
If no OCR is available the page is reported as unreadable.

## 3. Embeddings

FastEmbed runs the ONNX version of `bge-small-en-v1.5` on the CPU. The model is about 130 MB and is downloaded once. Each passage gets 384 numbers, stored in
`document_chunks.embedding` together with the model's name. Vectors of another model are never compared. Running the indexing again changes only documents whose content,
model or cutting rules changed.

## 4. Hybrid search

| Step | Assistant (`rag/retrieval.py`) | Denial reasons (`denials/policy_search.py`) |
|---|---|---|
| 1. Who may see what | In SQL, before ranking: audience, plan, index state | The same, always with the notice owner's role and plan |
| 2. By meaning | Cosine similarity | Cosine similarity |
| 3. By words | PostgreSQL full text, all words | PostgreSQL full text, any word |
| 4. By identifier | – | Policy number or procedure code as a whole |
| 5. Together | Reciprocal Rank Fusion with k = 60 | The same, over three lists |
| 6. Dates | Not yet valid documents are left out, old versions are marked | Every version is judged against the relevant date and labelled |

Reciprocal Rank Fusion adds `1 / (60 + rank)` over the lists. It needs no common scale for the different scores. No model is trained, and no weights were tuned.

## 5. Is it evidence?

Similar text is not proof. For a denial reason, a passage counts only when a sentence in it states the rule that the reason relies on, for the same service or document,
in a version that applied on that date.

| Topic | How |
|---|---|
| Version | A newer version ends an older one without an end date. If both claim the date, neither is chosen and this is said |
| Relevant date | The date of service. If a request for care, medicine or authorization has none, the date of the notice. The basis is shown |
| Result | `SUFFICIENT_EVIDENCE`, `PARTIAL_EVIDENCE`, `INSUFFICIENT_EVIDENCE`, `CONFLICTING_EVIDENCE`, `OUTDATED_EVIDENCE`, `POLICY_NOT_FOUND`, `NEEDS_MANUAL_REVIEW` |
| What "sufficient" means | The notice and a plan rule say matching things. **It doesn't mean that the denial is right** |
| Assistant | The best passage must reach a similarity of 0.70. This value was set on the project's own questions |
| Traceability | Each source has document, version, section, page when there is one, and the quoted words. A missing page is shown as missing, never guessed |

## 6. Explanation

```mermaid
flowchart LR
  N[Notice] --> F["Facts, by rules<br/>each with basis and sources"]
  E[Evidence] --> F
  C[Claim record] --> F
  F --> W[Fixed wording in en, te, hi]
  W -. "off by default" .-> L[Reworded by a language model]
  L -. each sentence checked .-> K
  W --> K["Checks: reason, source, page, quote,<br/>number, date, promise, advice"]
  K --> O[Shown, shortened, or sent to a person]
```

- **What a model would get for rewording:** one sentence per fact with its values replaced by placeholders, and the quotes in a block marked as untrusted, with numbers, dates and codes replaced. It gets no tool.
- **Without a model** the same facts appear in fixed wording. This is the default and the only mode that was measured.
- **Why rewording is off:** in tests with planted mistakes, the checks caught 21 of 27 on the first set and only 7 of 15 on a new one.
- **Languages.** The wording exists in all three languages. Names, dates, codes and quotes from the notice stay in the original. Telugu and Hindi were read by an AI, not by a native speaker.
- **Assistant.** By default an answer is put together from quoted sentences. Every citation mark is checked against the passages of that question.

## 7. Results

One computer, scored by fixed rules, sets written within this project. First run unless noted.

| What | Set | Result | Limit |
|---|---|---|---|
| Reasons exactly right | 75 new notices | **26 of 75.** No wrong category; all others were called unclear and sent to a person | Shows that the rules don't handle new wording well |
| The same, older set | 60 notices | 55 of 60 | Too optimistic: the author of the rules wrote it |
| Search, used method | 55 questions | Recall@1 0.642, Recall@3 0.864, Recall@5 0.927, MRR 0.832 | Small set |
| Search by meaning alone | the same | Recall@5 0.891, MRR 0.847 | **No clear difference** to the combined search |
| Search by words alone | the same | Recall@5 0.752, MRR 0.624 | Clearly weaker |
| Citations found in their source | 24 notices | 173 of 173 | Shows that the quote exists, not that it is the best one |
| Statements without support | 24 notices | 1 of 209 | Judged by fixed labels |
| Notices without any problem | 24 notices | 20 of 24 | – |
| Follow-up questions as expected | 44 questions | 32 of 44 | Topics are fixed patterns |
| Values and quotes equal in Telugu and Hindi | 64 notices | 64 of 64 each | Says nothing about how good the language is |
| Assistant, expected behaviour | 48 questions, set `final_v3` | 43 of 48 | Second run after fixes; 40 before |

These numbers describe small synthetic sets. They aren't a measure of real healthcare performance.

**A tested idea, not built in:** training on the existing vectors would recognise more reasons (58 instead of 29 of 78 single reasons) but also gave 3 wrong categories. The team has to decide whether that is acceptable.

## 8. How to repeat it

From `backend/`:

```powershell
.\.venv\Scripts\python -m scripts.evaluate_denial_evidence --data denials_v3 --set test
.\.venv\Scripts\python -m scripts.evaluate_retrieval
.\.venv\Scripts\python -m scripts.evaluate_denial_explanations --data explanations_v2 --set test
```

Each script makes its own database and removes it afterwards. The sets, their fingerprints and the first results are in `backend/data/evaluation/`.
