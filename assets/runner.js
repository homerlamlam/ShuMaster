// Read-only guide. Never send scan data or issue run requests.
$('suggestion').textContent = stats.entries
 ? '“'+(stats.duplicate_groups?'哪些 Skill 可能重复？':'我最近常用哪些 Skill？')+'” 或 “帮我选一套体检卷，先告诉我用量。”'
 : '“帮我检查当前 AI 的 Skill 安装位置和扫描范围。”'
