// Read-only guide. Never send scan data or issue run requests.
const BENCH_FORMS = [
 { id: 'sheets', label: 'Excel 与数据处理', count: 4 },
 { id: 'office', label: '文档与演示', count: 3 },
 { id: 'code', label: '编程与算法', count: 2 },
 { id: 'finance', label: '金融与经济分析', count: 6 },
 { id: 'science', label: '科学数据分析', count: 3 },
 { id: 'design', label: '工程设计与检测', count: 3 },
 { id: 'energy', label: '能源与控制', count: 5 },
 { id: 'operations', label: '排产与调度', count: 3 },
 { id: 'video-screen', label: '视频剪辑', count: 3 }
]
let selectedForm = ''

function buildBenchPrompt() {
 if (!stats.entries) {
  return '请帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍怎样用薯大师选卷跑分。'
 }
 const picked = BENCH_FORMS.find(d => d.id === selectedForm)
 if (picked) {
  return '我想实测已装 Skill 的实际效果，我平时主要做「' + picked.label + '」，想跑薯大师的 ' + picked.id + ' 专项卷（' + picked.count + ' 题）。请先帮我核对客户端、模型、配置、题数和预计用量，确认后再开跑。'
 }
 return '我想实测已装 Skill 的实际效果，请用薯大师帮我选一套合适的核心跑分卷（如极速体检 screen 3 题，或按场景从 ' + BENCH_FORMS.map(d => d.label + ' ' + d.id).join(' / ') + ' 中选一套），先告诉我题数、配置和预计用量，确认后再开跑。'
}

function syncBenchUI() {
 const picked = BENCH_FORMS.find(d => d.id === selectedForm)
 if ($('suggestion')) {
  $('suggestion').textContent = !stats.entries
   ? '回原对话让 AI 帮我选卷或检查 Skill 安装范围。'
   : (picked
    ? '已选：' + picked.label + '（' + picked.id + ' · ' + picked.count + ' 题）· 回原对话让 AI 帮我选卷确认后开跑。'
    : '可在上方任选一个场景，或直接回原对话让 AI 帮我选卷跑分（先报用量，确认后才开始）。')
 }
 const btnLabel = picked ? '复制问 AI 跑分（' + picked.id + '）' : '复制问 AI 跑分'
 for (const id of ['copy-bench', 'hero-copy-bench']) {
  const btn = $(id)
  if (btn && !btn.classList.contains('copied')) btn.textContent = btnLabel
  if (btn) btn.dataset.orig = btnLabel
 }
}

const dimHost = $('bench-dims')
if (dimHost) {
 const chips = []
 for (const d of BENCH_FORMS) {
  const chip = add(dimHost, 'button', d.label, 'dim-chip')
  chip.type = 'button'
  chip.dataset.dim = d.id
  chip.setAttribute('aria-pressed', 'false')
  chip.onclick = () => {
   selectedForm = selectedForm === d.id ? '' : d.id
   for (const c of chips) {
    const on = c.dataset.dim === selectedForm
    c.classList.toggle('on', on)
    c.setAttribute('aria-pressed', on ? 'true' : 'false')
   }
   syncBenchUI()
  }
  chips.push(chip)
 }
}
syncBenchUI()
for (const id of ['copy-bench', 'hero-copy-bench']) {
 const btn = $(id)
 if (btn) btn.onclick = () => copyText(buildBenchPrompt(), btn)
}
