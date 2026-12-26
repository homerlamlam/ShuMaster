'use strict'
const query = document.getElementById('task-q')
const choices = document.getElementById('task-filters')
const tasks = [...document.querySelectorAll('tr.task-row')].map(row => {
  const children = []
  let next = row.nextElementSibling
  while (next && next.dataset.parent === row.dataset.task) {
    children.push(next)
    next = next.nextElementSibling
  }
  const detail = children.find(el => el.classList.contains('check-row'))?.querySelector('details')
  const checks = [...(detail?.querySelectorAll('.check-name') || [])].map(node => ({
    item: node.closest('li'), name: node.textContent.toLowerCase()
  }))
  return {row, children, detail, checks}
})
if (tasks.some(task => task.checks.length)) {
  query.placeholder = '搜索题名、检查项或 Skill'
  query.setAttribute('aria-label', query.placeholder)
}
let mode = 'all'
function filterTasks() {
  const text = query.value.trim().toLowerCase()
  let visible = 0
  for (const {row, children, detail, checks} of tasks) {
    const data = row.dataset
    const checkMatch = text && checks.some(c => c.name.includes(text))
    const match = (mode === 'all' || (mode === 'read' ? data.read === '1' : data.dir === mode))
      && (!text || data.q.includes(text) || checkMatch)
    if (detail) {
      const show = match && checkMatch && !data.q.includes(text)
      if (show && !detail.open) {
        detail.open = true
        detail.dataset.searchOpened = '1'
      } else if (!show && detail.dataset.searchOpened) {
        detail.open = false
        delete detail.dataset.searchOpened
      }
      for (const c of checks) c.item.classList.toggle('matched', Boolean(show && c.name.includes(text)))
    }
    if (match) visible++
    if (row.hidden === !match) continue
    row.hidden = !match
    for (const child of children) child.hidden = !match
  }
  const count = visible === tasks.length ? visible : visible + ' / ' + tasks.length
  document.getElementById('task-count').textContent = count + ' 题'
  document.getElementById('no-tasks').hidden = visible !== 0
}
function choose(value) {
  mode = value
  for (const b of choices.children) b.setAttribute('aria-pressed',String(b.dataset.f === value))
  filterTasks()
}
query.oninput = filterTasks
for (const button of choices.children) button.onclick = () => choose(button.dataset.f)
document.getElementById('clear').onclick = () => {
  query.value = ''
  choose('all')
  query.focus()
}
