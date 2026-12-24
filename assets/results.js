'use strict'
const query = document.getElementById('task-q')
const choices = document.getElementById('task-filters')
const tasks = [...document.querySelectorAll('tr.task-row')].map(row => {
  const children = []
  let next = row.nextElementSibling
  while (next?.classList.contains('metric')) {
    children.push(next)
    next = next.nextElementSibling
  }
  return {row, children}
})
let mode = 'all'
function filterTasks() {
  const text = query.value.trim().toLowerCase()
  let visible = 0
  for (const {row, children} of tasks) {
    const data = row.dataset
    const match = (mode === 'all' || (mode === 'read' ? data.read === '1' : data.dir === mode))
      && (!text || data.q.includes(text))
    if (match) visible++
    if (row.hidden === !match) continue
    row.hidden = !match
    for (const child of children) child.hidden = !match
  }
  document.getElementById('task-count').textContent = visible + ' 题'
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
