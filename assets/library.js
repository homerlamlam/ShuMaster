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

  // Each block is one topic in the unfiltered catalog. Only the active column changes.
  for (const domain of new Set(bank.map(topic => topic.领域))) {
    const topics = bank.filter(topic => topic.领域 === domain);
    const column = element('button');
    const covered = topics.filter(topic => topic.已接入 > 0).length;
    column.value = domain;
    column.title = domain + '，自动评分覆盖 ' + covered + ' / ' + topics.length + ' 项';
    column.setAttribute('aria-label', '筛选' + column.title);
    const bars = element('span', '', 'blocks');
    bars.setAttribute('aria-hidden', 'true');
    for (const topic of topics) {
      bars.append(element('i', '', topic.已接入 >= 3 ? 'ready' : topic.已接入 ? 'partial' : 'missing'));
    }
    const shortName = {'自然科学':'科学', '网络安全':'安全'}[domain] || domain.slice(0, 2);
    column.append(bars, shortName);
    column.onclick = () => {
      $('domain').value = $('domain').value === domain ? '' : domain;
      refresh();
    };
    $('chart').append(column);
  }

  function card(item) {
    const article = element('article');
    const meta = element('div', '', 'item-meta');
    const style = item.状态 === '已接入' ? 'good' : item.状态 === '可盲评' ? 'warn' : '';
    meta.append(element('span', item.状态, 'pill ' + style));
    if (item.优先查看) meta.append(element('span', '优先', 'pill priority'));
    const links = element('div', '', 'sources');
    for (const [url, label] of [[item.来源, '原题'], [item.判分入口, '判分依据'], [item.原件, '本地原件']]) {
      if (!/^(https?:\/\/|\.\.\/)/i.test(url)) continue;
      const link = element('a', label + ' ↗');
      link.href = url;
      link.rel = 'noopener noreferrer';
      link.target = '_blank';
      links.append(link);
    }
    meta.append(links);
    article.append(meta, element('h3', item.题目));
    const fields = element('dl');
    for (const [label, text] of [['能力', item.考查能力], ['评分', item.评分依据], ['选题', item.选题理由]]) {
      if (text) fields.append(element('dt', label), element('dd', text));
    }
    const details = element('details', '', 'info-row');
    details.append(element('summary', '题面、来源与运行编号'));
    details.addEventListener('toggle', () => {
      const source = element('dl');
      for (const [label, text] of [['来源', [item.题库, item.类型].filter(Boolean).join(' / ')],
        ['题号', item.题号], ['卷号', item.薯大师卷号], ['运行编号', item.运行编号]]) {
        if (text) source.append(element('dt', label), element('dd', text));
      }
      details.append(source);
      if (item.注意事项) details.append(element('p', item.注意事项));
      details.append(element('pre', item.题面或任务说明), element('p', '原件可能包含参考答案，仅供核对。'));
    }, {once: true});
    article.append(fields);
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
    if (!visible.length) $('cards').append(element('p', '暂无优先记录，试试全部记录。', 'empty-state'));
  }

  function select(topic, rows, button) {
    selected?.removeAttribute('aria-current');
    selected = button;
    selected.setAttribute('aria-current', 'true');
    active = topic;
    records = rows.slice().sort((a, b) =>
      Number(!!field(topic, b, '优先查看')) - Number(!!field(topic, a, '优先查看')));
    $('eyebrow').replaceChildren(topic.领域, element('b', topic.编号), element('span', topic.现状, 'pill'));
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

  const narrow = matchMedia('(max-width:45rem)');
  function toggleTopics(expanded) {
    $('topics').hidden = narrow.matches && !expanded;
    $('switch-topic').setAttribute('aria-expanded', String(!$('topics').hidden));
  }
  $('switch-topic').onclick = () => toggleTopics($('topics').hidden);
  narrow.addEventListener('change', () => toggleTopics(false));
  toggleTopics(false);

  function refresh() {
    const query = $('q').value.trim().toLowerCase();
    const domain = $('domain').value;
    const state = $('state').value;
    for (const column of $('chart').children) {
      column.setAttribute('aria-pressed', String(column.value === domain));
    }
    const list = document.createDocumentFragment();
    let count = 0, group;
    for (const topic of bank) {
      if ((domain && topic.领域 !== domain) || (state && topic.现状 !== state)) continue;
      const rows = matches(topic, query);
      if (!rows.length) continue;
      if (group !== topic.领域) {
        group = topic.领域;
        const heading = element('h3', group, 'between');
        heading.append(element('span', '可测题数'));
        list.append(heading);
      }
      count++;
      const button = element('button');
      button.setAttribute('aria-controls', 'right');
      button.append(element('span', topic.编号), element('span', topic.专项), element('small', topic.已接入 + ' 题'));
      button.title = topic.现状 + '，可测 ' + topic.已接入 + ' 题，匹配 ' + rows.length + ' 条记录';
      button.onclick = event => {
        select(topic, rows, button);
        if (!event) return;
        if (narrow.matches) {
          toggleTopics(false);
          $('switch-topic').focus({preventScroll: true});
        }
        if ($('right').getBoundingClientRect().top < 0) $('right').scrollIntoView();
      };
      list.append(button);
    }
    $('count').textContent = count + ' 个专项';
    $('right').hidden = $('catalog').hidden = !count;
    $('empty').hidden = !!count;
    if (active) $('topics').scrollTop = 0;
    list.querySelector('button')?.onclick();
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
    table.setAttribute('aria-label', '按模型和专项汇总的成绩');
    const more = element('button', '继续显示', 'btn sm');
    let start = 0;
    function append() {
      const end = Math.min(start + 2 * bank.length + (start ? 0 : 1), lines.length);
      while (start < end) {
        const row = element('tr');
        if (start && lines[start][7] === '') row.className = 'unmeasured';
        lines[start].forEach((value, i) => {
          const cell = element(start ? 'td' : 'th', value);
          if (start) cell.dataset.label = lines[0][i];
          else cell.scope = 'col';
          row.append(cell);
        });
        table.append(row);
        start++;
      }
      more.hidden = end === lines.length;
    }
    more.onclick = append;
    append();
    $('measured-only').hidden = false;
    $('measured').onchange = () => table.classList.toggle('measured', $('measured').checked);
    $('measured').onchange();
    $('result').replaceChildren(table, more);
  }

  let version = 0, lines = [];
  $('files').onchange = async event => {
    const current = ++version;
    const files = [...event.target.files];
    $('result').replaceChildren();
    $('measured-only').hidden = true;
    $('save').disabled = true;
    $('msg').classList.remove('error');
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
      $('msg').classList.add('error');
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
