// Selection only creates a question. The report has no model or run entry point.
const forms = data.forms
let selected = null

function benchPrompt() {
  if (!total) return '请帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍怎样用薯大师选卷跑分。'
  const preference = selected
    ? '想跑「' + selected.label + '」' + selected.id + ' 公开卷（' + selected.count + ' 题）。'
    : '请从极速体检 screen（3 题）和八领域公开卷中帮我选一套。'
  return '我想用薯大师比较开关 Skill 的实际效果。' + preference +
    '请先核对客户端、模型、推理强度、题数、两组作答及探针、预计用量和本机执行风险，确认后再开跑。'
}

function selectForm(form) {
  selected = selected === form ? null : form
  for (const b of $('bench-dims').children) {
    b.setAttribute('aria-pressed', String(b.dataset.dim === selected?.id))
  }
  $('suggestion').textContent = !total
    ? '回原对话让 AI 帮我选卷或检查 Skill 安装范围。'
    : selected
      ? selected.label + '（' + selected.id + '） · ' + selected.count + ' 题，开关两组共 ' + (2 * selected.count) + ' 次作答，另加 2 次探针。'
      : '任选一个领域，或回原对话说「帮我选卷」。先报用量，确认后再跑。'
  $('copy-bench').title = selected ? '复制 ' + selected.id + ' 跑分请求' : '复制问 AI 跑分'
}
for (const form of forms) {
  const b = button($('bench-dims'),form.label,() => selectForm(form),'dim-chip')
  b.dataset.dim = form.id
  b.title = form.id + ' · ' + form.count + ' 题'
  b.disabled = !total
}
selectForm(null)
$('copy-bench').onclick = e => copyText(benchPrompt(), e.currentTarget)
