# Fuzzing and testing

Every kind of fuzzing this project uses, what each one is called, and where it lives.

## The labels

| Label | Meaning |
|---|---|
| **Black-box** | The fuzzer sees only inputs and outputs. It knows nothing about the code and gets no feedback from it. |
| **Gray-box** | The fuzzer gets light feedback from inside the program, usually which lines or branches an input reached. |
| **White-box** | The fuzzer reads the source and solves for inputs that take chosen paths (symbolic or concolic execution). |
| **Mutation-based** | New inputs are made by changing existing ones: flipping bits, cutting, splicing. |
| **Generation-based** | New inputs are built from a description of the format: a grammar, a schema, or a typed generator. |
| **Structure-aware** | Generation or mutation that keeps the input shaped like the real format, so it gets past the first parser check. |
| **Coverage-guided** | An input that reaches new code is kept and mutated further. This is how gray-box fuzzing is usually done. |
| **Property-based** | Check a rule that must always hold (for example "a rating is a half star or None") on many generated inputs. |
| **Metamorphic** | Check how the output changes when the input is changed in a known way (for example "importing twice equals importing once"). |

## What is used here

| Where | Tool | Labels | Target |
|---|---|---|---|
| `src/ledger/tests/test_fuzz.py` `RatingProperties` | Hypothesis | generation-based, property-based, black-box | rating parsing and score mapping |
| `src/ledger/tests/test_fuzz.py` `ImportFuzz` | Hypothesis | generation-based, structure-aware, black-box | JSONL and Markdown import of garbage and wrong shapes: must raise `ValueError` and change nothing |
| `src/ledger/tests/test_fuzz_target.py` | unit test | seed corpus replay (regression) | the Atheris target, run on fixed seeds in every CI run |
| `fuzz/fuzz_ledger.py` | Atheris (libFuzzer) | **coverage-guided, mutation-based, gray-box** | the ledger parsers on raw bytes |
| `fuzz/fuzz_listens.py` | Atheris (libFuzzer) | **coverage-guided, gray-box**; even first byte: mutation-based on raw bytes, odd: generation-based and structure-aware (a record built from the real field names) | the listen parsers and file importer |
| `src/listens/tests/test_fuzz.py` `ParserFuzz` | Hypothesis | generation-based, structure-aware, no coverage feedback | the ListenBrainz, Spotify and Last.fm record parsers |
| `src/listens/tests/test_fuzz.py` `ImporterFuzz` | Hypothesis | generation-based, black-box | the file importer: random bytes, and valid JSON of the wrong shape |
| `src/listens/tests/test_fuzz.py` `EndpointFuzz` | Hypothesis through the Django test client | generation-based, black-box, over HTTP (API fuzzing) | `POST /1/submit-listens`: any body gets 200 or 400, never 500 |
| `src/listens/tests/test_fuzz.py` `DedupeProperties` | Hypothesis | property-based, metamorphic | recording the same listens twice leaves the count unchanged |

The Hypothesis tests run in the normal test suite on every pull request. The Atheris harnesses run by hand, for a bounded time:

```bash
pip install atheris
DJANGO_SETTINGS_MODULE=config.settings python fuzz/fuzz_ledger.py -max_total_time=60
DJANGO_SETTINGS_MODULE=config.settings python fuzz/fuzz_listens.py -max_total_time=60
```

Any exception other than a clean `ValueError` is a finding.

## What is not used, and why

- **White-box fuzzing (symbolic or concolic execution).** Not used. The parsers are small and the gray-box and property tests already reach their branches. CrossHair would be the Python tool if that changes.
- **Differential fuzzing** (compare two implementations on the same input). Not used: there is no second implementation of the formats to compare against.
- **Protocol fuzzing of a real client.** Navidrome was checked once against the submit endpoint as a real client (a black-box integration check, not a fuzz run).
- **OSS-Fuzz.** Not at this project's size.

## Latest runs

Run on 14-12-2026 with coverage instrumentation on, no crashes in either: `fuzz_ledger.py` 7,790,146 runs in 61 seconds; `fuzz_listens.py` 1,158,692 runs in 121 seconds (corpus grew to 85 inputs, so the feedback was working).

## Honest notes

- Until version 0.3.0 the Atheris harness for the ledger was started without `atheris.instrument_imports()`, so it received no coverage feedback and was a blind mutation fuzzer, not a coverage-guided one. Both harnesses now instrument the project's own modules; run them again before relying on the earlier "9 million clean runs" figure.
- The first real finding came from this work: `parse_rating("NaN")` raised an unhandled error. It is fixed and has a regression test.
- The listen parsers are written so that a record of the wrong shape raises `ValueError` (and the endpoint answers 400) instead of crashing; the fuzz tests above are what check it.

The generated code reference is at [medialedger.darthdemono.com/reference](https://medialedger.darthdemono.com/reference/).
