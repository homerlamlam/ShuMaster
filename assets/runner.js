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

function fmtTokens(n) {
  if (!n) return ''
  return n >= 10000 ? '约 ' + Math.round(n / 10000) + ' 万 Tokens' : '约 ' + count(n) + ' Tokens'
}

function selectForm(form) {
  selected = selected === form ? null : form
  for (const b of $('bench-dims').querySelectorAll('button')) {
    b.setAttribute('aria-pressed', String(b.dataset.dim === selected?.id))
  }
  if (!total) {
    $('suggestion').textContent = '回原对话让 AI 帮我选卷或检查 Skill 安装范围。'
  } else if (selected) {
    const bits = [selected.count + ' 题，开关共 ' + (2 * selected.count) + ' 次作答，另有 2 次探针。']
    if (selected.est_minutes) bits.push('串行约 ' + selected.est_minutes + ' 分钟')
    if (selected.est_tokens_median) bits.push(fmtTokens(selected.est_tokens_median))
    bits.push(selected.needs_media ? '需 FFmpeg' : '无需 FFmpeg')
    if (selected.needs_network) bits.push('含 2 题联网')
    const label = bits.shift()
    $('suggestion').replaceChildren()
    add($('suggestion'),'b',selected.label + '（' + selected.id + '）')
    add($('suggestion'),'span',label)
    add($('suggestion'),'span',bits.join('，') + '。')
  } else {
    $('suggestion').textContent = '任选一个场景或领域，或回原对话说「帮我选卷」。先报用量，确认后再跑。'
  }
  $('copy-bench').title = selected ? '复制 ' + selected.id + ' 跑分请求' : '复制问 AI 跑分'
}
for (const [group, title] of [['quick','常用场景'],['domain','领域试卷']]) {
  add($('bench-dims'), 'h3', title)
  for (const form of forms.filter(f => f.group === group)) {
    const b = button($('bench-dims'),'',() => selectForm(form),'dim-chip' + (group === 'quick' ? ' quick-chip' : ''))
    add(b,'span',form.label)
    add(b,'small',form.count + ' 题' + (form.est_minutes ? ' / 约 ' + form.est_minutes + ' 分钟' : ''))
    b.dataset.dim = form.id
    b.title = form.id + (form.est_tokens_median ? ' · ' + fmtTokens(form.est_tokens_median) : '')
    b.disabled = !total
  }
}
selectForm(null)
$('copy-bench').onclick = e => copyText(benchPrompt(), e.currentTarget)
