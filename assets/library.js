(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  function readTopics() {
    const source = $('topics-data');
    const {topics, strings} = JSON.parse(source.textContent);
    source.remove();
    for (const topic of topics) for (const row of topic.items) {
      for (const key of Object.keys(row)) {
        if (typeof row[key] === 'number') row[key] = strings[row[key]];
      }
    }
    return topics;
  }
  const bank = readTopics();
  const field = (topic, item, key) => item[key] ?? topic.defaults?.[key];
  const element = (tag, value = '', className = '') => {
    const node = document.createElement(tag);
    node.textContent = value;
    if (className) node.className = className;
    return node;
  };

  for (const [id, key] of [['domain', '领域'], ['state', '现状']]) {
    for (const value of new Set(bank.map(topic => topic[key]))) {
      $(id).add(new Option(value, value));
    }
  }

  function card(item) {
    const article = element('article', '', 'sheet');
    const meta = element('div', '', 'item-meta');
    const style = item.状态 === '已接入' ? 'good' : item.状态 === '可盲评' ? 'warn' : '';
    meta.append(element('span', item.状态, 'pill ' + style));
    if (item.优先查看) meta.append(element('b', '优先'));
    meta.append([item.类型, item.题库, item.题号].filter(Boolean).join(' · '));
    for (const [url, label] of [[item.来源, '原题'], [item.判分入口, '判分依据'], [item.原件, '本地原件']]) {
      if (!/^(https?:\/\/|\.\.\/)/i.test(url)) continue;
      const link = element('a', label + ' ↗');
      link.href = url;
      link.rel = 'noopener noreferrer';
      link.target = '_blank';
      meta.append(link);
    }
    article.append(meta, element('h3', item.题目));
    if (item.运行编号) {
      article.append(element('div', [item.薯大师卷号, item.运行编号].filter(Boolean).join(' / '), 'run-id'));
    }
    const fields = element('dl');
    for (const [label, text] of [['能力', item.考查能力], ['评分', item.评分依据], ['选题', item.选题理由]]) {
      if (text) fields.append(element('dt', label), element('dd', text));
    }
    const details = element('details', '', 'info-row');
    details.append(element('summary', '题面与任务说明'));
    details.addEventListener('toggle', () => {
      details.append(element('pre', item.题面或任务说明), element('p', '原件可能包含参考答案，仅供核对。'));
    }, {once: true});
    article.append(fields);
    if (item.注意事项) article.append(element('p', item.注意事项, 'muted'));
    article.append(details);
    return article;
  }

  let active, selected, records = [], visible = [], shown = 0;
  function appendCards(amount) {
    const fragment = document.createDocumentFragment();
    const end = Math.min(shown + amount, visible.length);
    while (shown < end) fragment.append(card({...active.defaults, ...visible[shown++]}));
    $('cards').append(fragment);
    $('more').hidden = shown === visible.length;
    $('more').textContent = '继续显示 · 剩余 ' + (visible.length - shown) + ' 条';
  }

  function renderCards() {
    const group = $('filter').value;
    visible = records.filter(row => !group || (group === '优先'
      ? field(active, row, '优先查看') : field(active, row, '状态') === group));
    $('number').textContent = visible.length + ' 条记录';
    $('cards').replaceChildren();
    shown = 0;
    appendCards(12);
    if (!visible.length) $('cards').append(element('p', '暂无优先记录，试试全部记录。', 'empty-state sheet'));
  }

  function select(topic, rows, button) {
    selected?.removeAttribute('aria-current');
    selected = button;
    selected.setAttribute('aria-current', 'true');
    active = topic;
    records = rows.slice().sort((a, b) =>
      Number(!!field(topic, b, '优先查看')) - Number(!!field(topic, a, '优先查看')));
    $('eyebrow').replaceChildren(element('b', topic.编号), topic.领域 + ' · ' + topic.现状);
    $('name').textContent = topic.专项;
    $('description').textContent = topic.判分目标 + '。' + topic.说明;
    $('filter').replaceChildren(new Option('全部记录', ''), new Option('优先查看', '优先'));
    for (const value of new Set(rows.map(row => field(topic, row, '状态')))) {
      $('filter').add(new Option(value, value));
    }
    renderCards();
  }

  const index = new WeakMap();
  function matches(topic, query) {
    if (!query || [topic.编号, topic.专项, topic.领域].join(' ').toLowerCase().includes(query)) return topic.items;
    if (!index.has(topic)) {
      const keys = ['题目', '题号', '运行编号', '题库'];
      index.set(topic, topic.items.map(row => keys.map(key => field(topic, row, key)).join(' ').toLowerCase()));
    }
    const words = index.get(topic);
    return topic.items.filter((_, i) => words[i].includes(query));
  }

  function refresh() {
    const query = $('q').value.trim().toLowerCase();
    const domain = $('domain').value;
    const state = $('state').value;
    const list = document.createDocumentFragment();
    for (const topic of bank) {
      if ((domain && topic.领域 !== domain) || (state && topic.现状 !== state)) continue;
      const rows = matches(topic, query);
      if (!rows.length) continue;
      const button = element('button');
      button.append(element('span', topic.编号), topic.专项,
        element('small', topic.现状 + ' · 可测 ' + topic.已接入 + ' · 记录 ' + rows.length));
      button.onclick = () => select(topic, rows, button);
      list.append(button);
    }
    const count = list.childElementCount;
    $('count').textContent = count + ' 个专项';
    $('right').hidden = $('topics').hidden = !count;
    $('empty').hidden = !!count;
    if (active) $('topics').scrollTop = 0;
    list.firstElementChild?.onclick();
    $('topics').replaceChildren(list);
  }
  $('more').onclick = () => appendCards(20);
  $('filter').onchange = renderCards;
  for (const id of ['q', 'domain', 'state']) $(id).oninput = refresh;
  $('reset').onclick = () => {
    $('q').value = $('domain').value = $('state').value = '';
    refresh();
    $('q').focus();
  };
  refresh();

  // Keep one running sum per distinct task, then give each measured task equal weight.
  const live = new Map();
  function addRow(groups, row, skill) {
    const topic = live.get(row?.task);
    if (!topic) return false;
    for (const arm of ['off', 'on']) {
      const value = row[arm];
      const score = value?.continuous;
      if (!Number.isFinite(score) || score < 0 || score > 100 ||
          typeof value.model !== 'string' || !value.model.trim()) throw Error('缺少有效模型或连续分');
      const id = JSON.stringify([value.model, value.effort || '默认', arm, skill || '']);
      if (!groups.has(id)) groups.set(id, new Map());
      const topics = groups.get(id);
      if (!topics.has(topic)) topics.set(topic, new Map());
      const tasks = topics.get(topic);
      const total = tasks.get(row.task) || {sum: 0, count: 0};
      total.sum += score;
      total.count++;
      tasks.set(row.task, total);
    }
    return true;
  }

  function scoreLines(groups) {
    const out = [['模型', '强度', '组别', '指定技能', '领域', '专项', '名称', '分数', '实测题数', '可测题数', '运行题号', '题均分明细']];
    for (const [id, topics] of groups) {
      const identity = JSON.parse(id);
      for (const topic of bank) {
        const tasks = topics.get(topic.编号);
        const keys = tasks ? [...tasks.keys()].sort() : [];
        const scores = keys.map(key => tasks.get(key).sum / tasks.get(key).count);
        const avg = scores.length ? (scores.reduce((a, b) => a + b, 0) / scores.length).toFixed(2) : '';
        out.push([...identity, topic.领域, topic.编号, topic.专项, avg, keys.length, topic.已接入,
          keys.join(' | '), scores.map(score => score.toFixed(2)).join(' | ')]);
      }
    }
    return out;
  }

  function showTable(lines) {
    const table = element('table');
    const more = element('button', '继续显示', 'btn sm');
    let start = 0;
    function append() {
      const end = Math.min(start + 2 * bank.length + (start ? 0 : 1), lines.length);
      while (start < end) {
        const row = element('tr');
        for (const value of lines[start]) row.append(element(start ? 'td' : 'th', value));
        table.append(row);
        start++;
      }
      more.hidden = end === lines.length;
    }
    more.onclick = append;
    append();
    $('result').replaceChildren(table, more);
  }

  let version = 0, lines = [];
  $('files').onchange = async event => {
    const current = ++version;
    const files = [...event.target.files];
    $('result').replaceChildren();
    $('save').disabled = true;
    $('msg').textContent = files.length ? '正在读取…' : '';
    lines = [];
    if (!files.length) return;
    if (!live.size) for (const topic of bank) for (const row of topic.items) {
      if (field(topic, row, '状态') === '已接入') live.set(field(topic, row, '运行编号'), topic.编号);
    }
    try {
      const groups = new Map(), seen = new Set();
      let skip = 0;
      for (const file of files) {
        const raw = (await file.text()).replace(/^\uFEFF/, '');
        if (current !== version) return;
        if (seen.has(raw)) continue;
        seen.add(raw);
        const data = JSON.parse(raw);
        if (!Array.isArray(data?.rows)) throw Error('请选择报告目录里的 results.json');
        for (const row of data.rows) if (!addRow(groups, row, data.skill)) skip++;
      }
      lines = scoreLines(groups);
      if (groups.size) showTable(lines);
      $('msg').textContent = groups.size + ' 组结果，跳过 ' + skip + ' 条非计分记录。空白为未测。';
      $('save').disabled = !groups.size;
    } catch (err) {
      if (current !== version) return;
      $('msg').textContent = err instanceof SyntaxError ? '文件格式有误，请选择 results.json。' : err.message;
    }
  };

  const quote = value => '"' + String(value).replace(/^(?=\s*[=+@-]|[\t\r\n])/, "'").replaceAll('"', '""') + '"';
  $('save').onclick = () => {
    const text = lines.map(row => row.map(quote).join(',')).join('\r\n');
    const url = URL.createObjectURL(new Blob(['\ufeff', text], {type: 'text/csv;charset=utf-8'}));
    const link = element('a');
    link.download = '专项实测结果.csv';
    link.href = url;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  };
})();
