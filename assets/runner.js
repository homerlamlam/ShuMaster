// Read-only guide. Never send scan data or issue run requests.
const benchPrompt = stats.entries
 ? '我想测测这些 Skill 的实际效果，请用薯大师帮我选一套合适的体检卷，先告诉我题数和预计用量，别直接开跑。'
 : '帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍一下怎样用薯大师选卷跑分。'
$('suggestion').textContent = stats.entries
 ? '静态体检只看“装没装、看没看到、读没读过”。回原对话发一句：“' + benchPrompt + '”'
 : '回原对话发一句：“' + benchPrompt + '”'
if($('copy-bench'))$('copy-bench').onclick=()=>copyText(benchPrompt,$('copy-bench'))
