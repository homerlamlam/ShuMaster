// Read-only guide. Never send scan data or issue run requests.
const BENCH_FORMS = [
 { id: 'sci', label: '自然科学', count: 6 },
 { id: 'med', label: '媒体与内容制作', count: 9 },
 { id: 'sec', label: '网络安全', count: 13 },
 { id: 'ind', label: '工业与物理系统', count: 18 },
 { id: 'fin', label: '金融与经济', count: 18 },
 { id: 'off', label: '办公与白领工作', count: 29 },
 { id: 'dev', label: '软件工程', count: 7 },
 { id: 'mat', label: '数学与运筹学', count: 15 },
 { id: 'domains-all', label: '全部八领域', count: 115 }
]
let selectedForm = ''

function buildBenchPrompt() {
 if (!stats.entries) {
  return '请帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍怎样用薯大师选卷跑分。'
 }
 const picked = BENCH_FORMS.find(d => d.id === selectedForm)
 if (picked) {
  if (picked.id === 'domains-all') {
   return '我想实测已装 Skill 的实际效果，想跑一次薯大师的 domains-all 八领域公开全卷（' + picked.count + ' 题，覆盖全部 8 个领域）。请先帮我核对客户端、模型、配置、题数和预计用量，确认后再开跑。'
  }
  return '我想实测已装 Skill 的实际效果，我平时主要做「' + picked.label + '」，想跑薯大师的 ' + picked.id + ' 公开领域卷（' + picked.count + ' 题）。请先帮我核对客户端、模型、配置、题数和预计用量，确认后再开跑。'
 }
 return '我想实测已装 Skill 的实际效果，请用薯大师帮我选一套合适的公开跑分卷（如极速体检 screen 3 题，或从八领域公开卷：' + BENCH_FORMS.map(d => d.label + ' ' + d.id).join(' / ') + ' 中选一套），先告诉我题数、配置和预计用量，确认后再开跑。'
}

function syncBenchUI() {
 const picked = BENCH_FORMS.find(d => d.id === selectedForm)
 if ($('suggestion')) {
  $('suggestion').textContent = !stats.entries
   ? '回原对话让 AI 帮我选卷或检查 Skill 安装范围。'
   : (picked
    ? '已选：' + picked.label + '（' + picked.id + ' · ' + picked.count + ' 题）· 回原对话让 AI 帮我选卷确认后开跑。'
    : '可在上方任选一个领域或完整八领域全卷，回原对话让 AI 帮我选卷跑分（先报用量，确认后才开始）。')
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
