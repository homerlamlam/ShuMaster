;(() => {
  const score = data.score
  if (!Array.isArray(score?.sections) || !score.sections.length) return
  const {sections, reminders = []} = score
  const design = new URLSearchParams(location.search).get('banner')
  if (/^[1-5]$/.test(design)) document.querySelector('.jf-hero').dataset.design = design
  const assessed = item => Number.isFinite(item.points)

  function renderFacts(row, item, reminder) {
    const facts = add(row, 'dl', '', 'score-facts')
    function fact(label, text = '') {
      add(facts, 'dt', label)
      return add(facts, 'dd', text)
    }
    const scope = !reminder && !assessed(item) ? '未评。' : ''
    fact('本次结果', scope + item.summary)
    fact(reminder ? '检查说明' : '评分规则', item.rule)
    if (item.action) fact('建议', item.action)
    if (!item.evidence?.length) return
    let body = fact('检查明细')
    if (item.evidence.length > 4) {
      body = add(body, 'details', '', 'score-evidence')
      const summary = add(body, 'summary', '查看 ' + count(item.evidence.length) + ' 条证据')
      add(summary, 'i', '', 'chevron').setAttribute('aria-hidden', 'true')
    }
    const list = add(body, 'ul')
    for (const text of item.evidence) add(list, 'li', text)
  }

  function renderRow(item, reminder) {
    const row = add($(reminder ? 'score-reminders' : 'score-sections'), 'details')
    row.id = 'score-' + item.id
    const header = add(row, 'summary')
    const title = add(header, 'span', item.title)
    if (!reminder && item.problem_count) {
      const unit = {files: ' 个文件异常', names: ' 组同名'}[item.id] || ' 项未列出'
      add(title, 'span', count(item.problem_count) + unit, 'score-issue')
    }
    if (reminder) {
      add(header, 'span', item.status, 'reminder-status')
    } else {
      renderPoints(header, item)
    }
    add(header, 'i', '', 'chevron').setAttribute('aria-hidden', 'true')
    renderFacts(row, item, reminder)
  }

  function renderPoints(header, item) {
    const track = add(header, 'span', '', 'score-track')
    track.setAttribute('aria-hidden', 'true')
    const value = add(header, 'span', '', 'score-value')
    if (assessed(item)) {
      add(track, 'i').style.width = Math.min(100, Math.max(0, item.points / item.max * 100)) + '%'
      add(value, 'b', item.points)
    } else {
      track.classList.add('pending')
      add(value, 'span', '未评')
    }
    add(value, 'span', '/ ' + item.max)
  }

  if (score.maximum < 100) $('caption').textContent = '已评小计'
  $('score-range').textContent = 'v' + score.version + ' · 可评满分 ' + score.maximum + ' 分'
  const catalog = sections.find(item => item.id === 'listed')
  const scope = ['只检查文件、清单和名称，未验证实际调用效果。']
  if (sections.some(s => s.problem_count && s.points === s.max)) {
    scope.push('有分项因四舍五入显示满分，请查看标出的异常。')
  }
  if (catalog?.pairs) scope.push('整体清单已列出 ' + count(catalog.listed) + ' / ' + count(catalog.pairs) + ' 项。')
  if (catalog?.scope_note) scope.push(catalog.scope_note)
  $('score-scope').textContent = scope.join('')
  $('earned').textContent = Number.isFinite(score.total) ? score.total : '未评'
  optimizationButton($('score-tools'), 'copy-advice', '')
  for (const item of sections) renderRow(item, false)
  for (const item of reminders) renderRow(item, true)
  $('reminder-panel').hidden = !reminders.length
  $('score-panel').hidden = false
  $('scored').hidden = false
})()
