// Read-only guide. Never send scan data or issue run requests.
const benchPrompt = stats.entries
 ? '我想实测已装 Skill 的实际效果，我平时主要做【填你的主要工作，如表格/视频/写代码】，请用薯大师帮我选一套合适的跑分卷，先告诉我题数和预计用量，确认后再开跑。'
 : '请帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍怎样用薯大师选卷跑分。'
$('suggestion').textContent = stats.entries
 ? '回原对话让 AI 帮我选卷做开关对照跑分（先报用量，确认后才开始）。'
 : '回原对话让 AI 帮我选卷或检查 Skill 安装范围。'
for(const id of ['copy-bench','hero-copy-bench']){
 const btn=$(id)
 if(btn)btn.onclick=()=>copyText(benchPrompt,btn)
}
