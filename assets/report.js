// Shared primitives and the visible overview. Untrusted text never enters markup.
const $ = id => document.getElementById(id)
const data = JSON.parse($('audit-data').textContent)
$('audit-data').remove()
const {rows, summary: stats, history = {}, plugins = {}, directory = {}, overlap_groups: overlaps = [], optimization = {}} = data
const current = data.schema >= 2
const agentLabel = directory.label || '当前客户端'
const isCodex = directory.agent === 'Codex'
// The legacy budget and token estimates come exclusively from the Codex collector.
const budget = isCodex ? data.budget || {} : {}
const optActions = current ? optimization.actions || [] : []
const optSavings = isCodex ? optimization.token_savings || {} : {}
const byGroup = stats.grouped || {}
const total = rows.length
const count = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
const agentVisibility = r => r.visibility_by_client?.[directory.agent] ??
  (isCodex && r.desktop ? r.visibility || '可见' : '未知')
const nameOnly = r => agentVisibility(r) === '去简介可见'
const agentListed = r => agentVisibility(r) === '可见' || nameOnly(r)
const hasNamesOnly = directory.has_snapshot && rows.some(nameOnly)
const longNote = issue => issue.startsWith('简介偏长')
const fileIssue = r => Array.isArray(r.issue_codes) ? r.issue_codes.some(c => c !== 'long_description') : (r.issues || []).some(issue => !longNote(issue))
const longDescription = r => Array.isArray(r.issue_codes) ? r.issue_codes.includes('long_description') : (r.issues || []).some(longNote)
const duplicate = r => r.copies > 1 || r.namesakes > 1
const problem = r => fileIssue(r) || duplicate(r)
const stale = r => current && r.suggestion === '可停用观察'
const attention = r => stale(r) || problem(r)
const staleRows = rows.filter(stale)
const problemRows = rows.filter(problem)
const longRows = rows.filter(r => longDescription(r) && !problem(r))
const unusedPlugins = current ? data.unused_plugins || [] : []
const limited = current && directory.overflow_confirmed === true
const hostTokens = directory.used_tokens
const hostChars = directory.used_chars
const capacityChars = directory.budget_chars
const listed = stats.listed ?? ((stats.visible || 0) + (stats.no_desc || 0))
const estimated = isCodex ? budget.estimated_full_tokens || data.visibility?.codex?.estimated_full_tokens || 0 : 0
const capacity = directory.budget_tokens
const canClean = staleRows.length + unusedPlugins.length > 0

function add(parent, tag, value = '', cls = '') {
  const node = document.createElement(tag)
  if (value !== '' && value != null) node.textContent = value
  if (cls) node.className = cls
  parent.append(node)
  return node
}

function svg(tag, attributes) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag)
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
  return node
}

function icon(name) {
  const node = svg('svg', {class:'icon', 'aria-hidden':'true'})
  node.append(svg('use', {href:'#i-' + name}))
  return node
}

function button(parent, label, action, cls = 'btn sm', symbol) {
  const node = add(parent, 'button', label, cls)
  if (symbol) node.prepend(icon(symbol))
  node.onclick = action
  return node
}

function reveal(node) {
  node.focus({preventScroll:true})
  node.scrollIntoView({block:'start', behavior:'instant'})
}

function overlapScope(group) {
  const {members} = group
  if (members.every(r => r.group === '系统')) return '系统内置'
  if (members.every(r => r.group === '插件' && r.plugin === members[0].plugin)) {
    return '随插件 ' + members[0].plugin + ' 管理'
  }
  return ''
}

let noticeTimer, copySequence = 0
function notify(message) {
  const node = $('notice')
  clearTimeout(noticeTimer)
  node.hidden = false
  node.textContent = message
  noticeTimer = setTimeout(() => { node.hidden = true }, 1800)
}

let copySource
function closeManual() {
  $('manual').hidden = true
  $('manual').querySelector('textarea').value = ''
  if (copySource?.isConnected) copySource.focus({preventScroll:true})
  copySource = null
}
$('close-manual').onclick = closeManual

async function copyText(text, source) {
  const sequence = ++copySequence
  if (!$('manual').hidden) closeManual()
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    if (sequence !== copySequence) return
    const field = $('manual').querySelector('textarea')
    copySource = source
    $('manual').hidden = false
    field.value = text
    field.focus({preventScroll:true})
    field.select()
    let copied = false
    try { copied = document.execCommand('copy') } catch {}
    if (!copied) return
    closeManual()
  }
  if (sequence === copySequence) notify('已复制，回原对话粘贴')
}

function copyButton(parent, prompt, label = '复制问 AI', cls = 'btn sm') {
  if (data.sanitized) return
  return button(parent, label, e => copyText(prompt(), e.currentTarget), cls, 'copy')
}

function cleanupPrompt() {
  const lines = ['请先核对以下候选项的用途、使用证据和恢复方式。先列完整方案，等我确认后再批量停用或卸载，未经确认请勿改动文件。']
  if (unusedPlugins.length) lines.push('暂无使用记录的插件（整体管理，勿单删内部文件） ' + unusedPlugins.map(p => p.plugin).join('、'))
  if (staleRows.length) lines.push('长期无记录的个人 Skill（可先移出两周观察） ' + staleRows.map(r => r.name).join('、'))
  return lines.join('\n')
}

function headline() {
  const title = $('verdict')
  if (!total) {
    title.textContent = '未发现 Skill'
    $('summary').textContent = '请在原对话确认安装路径或指定项目目录。'
  } else {
    add(title, 'strong', count(total))
    title.append(' 个 Skill 条目')
    const sources = ['个人','项目','插件','系统'].filter(k => k !== '项目' || byGroup[k])
    for (const key of sources) {
      const group = add($('summary'), 'span', key + ' ')
      add(group, 'b', count(byGroup[key] || 0))
    }
    if (current && optSavings.known && optSavings.total > 0) add($('summary'), 'span', '预计可省 ' + count(optSavings.total) + ' Tokens', 'opt-pill')
  }
  const actions = $('batch-clean')
  if (total) {
    button(actions, '浏览全部清单', () => openList(), 'btn primary', 'layer')
  } else {
    copyButton(actions, () => '请帮我核对当前 AI 的 Skill 安装路径和扫描范围，如需扫描项目请先确认 --workspace 路径。', '复制排查请求', 'btn primary')
  }
}

function coverageSummary() {
  const panel = $('radar')
  for (const [name, c] of Object.entries(data.clients || {})) {
    const coverage = history.coverage?.[name]
    const partial = coverage?.state === 'partial' || c.errors || c.unsupported || coverage?.unresolved
    add(panel,'span',name + ' · ' + (partial ? '部分缺失' : c.scanned ? c.scanned + ' 份' : '未获得'),
      partial ? 'partial' : c.scanned ? 'present' : 'absent')
  }
  const missing = panel.querySelectorAll('.absent').length
  const partial = panel.querySelectorAll('.partial').length
  const label = [missing && missing + ' 端未获取', partial && partial + ' 端部分缺失'].filter(Boolean)
  $('coverage-toggle').querySelector('span').textContent = label.join('，') || '查看详情'
}

function metric(symbol, label, main, unit, segments, scale, action, warning = false, limit = 0) {
  const cell = add($('diag-bars'), 'button', '', 'metric metric-' + symbol)
  cell.onclick = action
  const heading = add(cell, 'span', label, 'metric-title')
  heading.prepend(icon(symbol))
  heading.append(icon('arrow'))
  const value = add(cell, 'span', '', 'metric-value')
  add(value, 'b', main, warning ? 'emphasis' : '')
  if (unit) add(value, 'span', unit)
  const track = add(cell, 'span', '', 'metric-track')
  const legend = add(cell, 'span', '', 'legend')
  for (const [name, amount, color] of segments) {
    if (!amount) continue
    const segment = add(track, 'span', '', color)
    segment.style.width = Math.min(100, 100 * amount / scale) + '%'
    if (name) add(legend, 'span', name + ' ' + count(amount), color)
  }
  if (limit && limit < scale) add(track, 'i').style.left = 100 * limit / scale + '%'
  if (!legend.children.length) legend.textContent = '未获得会话清单'
}

function directorySnapshot() {
  if (!directory.has_snapshot) return directory.note
  const parts = []
  if (directory.date) parts.push(directory.date)
  if (directory.catalog_rows != null) parts.push('清单 ' + count(directory.catalog_rows) + ' 项')
  if (directory.listed != null) parts.push('匹配 ' + count(directory.listed) + ' 项')
  return parts.join(' · ') || '已获得清单'
}

function directoryCard() {
  const measured = hostTokens ?? hostChars
  const matched = directory.listed
  const value = measured ?? matched ?? directory.catalog_rows
  const unit = hostTokens != null ? 'Tokens' : hostChars != null ? '字符' :
    matched != null ? '项匹配' : directory.catalog_rows != null ? '项' : ''
  const title = (directory.agent ? agentLabel + ' ' : '') + '本机目录'
  const empty = !directory.agent ? '来源未知' : directory.has_snapshot ? '用量未知' : '未获清单'
  metric('budget', title, value == null ? empty : count(value), unit,
    [], 1, () => openSection('budget'), limited)
  const cell = $('diag-bars').lastElementChild
  cell.querySelector('.metric-track').hidden = true
  const legend = cell.querySelector('.legend')
  if (measured != null || capacity != null || capacityChars != null) {
    legend.textContent = '多来源共享预算 ' + (capacity != null ? count(capacity) + ' Tokens' : capacityChars != null ? count(capacityChars) + ' 字符' : '未知')
    add(legend, 'small', directory.current ? '口径不同，无法推算占用率' : '历史快照，仅供参考')
  } else if (directory.has_snapshot) {
    legend.textContent = directory.date ? '清单日期 ' + directory.date : '清单日期未知'
    add(legend, 'small', directory.current ? '未获得目录用量与预算' : '历史快照，仅供参考')
  } else {
    legend.textContent = directory.candidates == null ? directory.note : '适用候选 ' + count(directory.candidates) + ' 项'
    if (directory.recent != null) add(legend, 'small', '近 30 天有记录 ' + count(directory.recent) + ' 项')
  }
}

function overview() {
  if (!total) return
  $('overview-panel').hidden = false
  const unknown = stats.visibility_unknown === total
  const unit = '/ ' + count(total)
  metric('eye', '清单匹配', unknown ? '未知' : count(listed), unknown ? '' : unit, [
    ['已列出',stats.visible,'mint'],['仅名称',stats.no_desc,'sun'],
    ['未匹配',stats.not_in_snapshot,'gray'],['未知',stats.visibility_unknown,'gray']
  ],total,() => openList(unknown ? '' : 'visible'), limited)
  metric('activity','有使用证据',count(stats.used),unit,[
    ['近 30 天',stats.recent,'blue'],['其余记录',stats.used - stats.recent,'sky'],
    ['线索',stats.leads,'sun'],['未匹配',stats.no_trace,'gray'],['未知',stats.usage_unknown,'unknown']
  ],total,() => openList('read'))
  if (current || directory.has_snapshot) directoryCard()
  else {
    metric('layer','来源构成',count(total),'个 Skill',[
      ['个人',byGroup['个人'],'mint'],['项目',byGroup['项目'],'sun'],
      ['插件',byGroup['插件'],'blue'],['系统',byGroup['系统'],'gray']
    ],total,() => openList())
  }
  coverageSummary()
}

function diagnostics() {
  const box = $('diagnostics')
  function check(title, value, action, tone) {
    const b = button(box, title, action, 'health-check')
    add(b,'span',value,'pill ' + tone)
    b.append(icon('open'))
  }
  const unknown = stats.visibility_unknown === total
  check('清单匹配',unknown ? '未获清单' : listed + ' 项',
    () => openList(unknown ? '' : 'visible'),unknown ? '' : 'good')
  check('文件异常与冲突',problemRows.length + ' 项',() => problemRows.length ? openSection('problem') : openList('issues'),problemRows.length ? 'warn' : 'good')
  check('长期无记录',staleRows.length + ' 项',() => openList('disable'),staleRows.length ? 'warn' : 'good')
  check('待核对插件',unusedPlugins.length + ' 个',() => {
    if (unusedPlugins.length) return openSection('plugins')
    setTab('plugins')
    reveal($('tab-plugins'))
  },unusedPlugins.length ? 'warn' : 'good')
  const coverage = $('coverage-toggle')
  coverage.onclick = () => {
    box.hidden = !box.hidden
    coverage.setAttribute('aria-expanded', String(!box.hidden))
    $('overview-panel').classList.toggle('expanded', !box.hidden)
  }
}

function methodology() {
  const body = $('method-body')
  const scope = data.sanitized
    ? '脱敏导出版本。已隐藏路径和简介，仍含 Skill 和插件名称、记录日期与使用次数，外发前请核对。'
    : '外发前请用 doctor.py export-safe 脱敏。'
  if (data.sanitized) $('query').placeholder = '搜索名称、插件或客户端'
  add(body, 'p', '含个人、共享、内置和插件目录，指定 --workspace 时包含项目。相同真实路径已去重。' + scope)
  add(body, 'p', [stats.unique_names + ' 个不同名称', stats.duplicate_groups + ' 组重复',
    '扫描 ' + history.logs + ' 份日志', '排除 ' + history.excluded + ' 份',
    '异常 ' + history.errors].join(' · '))
  if (directory.agent) add(body, 'p', directory.has_snapshot
    ? agentLabel + ' · ' + directorySnapshot() : directory.note)
  if (isCodex && history.codex_sessions) add(body, 'p', history.codex_sessions + ' 个 ' + agentLabel +
    ' 会话' + (history.earliest_codex ? '（自 ' + history.earliest_codex + ' 起）' : ''))
  const clients = Object.entries(data.clients || {}).map(([k, c]) =>
    k + ' ' + c.scanned + ' 份' + (c.excluded ? '，排除 ' + c.excluded : '') + (c.errors ? '，异常 ' + c.errors : ''))
  add(body, 'p', clients.join(' · '))
  add(body, 'p', current ? '近 30 天按本地自然日、客户端与会话去重。未支持文件 ' + (history.unsupported || 0) + ' 份，未归属事件 ' + (history.unresolved_events || 0) + ' 条。未覆盖的客户端不能据此判为未使用。' : '旧版口径。请重新体检后再决定是否整理。')
  for (const [client, v] of Object.entries(history.coverage || {})) {
    if (v.first) add(body, 'p', client + ' · 观察日期 ' + v.first + ' 至 ' + v.latest + '，仅代表有日期的样本。')
  }
  const date = (data.sanitized ? '已脱敏 · ' : '') + (data.date || '')
  $('date').textContent = date
  $('mobile-date').textContent = date
}

function dismissGlossary(e) {
  if (!$('glossary').contains(e.target)) $('glossary').open = false
}
document.addEventListener('click', dismissGlossary)
document.addEventListener('focusin', dismissGlossary)
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return
  if (!$('manual').hidden) closeManual()
  else if ($('glossary').open) {
    $('glossary').open = false
    $('glossary').querySelector('summary').focus()
  }
})

for (const [key, available, label] of [
  ['truncated', hasNamesOnly, agentLabel + ' 仅显示名称'],
  ['desktop', directory.has_snapshot, agentLabel + ' 最近清单已列出']
]) {
  const option = $('usage').querySelector('[value="' + key + '"]')
  if (available) option.textContent = label
  else option.remove()
}
headline()
overview()
diagnostics()
methodology()
