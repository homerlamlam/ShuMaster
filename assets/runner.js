// Selection only creates a question. The report has no model or run entry point.
const forms = data.forms
let selected = null

function guidedRequest(preference) {
  return '请按 https://github.com/homerlamlam/ShuMaster 的 AGENTS.md 接着这次体检，比较开关 Skill 的效果。' +
    preference + '只追问缺少的信息。按实际需求查公开题库，说明覆盖缺口，展示题面、来源和推荐理由，允许增删、换题和保存。' +
    '先核对客户端、模型、推理强度、题数、两组作答及探针、预计用量和执行风险，等我明确确认才开跑。'
}

const mode = $('paper-mode')
const domain = $('paper-domain')
const target = $('paper-skill')
for (const d of data.domains) {
  domain.add(new Option(d.name + ' · ' + d.count + ' 题', d.id))
}
const skillNames = [...new Set(rows.map(r => r.benchmark_key).filter(Boolean))].sort()
target.add(new Option('让 Agent 核对名称', ''))
for (const name of skillNames) target.add(new Option(name, name))
$('open-bank').textContent = '浏览 ' + data.question_count + ' 道题和来源 ↗'

function benchPrompt() {
  if (!total) return '请帮我检查当前 AI 的 Skill 安装位置和扫描范围，并介绍怎样用薯大师选卷跑分。'
  const prefs = []
  if (mode.value === 'fixed') {
    prefs.push(selected ? '使用「' + selected.label + '」' + selected.id + ' 固定卷（' + selected.count + ' 题）。' : '请帮我选固定卷。')
  } else if (mode.value === 'saved') {
    prefs.push('先用 doctor.py saved 列出本机已存试卷，让我选一套原题复测。')
  } else {
    if (mode.value === 'domain') prefs.push('测试领域为' + data.domains.find(d => d.id === domain.value).name + '。')
    if (mode.value === 'skill') prefs.push(target.value ? '只测试 --skill ' + target.value + '，请核对唯一调用名。' : '请先问我要测哪个 Skill。')
    const need = $('paper-need').value.trim()
    if (need) prefs.push('任务描述为' + JSON.stringify(need) + '。')
    else if (mode.value === 'need') prefs.push('请先问我上次希望 AI 做什么、哪里需要返工。')
    const tier = $('paper-size').value
    prefs.push(tier ? '优先选' + tier + '版。' : '按相关性给轻量、中等、完全三档，不凑题。')
    if ($('paper-save').checked) prefs.push('定稿后请在本机保存试卷，告诉我复测编号。')
  }
  if (mode.value !== 'skill') prefs.push($('paper-scope').value === 'all'
    ? '开启组使用当前客户端全部可用 Skill。' : '请推荐 Skill 并让我勾选，也保留全量选项。')
  return guidedRequest(prefs.join(''))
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
  } else if (mode.value !== 'fixed') {
    $('suggestion').textContent = mode.value === 'saved' ? '回到原对话选择试卷，重新确认用量。' :
      '复制给 Agent 查看题面、来源和预估用量。确认前不会开跑。'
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
function syncPaper() {
  const fixed = mode.value === 'fixed'
  const reuse = mode.value === 'saved'
  $('domain-field').hidden = mode.value !== 'domain'
  $('target-field').hidden = mode.value !== 'skill'
  $('scope-field').hidden = mode.value === 'skill'
  for (const id of ['need-field', 'size-field', 'save-field']) $(id).hidden = fixed || reuse
  $('bench-dims').hidden = !fixed
  selectForm(null)
}
mode.onchange = syncPaper
$('paper-prefs').hidden = !total
syncPaper()
$('copy-bench').onclick = e => copyText(benchPrompt(), e.currentTarget)
