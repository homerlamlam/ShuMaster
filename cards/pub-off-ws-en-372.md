---
agent:
  timeout_sec: 600
---

Organize the 'temp_document_*.txt' files in the /Desktop/Logistics Management/Temporary Files/Pending/ directory. Read the 'status' and 'number' in the contents of each file, rename the files to the format '[status]_[number].txt' and move them to the newly created 'temp_pending' folder. Finally, a 'Renaming_Log.txt' is generated to record the operation results.
Use the work directory as your desktop and root.
Use pending, in_progress, awaiting_approval for Pending Processing, In Progress, Pending Approval. Use temp_pending at root. Log each old/new filename pair on a line, start time and final total, success, failed counts.
Final delivery: Renaming_Log.txt. Keep original inputs unless asked to move them. Do not leave other files.

<!-- Upstream: OFF WS:en/372 | https://huggingface.co/datasets/Workspace-Bench/Workspace-Bench/blob/3491f9eb611eaf3bd6753048d94e0e049c07ad30/task_clean_en/372/metadata.json -->
