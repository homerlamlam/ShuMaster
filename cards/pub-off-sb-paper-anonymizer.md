---
agent:
  timeout_sec: 600
---

Please help me anonymize these papers `paper{1-3}.pdf`.

You should redact all information that could reveal authorship, including names, affiliations, and any other content that may leak author identities.

Information that need anonymization may include:
- Some paper may come from arXiv and those identifiers will likely leak the identities
- Some paper may include their accepted venues, those are also considered leakage  
- Some paper may have self-citations, it should be fine if we have successfully redacted all other author info

Save the redacted pdfs to `redacted/paper{1-3}.pdf`.
Final delivery: redacted. Keep original inputs unless asked to move them. Do not leave other files.

<!-- Upstream: OFF SB:paper-anonymizer | https://github.com/benchflow-ai/skillsbench/blob/55bfe693f2a19f6b2f29aca3f54fe98b9d994668/tasks/paper-anonymizer/task.md -->
