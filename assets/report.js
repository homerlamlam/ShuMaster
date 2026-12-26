// Shared primitives and the visible overview. Untrusted text never enters markup.
const $ = id => document.getElementById(id)
const data = JSON.parse($('audit-data').textContent)
$('audit-data').remove()
const {rows, summary: stats, history = {}, plugins = {}, budget = {}, overlap_groups: overlaps = [], optimization = {}} = data
const optActions = optimization.actions || []
const optSavings = optimization.token_savings || {}
const codex = data.visibility?.codex || {}
const byGroup = stats.grouped || {}
const total = rows.length
const count = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
const visibilityIssue = r => r.visibility === '被截断' || r.visibility === '去简介可见'
const longNote = issue => issue.startsWith('简介偏长')
const fileIssue = r => Array.isArray(r.issue_codes) ? r.issue_codes.some(c => c !== 'long_description') : (r.issues || []).some(issue => !longNote(issue))
const longDescription = r => Array.isArray(r.issue_codes) ? r.issue_codes.includes('long_description') : (r.issues || []).some(longNote)
const duplicate = r => r.copies > 1 || r.namesakes > 1
const problem = r => fileIssue(r) || duplicate(r)
const stale = r => r.suggestion === '可停用观察'
const attention = r => visibilityIssue(r) || stale(r) || r.suggestion === '需先修可见性' || problem(r)
const staleRows = rows.filter(stale)
const problemRows = rows.filter(problem)
const longRows = rows.filter(r => longDescription(r) && !problem(r))
const candidates = budget.recovery_plan?.candidate_plugins || []
const unusedPlugins = data.unused_plugins?.length ? data.unused_plugins : candidates
const hidden = (stats.truncated || 0) + (stats.no_desc || 0)
const limited = codex.omit_descriptions === true || hidden > 0
const estimated = budget.estimated_full_tokens || codex.estimated_full_tokens || 0
const capacity = budget.budget_tokens ?? codex.budget_tokens ?? null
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
  return button(parent, label, e => copyText(prompt(), e.currentTarget), cls, 'copy')
}

function cleanupPrompt() {
  const lines = ['请先核对以下候选项的用途、使用证据和恢复方式。先列完整方案，等我确认后再批量停用或卸载，未经确认请勿改动文件。']
  if (unusedPlugins.length) lines.push('暂无使用记录的插件（整体管理，勿单删内部文件） ' + unusedPlugins.map(p => p.plugin).join('、'))
  if (staleRows.length) lines.push('长期未用的个人 Skill（可先移出两周观察） ' + staleRows.map(r => r.name).join('、'))
  return lines.join('\n')
}

function grade() {
  if (!total) return ['—','未扫描']
  if (limited && (stats.truncated || (capacity && estimated / capacity >= 5))) return ['D','严重超载']
  if (limited) return ['C','需精简']
  if (problemRows.length || canClean || overlaps.some(g => !overlapScope(g))) return ['B','可整理']
  return ['A','清爽']
}

function headline() {
  const [letter, label] = grade()
  const badge = $('grade-badge')
  badge.hidden = !total
  badge.setAttribute('aria-label', '体检评级 ' + letter + ' ' + label + '，五维轮廓与体检状态')
  $('grade-letter').textContent = letter
  $('grade-sub').textContent = label
  const title = $('verdict')
  if (!total) {
    title.textContent = '未发现 Skill'
    $('summary').textContent = '请在原对话确认安装路径或指定项目目录。'
  } else {
    add(title, 'strong', count(total))
    title.append(' 个 Skill')
    const sources = ['个人','项目','插件','系统'].filter(k => k !== '项目' || byGroup[k])
    for (const key of sources) add($('summary'), 'span', key + ' ' + count(byGroup[key] || 0))
    if (optSavings.total > 0) add($('summary'), 'span', '预计可省 ' + count(optSavings.total) + ' Tokens', 'opt-pill')
  }
  const actions = $('batch-clean')
  if (limited) {
    button(actions, hidden ? '查看受影响的 ' + count(hidden) + ' 项' : '查看目录超限建议',
      () => hidden ? openList('truncated') : openSection('visibility'), 'btn primary', 'eye')
  } else if (canClean) {
    const copy = copyButton(actions, cleanupPrompt, '复制整理清单', 'btn primary')
    copy.title = '一键复制给 AI 批量停用/卸载，确认后再执行'
  } else if (total) {
    button(actions, '浏览全部清单', () => openList(), 'btn primary', 'layer')
  } else {
    copyButton(actions, () => '请帮我核对当前 AI 的 Skill 安装路径和扫描范围，如需扫描项目请先确认 --workspace 路径。', '复制排查请求', 'btn primary')
  }
  if (total && !limited && problemRows.length) {
    const go = button(actions, count(problemRows.length) + ' 项文件异常', () => openSection('problem'), 'link issue-jump')
    go.append(icon('arrow'))
  }
}

function radar() {
  const percent = n => Math.round(100 * n / total)
  const hasLimit = estimated > 0 && capacity > 0
  const cap = hasLimit
    ? (estimated <= capacity ? Math.round(100 - estimated / capacity * 15) : Math.max(10, Math.round(80 * capacity / estimated)))
    : limited ? 25 : 95
  const missing = stats.visibility_unknown === total
  const removable = unusedPlugins.reduce((n,p) => n + p.count, staleRows.length)
  const axes = [
    ['容量', cap, hasLimit ? Math.round(100 * estimated / capacity) + '%' : limited ? '超限' : '未获上限'],
    ['可见性', missing ? 60 : percent(stats.visible || 0), missing ? '未获清单' : (stats.visible || 0) + ' / ' + total],
    ['活跃', Math.round((stats.recent * 70 + stats.used * 30) / total), '近 30 天 ' + stats.recent + ' 项'],
    ['文件', Math.max(15, Math.round(100 - problemRows.length * (3 + 35 / total))), problemRows.length + ' 项异常或冲突'],
    ['精简', Math.max(10, Math.round(100 - Math.min(1, removable / total) * 85 - Math.min(15, overlaps.length * 3))), removable + ' 项可核对']
  ]
  const summary = '五维轮廓，' + axes.map(([k,,v]) => k + ' ' + v).join('，')
  const chart = svg('svg', {viewBox:'0 0 204 148', role:'img', 'aria-label':summary})
  const title = svg('title', {})
  title.textContent = summary
  chart.append(title)
  function point(i, radius) {
    const angle = Math.PI * (i * .4 - .5)
    return [102 + Math.cos(angle) * radius, 78 + Math.sin(angle) * radius].map(v => v.toFixed(1))
  }
  const outline = scale => axes.map((axis, i) => point(i, 53 * (scale || Math.max(.08, axis[1] / 100)))).join(' ')
  for (const level of [1,.75,.5,.25]) chart.append(svg('polygon', {points:outline(level), stroke:'#dce2e9', fill:'none'}))
  axes.forEach((_, i) => {
    const [x2, y2] = point(i, 53)
    chart.append(svg('line', {x1:102,y1:78,x2,y2,stroke:'#dce2e9'}))
  })
  chart.append(svg('polygon', {points:outline(),fill:'#ffda52', 'fill-opacity':'.45',stroke:'#bc8000','stroke-width':1.8}))
  axes.forEach(([name, value], i) => {
    const [cx,cy] = point(i, 53 * Math.max(.08, value / 100))
    chart.append(svg('circle', {cx,cy,r:2.9,fill:'#785100',stroke:'white'}))
    const [x,y] = point(i, 68)
    const text = svg('text', {x, y:Number(y) + 4, 'text-anchor':i === 0 ? 'middle' : i < 3 ? 'start' : 'end'})
    text.textContent = name
    chart.append(text)
  })
  $('radar').append(chart)
}

function metric(symbol, label, main, unit, segments, scale, action, warning = false, limit = 0) {
  const cell = add($('diag-bars'), 'button', '', 'metric')
  cell.onclick = action
  const heading = add(cell, 'span', label, 'metric-title')
  heading.prepend(icon(symbol))
  heading.append(icon('open'))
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

function overview() {
  if (!total) return
  $('overview-panel').hidden = false
  const unknown = stats.visibility_unknown === total
  const visible = stats.visible || 0
  const unit = '/ ' + count(total)
  metric('eye', '可见性', unknown ? '未知' : count(visible), unknown ? '' : unit, [
    ['完整',visible,'mint'],['仅名称',stats.no_desc,'sun'],['截断',stats.truncated,'coral'],
    ['未收录',stats.not_in_snapshot,'gray'],['未知',unknown ? 0 : stats.visibility_unknown,'gray']
  ],total,() => openList(unknown ? '' : limited ? 'truncated' : 'visible'), limited)
  metric('activity','使用情况',count(stats.used),unit,[
    ['近 30 天',stats.recent,'blue'],['更早',stats.used - stats.recent,'sky'],
    ['线索',stats.leads,'sun'],['无记录',stats.no_trace,'gray']
  ],total,() => openList('read'))
  if (estimated && (capacity != null || limited)) {
    const saving = Math.min(estimated, budget.recovery_plan?.recoverable_tokens || 0)
    const excess = limited || (capacity != null && estimated > capacity)
    metric('budget','目录容量',count(estimated),capacity == null ? 'Tokens' : '/ ' + count(capacity),[
      ['保留',estimated - saving,excess ? 'coral' : 'mint'],['可释放',saving,'sun']
    ], Math.max(estimated, capacity || 0),() => openSection('budget'),excess,capacity)
  } else {
    metric('layer','来源构成',count(total),'个 Skill',[
      ['个人',byGroup['个人'],'mint'],['项目',byGroup['项目'],'sun'],
      ['插件',byGroup['插件'],'blue'],['系统',byGroup['系统'],'gray']
    ],total,() => openList())
  }
  radar()
}

function diagnostics() {
  const box = $('diagnostics')
  const badge = $('grade-badge')
  function check(title, value, action, tone) {
    const b = button(box, title, action, 'health-check')
    add(b,'span',value,'pill ' + tone)
    b.append(icon('open'))
  }
  const unknown = stats.visibility_unknown === total
  check('可见性',limited ? (hidden ? hidden + ' 项异常' : '超限') : unknown ? '未获清单' : '未见超限',
    () => openList(limited ? 'truncated' : unknown ? '' : 'visible'),limited ? 'warn' : unknown ? '' : 'good')
  check('文件异常与冲突',problemRows.length + ' 项',() => openSection('problem'),problemRows.length ? 'warn' : 'good')
  check('长期未用',staleRows.length + ' 项',() => openList('disable'),staleRows.length ? 'warn' : 'good')
  check('无记录插件',unusedPlugins.length + ' 个',() => {
    if (unusedPlugins.length) return openSection('plugins')
    setTab('plugins')
    reveal($('tab-plugins'))
  },unusedPlugins.length ? 'warn' : 'good')
  badge.onclick = () => {
    box.hidden = !box.hidden
    badge.setAttribute('aria-expanded', String(!box.hidden))
    $('overview-panel').classList.toggle('expanded', !box.hidden)
  }
}

function methodology() {
  const body = $('method-body')
  const scope = data.sanitized ? '脱敏导出版本。' : '外发前请用 doctor.py export-safe 脱敏。'
  add(body, 'p', '含个人、共享、内置和插件目录，指定 --workspace 时包含项目。相同真实路径已去重。' + scope)
  add(body, 'p', [stats.unique_names + ' 个不同名称', stats.duplicate_groups + ' 组重复',
    '扫描 ' + history.logs + ' 份日志', '排除 ' + history.excluded + ' 份',
    history.codex_sessions + ' 个 Codex 会话' + (history.earliest_codex ? '（自 ' + history.earliest_codex + ' 起）' : ''),
    '异常 ' + history.errors].join(' · '))
  if (history.catalog_rows) add(body, 'p', '最近 Codex 清单 ' + history.catalog_rows + ' 项，匹配 ' + stats.desktop + ' 项。')
  const clients = Object.entries(data.clients || {}).map(([k, c]) =>
    k + ' ' + c.scanned + ' 份' + (c.excluded ? '，排除 ' + c.excluded : '') + (c.errors ? '，异常 ' + c.errors : ''))
  add(body, 'p', clients.join(' · '))
  add(body, 'p', '五维轮廓反映目录容量、可见性、近 30 天与历史使用、文件问题、冗余线索。未获上限或清单时相应维度仅示意。')
  const date = (data.sanitized ? '已脱敏 · ' : '') + (data.date || '')
  $('date').textContent = date
  $('mobile-date').textContent = date
}

document.addEventListener('click', e => {
  if (!$('glossary').contains(e.target)) $('glossary').open = false
})
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return
  if (!$('manual').hidden) closeManual()
  else if ($('glossary').open) {
    $('glossary').open = false
    $('glossary').querySelector('summary').focus()
  }
})

headline()
overview()
diagnostics()
methodology()
