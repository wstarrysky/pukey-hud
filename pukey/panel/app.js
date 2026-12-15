'use strict';

const $ = selector => document.querySelector(selector);
const desktopFeed = document.documentElement.hasAttribute('data-desktop-feed');
const esc = value => String(value ?? '—').replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const icons = {
  network: 'M10 5a3 3 0 1 0-6 0 3 3 0 1 0 6 0M22 11a3 3 0 1 0-6 0 3 3 0 1 0 6 0M10 19a3 3 0 1 0-6 0 3 3 0 1 0 6 0M7 8v8M10 6.5l6 3M10 17l6-4',
  flow: 'M3 10h5v5H3zM16 3h5v5h-5zM16 16h5v5h-5zM8 12.5h4m4-7h-4v13h4',
  logic: 'M2 12Q12 0 22 12Q12 24 2 12ZM12 7L15 12 12 17 9 12ZM12 2V4M12 20V22M5 5L6 6M18 6L19 5',
  expand: 'M9 3H3v6m12-6h6v6M3 15v6h6m6 0h6v-6',
  close: 'M6 6l12 12M18 6 6 18',
  cards: 'M9 4h12v17H9zM6 18l-4-12 4-1M13 12h4m-2-2v4',
  heart: 'M12 21C10 19 2 14 2 8a5.4 5.4 0 0 1 10-2 5.4 5.4 0 0 1 10 2c0 6-8 11-10 13Z',
  clock: 'M3 10a9 9 0 1 1 1 7M3 4v6h6m3-3v6l4 2',
  left: 'M15 6l-6 6 6 6', right: 'M9 6l6 6-6 6',
  sliders: 'M4 7h9m4 0h3M4 17h3m4 0h9M13 4v6m-2 4v6',
  refresh: 'M4 9a8.5 8.5 0 0 1 15-3l2 3M21 3v6h-6M20 15A8.5 8.5 0 0 1 5 18l-2-3m0 6v-6h6',
  signal: 'M2 12h5l3-8 4 16 3-8h5',
  coin: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 8l3 4-3 4-3-4z',
  cup: 'M5 3h14l-1.5 17h-11zM6 10q3-2 6 0t6 0',
  star: 'M12 2q1 9 10 10-9 1-10 10-1-9-10-10Q11 11 12 2Z',
};
function icon(key) {
  return `<svg aria-hidden="true" class="icon" viewBox="0 0 24 24"><path d="${icons[key]}"/></svg>`;
}
document.querySelectorAll('[data-icon]').forEach(el => el.outerHTML = icon(el.dataset.icon));

const sources = { demo: '演示', replay: '回放', live: '实机', batch: '批量分析', manual: '试算' };
const stages = { rules: '梵诡', offer: '酒单', play: '出牌', target: '指定目标', pick: '选杯', discard: '弃牌', settlement: '结算', wait: '等待' };
const ruleNames = { 2: '三倍', 8: '殊死一搏', 9: '脑雾', 11: '末日决战', 12: '限制', 13: '恶魔谕令', 14: '终杯宣告', 19: '诡计税' };
const ruleNodes = { ...ruleNames, 2:'三倍酒', 7:'规则 7', 10:'规则 10', 12:'封印', 13:'反转', 17:'规则 17' };
const graphCards = new Set(['查验','双杯双饮','冷静','恶魔的祝福','错乱之钟','碎杯破局','兴奋剂',
  '天堂地狱','呕吐之吻','重置一饮','恶魔之肝','恶魔之肝 Lv.1']);
const outcomes = { win: '胜', loss: '负', draw: '平', ongoing: '继续' };
const pct = x => Number.isFinite(x) ? `${+(x * 100).toFixed(1)}%` : '未估';
const degrees = x => Number.isFinite(x) ? `${+x.toFixed(1)}°` : '未估';
const score = x => Number.isFinite(x) ? `${x > 0 ? '+' : ''}${+x.toFixed(1)}` : '未估';
const lossPenalty = state => [0, 1].includes(state.lives) ? 120 : 100;
const slots = ['左', '中', '右'];
const feed = [];
let frames = feed;
let current = -1, following = true, selected = 0;
let tab = new URLSearchParams(location.search).get('tab') === 'network' ? 'network' : 'hand';
const frame = () => frames[current];

// Keep unchanged rows (especially the three SVG cups and the hand) in the DOM.
const markup = new WeakMap();
function render(node, html) {
  if (markup.get(node) === html) return;
  node.innerHTML = html;
  markup.set(node, html);
}

$('#legend').innerHTML = Object.entries(outcomes).map(([k, name]) =>
  `<span class="dot" style="--color:var(--${k})">${name}</span>`).join('');

function stage({ source, observer, state: s }) {
  const badge = $('#source');
  const kind = observer ? 'observer' : source;
  if (badge.dataset.kind !== kind) {
    badge.textContent = observer ? '手动观察' : sources[source] || '试算';
    badge.dataset.kind = kind;
  }
  const chapter = s.level === 5 ? '挑战模式' : [1, 2, 3, 4].includes(s.level) ? '主线 ' + s.level : '关卡待确认';
  render($('#turn'), `<em>TURN</em><b>${esc(s.turn)}</b><small>${chapter} · 第 ${esc(s.round)} 场</small>`);
  render($('#phase'), Object.entries(stages)
    .filter(([k]) => k === s.phase || !['target', 'wait'].includes(k))
    .map(([k, name]) => `<li ${k === s.phase ? 'aria-current="step"' : ''}><span>${name}</span></li>`).join(''));
  render($('#resources'), [
    [icon('heart') + '生命', s.lives], [icon('coin') + '硬币', s.coins],
    ['换规则预算', s.budget], ['梵诡进度', s.gauge],
  ].map(([name, value]) => `<span>${name}<b>${esc(value)}</b></span>`).join(''));
}

function meter(name, value, max, color) {
  const room = max - value;
  const amount = max && value != null ? pct(Math.min(1, value / max)) : '0%';
  const danger = color === 'mint' && max > 0 && Number.isFinite(value) && room <= 5;
  return `<div class="meter${danger ? ' low-room' : ''}" style="--color:var(--${danger ? 'loss' : color})">
    <div class="row"><span>${name}</span><b>${esc(value)} <small>/ ${esc(max)}</small></b>
    <small>${max && value != null ? room > 0 ? `差 ${room}°` : '已达上限' : ''}</small></div>
    <div class="track"><span style="width:${amount}"></span></div></div>`;
}
function cup(value, i, inferred) {
  const deduced = value == null && inferred != null;
  return `<div class="cup ${deduced ? 'inferred' : value == null ? 'unknown' : ''}">
    <svg viewBox="0 0 44 46" aria-hidden="true">
      <path d="M2 4H42L37 37H7ZM7 37l2 5h26l2-5M4 8h36" stroke="currentColor" stroke-linejoin="round" stroke-width="1.5" fill="currentColor" fill-opacity=".08"/>
      <path d="M7 28q8-4 15 0t15 0l-1 8H8Z" fill="currentColor" opacity=".35"/>
    </svg>
    <b>${esc(value ?? inferred ?? '?')}</b><small>${slots[i]}杯${deduced?' · 推定':''}</small></div>`;
}
function menuMarkup(s, preview=null) {
  const table = preview?.table || s.table;
  const menu = s.original_drinks || s.drinks || [];
  const format = a => a.map(x => esc(x)+'°').join(' · ');
  const menus = table?.menus || [];
  const changed = menus.length > 1 || (menus.length === 1 && format(menus[0].drinks) !== format(menu));
  const label = preview ? '分支预览' : changed ? '当前酒单' : '酒单';
  const info = menus.length > 1 ? '可能组合' : format(menus[0]?.drinks ?? menu);
  return `<div class="row"><h3>${icon('cup')}${label}</h3><strong>${info || '未记录'}</strong></div>
    ${menus.length > 1 ? menus.map(m => `<div class="row menu-case"><span>${format(m.drinks)}</span><b>${pct(m.probability)}</b></div>`).join('') : ''}
    <div class="cups">${slots.map((_,i)=>cup((table?.known || s.known)?.[i],i,table?.inferred?.[i])).join('')}</div>
    ${changed ? `<small class="original">原酒单　${format(menu)}</small>`:''}
    ${preview ? '<button id="clear-preview">返回本步实况</button>':''}`;
}
const afterShuffle = (s, c) => s.phase === 'offer' && c.enabled && s.player >= c.required;
function inputs(s) {
  const hand = s.hand || [];
  const [label, available, total] = s.phase === 'discard'
    ? ['已选弃牌', s.marked?.length ?? 0, s.discard]
    : [s.phase === 'offer' ? '洗牌后可用' : '可用手牌', hand.filter(c => c.usable || afterShuffle(s,c)).length, hand.length];
  const pane = $('#inputs');
  if (!pane.childElementCount) pane.innerHTML = `
    <div></div>
    <div id="table-menu" aria-live="polite"></div>
    <div class="hand-summary"></div>`;
  render(pane.firstElementChild, `<h3>${icon('signal')}醉酒度</h3>
      ${meter('我方', s.player, s.player_max, 'mint')}
      ${meter('梵', s.opponent, s.opponent_max, 'warm')}`);
  render(pane.lastElementChild, `
      <button class="row" data-tab="hand" title="查看手牌限制"><span>${icon('cards')}${label}</span><b>${available} / ${esc(total)}</b></button>
      <div class="row">生效梵诡 <small>${s.rules?.length ? s.rules.map(x => graphLink(ruleNodes[x], ruleNames[x] || '#' + x)).join(' · ') : '无'}</small></div>
      ${s.reroll_cost == null ? '' : `<div class="row">更换费用 <small>${esc(s.reroll_cost)}</small></div>`}`);
}

function chart(o) {
  const bars = Object.keys(outcomes).filter(k => o[k] > 0).map(k =>
    `<span style="--color:var(--${k});width:${pct(o[k])}"></span>`).join('');
  return bars ? `<div class="track">${bars}</div>` : '';
}

const previews = [];
function previewButton(b) {
  if (!b.table) return '';
  const id = previews.push(b) - 1;
  return `<button data-preview="${id}" aria-pressed="false">${b.recorded ? '实战结果 · ' : ''}预览酒单</button>`;
}
function previewMenu(index) {
  const target = $('#table-menu');
  if (!target) return;
  const chosen = previews[index];
  target.classList.toggle('previewing',!!chosen);
  render(target, menuMarkup(frame().state,chosen));
  document.querySelectorAll('[data-preview]').forEach(btn =>
    btn.setAttribute('aria-pressed',Number(btn.dataset.preview) === index));
  const option = frame().options[selected];
  renderOutcomes(chosen?.match_win != null ? chosen : option, chosen?.label);
  scheduleDraw();
}
$('#branches').addEventListener('click', e=>{
  const button = e.target.closest('[data-preview]') || e.target.closest('.reveal')?.querySelector('[data-preview]');
  if (!button || e.target.closest('summary')) return;
  previewMenu(button.getAttribute('aria-pressed') === 'true' ? -1 : Number(button.dataset.preview));
});
$('#inputs').addEventListener('click', e=>{ if(e.target.closest('#clear-preview')) previewMenu(-1); });
function branch(b) {
  const preview = previewButton(b);
  const more = b.branches?.length ? `<details><summary>后续分支 · 条件概率</summary>
    ${b.branches.map(branch).join('')}</details>` : '';
  const after = b.player_after == null ? '' :
    `<small class="expected" title="喝到最高度酒的概率　我方 ${pct(b.player_strongest)} · 梵 ${pct(b.opponent_strongest)}">
      饮后期望　我 ${degrees(b.player_after)} · 梵 ${degrees(b.opponent_after)}</small>`;
  return `<div class="${b.table?'reveal':''}"><div class="row"><span>${esc(b.label)}</span><b>${pct(b.probability)}</b></div>
    <p>${esc(b.next)}</p>${after}${preview}${more}</div>`;
}

function branches(o, decision) {
  if (o?.next_turn) {
    return `<div class="scenario"><h3>留牌后 · 下轮均分 ${score(o.next_turn.score)}</h3>
      <small>两份普通酒单等权试算，实际酒单未知。</small></div>` +
      o.next_turn.scenarios.map(c => `<div class="scenario">
        <div class="row"><span>${esc(c.drinks.join('° · '))}°</span><b>${score(c.score)}</b></div>
        <p>${esc(c.title)}</p>
        <small class="expected">饮后期望　我 ${degrees(c.player_after)} · 梵 ${degrees(c.opponent_after)}</small>
        <small>下轮直胜 ${pct(c.win)} · 出局含平局 ${pct(c.loss + c.draw)}</small></div>`).join('');
  }
  if (o?.scenarios?.length) {
    return `<div class="scenario"><h3>换酒试算 · 混合均分 ${score(o.reference_score)}</h3>
      <small>两种混合酒单等权比较。若三杯独立等概率抽取高低度，均分 ${score(o.stress_score)}。实际分布未知。</small></div>` +
      o.scenarios.map(c => `<div class="scenario">
        <div class="row"><span>${esc(c.drinks.join('° · '))}°</span><b>${score(c.score)}</b></div>
        <p>${esc(c.next)}</p>
        ${Number.isFinite(c.forced_win) ? `<small>本轮胜 ${pct(c.win)} · 安全施压 ${pct(c.safe_pressure)} · 梵最低 ${degrees(c.opponent_floor)}</small>` : ''}
        <small class="expected">饮后期望　我 ${degrees(c.player_after)} · 梵 ${degrees(c.opponent_after)}</small>
        <small>我方最高 ${degrees(c.player_worst)} · 出局含平局 ${pct(c.loss + c.draw)}</small></div>`).join('');
  }
  if (o?.branches?.length) return o.branches.map(branch).join('');
  const labels = { win: '本回合获胜', loss: '我方单独出局', draw: '双方同时出局', ongoing: '继续对局' };
  const results = Object.entries(labels).filter(([key]) => o?.[key] > 0);
  if (results.length) {
    return results.map(([key, label]) =>
      `<div><div class="row"><span class="dot" style="--color:var(--${key})">${label}</span>
       <b style="color:var(--${key})">${pct(o[key])}</b></div></div>`).join('');
  }
  return `<div><h3>${esc(o?.title ?? decision.title)}</h3>
    <p>${esc(o?.reason || frame().observation_message || '等待下一帧更新局面')}</p></div>`;
}

function retention(option) {
  return Object.entries(option?.breakdown ?? {}).map(([k,v]) =>
    `<div class="row"><small>${esc(k)}</small><b>${score(v)}</b></div>`).join('');
}

function pressureCard(o, options) {
  if (!Number.isFinite(o?.safe_pressure)) return '';
  const base = options.find(x => x.action === 'pick' && Number.isFinite(x.safe_pressure));
  const compare = base && o !== base && o.action === 'use';
  const stat = (k, label, format) => `<div><span>${label}</span>
    ${compare ? '<small>'+format(base[k])+' →</small>' : ''}<b>${format(o[k])}</b></div>`;
  return `<div class="pressure">
    <h3>${compare ? '直接选杯 → 布局后' : '应对梵的最佳选择'}</h3>
    ${stat('player_worst','我方最高',degrees)}
    ${stat('opponent_floor','梵最低',degrees)}
    ${stat('safe_pressure','安全施压',pct)}
    ${stat('forced_win','梵无解时我方胜',pct)}
    <small>安全施压指我方存活且最多增加 1 度，梵怎么选都至少增加 5 度或出局。</small>
  </div>`;
}

function choose(index) {
  selected = index;
  previews.length = 0;
  const { decision, options } = frame();
  const o = options[index];
  for (const btn of $('#options').children) {
    btn.setAttribute('aria-pressed', Number(btn.dataset.index) === index);
  }
  render($('#branches'), (o?.table ? '<div>翻倍后'+previewButton(o)+'</div>' : '') + branches(o, decision) + pressureCard(o, options));
  previewMenu(-1);
  if (tab === 'network') details();
  resetPane('#branches');
}

function renderOutcomes(o, previewLabel) {
  const {decision} = frame();
  if (frame().state.phase === 'discard') {
    const hand = frame().state.hand;
    const kept = o?.keep_indices?.map(i => esc(hand[i]?.name)).join('、');
    render($('#outcomes'), `
      <div class="row"><h3>所选方案 · 留牌</h3><small>留牌效用 ${score(o?.score)}</small></div>
      <p class="chain">${kept || esc(o?.title || decision.title)}</p>
      ${retention(o)}`);
    if (tab === 'hand') details();
    return;
  }
  const numbers = Object.entries(outcomes).map(([k, name]) =>
    `<div style="--color:var(--${k})"><small>${name}</small><b>${pct(o?.[k])}</b></div>`).join('');
  const expected = o?.player_after == null ? '' :
    `<div class="forecast">
       <span>饮后醉酒度期望</span><b>我 ${degrees(o.player_after)}</b><b>梵 ${degrees(o.opponent_after)}</b>
       <span title="按饮酒前的最终酒单计算，并列最高也计入。跳过饮酒不计入。">喝到最高度酒</span>
       <b>${pct(o.player_strongest)}</b><b>${pct(o.opponent_strongest)}</b>
       ${Number.isFinite(o.cap_floor) && (o.cap_drop_probability>0 || frame().state.rules?.includes(17)) ?
         `<span>扣上限概率</span><b>${pct(o.cap_drop_probability)}</b><b>最低 ${degrees(o.cap_floor)}</b>
          <span title="左侧是冷静的跨场预计损失，右侧是梵的祝福的当场预计损失，平局重赛保留。">跨场扣减 / 当场扣减</span><b>${degrees(o.persistent_drop)}</b><b>${degrees(o.rule_drop)}</b>
          <span>最差剩余容量</span><b>${degrees(o.room_worst)}</b><b></b>` : ''}
     </div>`;
  const estimate=Number.isFinite(o?.match_win) ? Math.max(0,Math.min(1,o.match_win)) : null;
  const estimateLabel = estimate == null ? '未估' : estimate>0 && estimate<0.001 ? '&lt;0.1%' :
    estimate<1 && estimate>0.999 ? '&gt;99.9%' : pct(estimate);
  const planning = frame().state.match_weight > 0 && Number.isFinite(o?.win_by_next);
  const attack = frame().state.attack;
  const hint = attack ? '强进攻按双方剩余容量、醉意和余牌组合估计续局价值。来自离线模拟，未经实战校准。' :
    planning ? '按普通酒单估算，保留查验、冷静、双杯和碎杯。兴奋剂只计入未来减伤。对手余量超过 100 时简化为查验模型。未模拟未来梵诡和换酒。' :
    '后续只模拟普通酒单和查验，忽略未来换酒和梵诡。';
  const projection = estimate == null ? '' : `<div class="projection" title="${hint}">
    <div class="row"><h3>整场估算胜率</h3><strong>${estimateLabel}</strong></div>
    <div class="track"><span style="width:${100*estimate}%"></span></div>
    ${planning ? `<div class="row"><small>下轮结束前可赢</small><b>${pct(o.win_by_next)}</b></div>
      <small>${attack ? '强进攻 · 余牌与剩余容量' : '整场权重 '+pct(frame().state.match_weight)+' · 普通酒单推演'} · 未校准</small>` :
      '<small>后续仅模拟普通酒单与查验 · 未校准</small>'}</div>`;
  render($('#outcomes'), `
    ${projection}
    <div class="row"><h3>${previewLabel ? '预览 · '+esc(previewLabel) : '所选行动'} · 本回合</h3></div>
    ${o?.executable === false ? `<p class="speculative">仅推演。${esc(o.reason || '未纳入决策。')}</p>` : ''}
    ${o && chart(o) ? chart(o) + `<div class="numbers">${numbers}</div>` : '<p class="chain">当前行动的胜负概率未估</p>'}
    ${expected}
    <div class="chain"><small>所选路径　</small><b>${esc(o?.next ?? o?.sequence?.[0] ?? o?.title ?? decision.title)}</b>
    ${(o?.sequence ?? []).slice(1).map(v => ' → ' + esc(v)).join('')}</div>`);
}

function details() {
  const { state, assumptions, factors } = frame();
  document.querySelectorAll('nav button').forEach(btn => btn.setAttribute('aria-pressed', btn.dataset.tab === tab));
  let html;
  if (tab === 'network') {
    const node = knowledgeChoices(frame(), frame().options[selected]).keys().next().value;
    html = `<iframe id="mini-network" title="当前行动关系图" sandbox="allow-scripts"
      referrerpolicy="no-referrer" src="/knowledge/index.html?compact=1&amp;node=${encodeURIComponent(node)}"></iframe>
      <button id="mini-open" data-focus="${esc(node)}" aria-haspopup="dialog">查看「${esc(node)}」依据</button>`;
  } else if (tab === 'hand' && state.phase === 'discard') {
    const dropped = frame().options[selected]?.discard_indices;
    html = state.hand.map((c, i) => {
      const why = state.marked?.includes(i) ? '已选弃牌' : dropped?.includes(i) ? '弃掉' : '';
      return `<div><small>${i + 1}</small><span>${graphLink(c.name)}</span>
        ${why ? `<strong class="locked">${why}</strong>` : dropped ? '<strong>保留</strong>' : ''}</div>`;
    }).join('');
  } else if (tab === 'hand') {
    html = (state.hand || []).map(c => `<div><span>${graphLink(c.name)}</span>
      <small>${c.required == null ? '' : `门槛 ${esc(c.required)}°`}</small>
      ${afterShuffle(state, c) ? '<strong>洗牌后可用</strong>' :
        c.usable ? '<strong>可用</strong>' : `<strong class="locked">${esc(c.reason || '不可用')}</strong>`}</div>`).join('') ||
      '<p>本帧没有可见手牌。</p>';
  } else if (tab === 'factors') {
    html = (state.phase === 'discard'
      ? '<p>按弃牌后整手牌的效用比较方案。分值越高越优，不表示胜率。</p>'
      : frame().options.some(o => Number.isFinite(o.score))
      ? `<p>单独获胜得 100 分，${[0, 1].includes(state.lives) ? '保命阶段' : ''}单独出局得 −${lossPenalty(state)} 分，平局得 −50 分。继续时比较我方双倍余量与梵的余量，并扣除用牌成本。按各结果概率加权，分数越高越优。</p>`
      : '<p>本帧未估算策略分。</p>') +
      (factors || []).map(f => `<div><small>${esc(f.label)}</small><span>${esc(f.value)}</span></div>`).join('');
  } else {
    html = (assumptions || []).map(a => `<p>${esc(a)}</p>`).join('') || '<p>本帧没有额外假设。</p>';
  }
  render($('#details'), html);
  resetPane('#details');
}

// Text, probabilities and controls update immediately. Read geometry once before paint.
let drawRequested = false;
const resets = new Map();
function resetPane(selector, index = 0) {
  resets.set($(selector), index);
  scheduleDraw();
}
function scheduleDraw() {
  if (drawRequested) return;
  drawRequested = true;
  requestAnimationFrame(draw);
}
function draw() {
  drawRequested = false;
  for (const [pane, index] of resets) {
    pane.scrollTop = 0;
    // Follow the recommendation within its lane, never scroll the entire phone view.
    const item = pane.children[index];
    if (index > 0 && item && pane.scrollHeight > pane.clientHeight) {
      pane.scrollTop = Math.max(0, item.getBoundingClientRect().bottom - pane.getBoundingClientRect().bottom + 5);
    }
  }
  resets.clear();
  const box = $('#edges').getBoundingClientRect();
  if (!box.width) return;
  const hub = $('#hub').getBoundingClientRect();
  const lines = [];
  function connect(a, b, lit) {
    const x = a.right - box.left, y = a.top + a.height / 2 - box.top;
    const u = b.left - box.left - 3, v = b.top + b.height / 2 - box.top;
    const mid = (x + u) / 2;
    const d = `M${x},${y} C${mid},${y} ${mid},${v} ${u},${v}`;
    lines.push(`<path class="${lit ? 'lit' : ''}" d="${d}"/>`);
    if (lit) lines.push(`<path class="current" d="${d}" pathLength="100"/>`);
  }
  function visible(el) {
    const r = el.getBoundingClientRect();
    const center = r.top + r.height / 2;
    return center >= box.top && center <= box.bottom ? r : null;
  }
  for (const input of $('#inputs').children) {
    const r = visible(input);
    if (r) connect(r, hub, true);
  }
  for (const option of $('#options').children) {
    const r = visible(option);
    if (r) connect(hub, r, Number(option.dataset.index) === selected);
  }
  const node = $('#options').children[selected];
  const start = node && visible(node);
  if (start) {
    for (const branch of $('#branches').children) {
      const r = visible(branch);
      if (r) connect(start, r, true);
    }
  }
  $('#edges g').innerHTML = lines.join('');
}
new ResizeObserver(scheduleDraw).observe($('#graph'));
$('#branches').addEventListener('toggle', scheduleDraw, true);
document.querySelectorAll('.lane').forEach(lane => lane.onscroll = scheduleDraw);

function updateChoices(select, choices, active) {
  // New turns normally append one entry. Preserve the previous entries and keyboard focus.
  if (select.length > choices.length) select.length = choices.length;
  choices.forEach(([value, text], i) => {
    const old = select.options[i];
    if (!old || old.value !== String(value) || old.textContent !== text) {
      select.options[i] = new Option(text, value);
    }
  });
  select.selectedIndex = active;
  select.disabled = choices.length < 2;
}

function turnPicker() {
  const { source, state } = frame();
  const turns = new Map();
  frames.forEach((f, index) => {
    const {level, round, turn} = f.state;
    if (source !== f.source || level !== state.level || round !== state.round || frame().batch !== f.batch) return;
    if (!turns.has(turn)) turns.set(turn, []);
    turns.get(turn).push(index);
  });
  const turnSelect = $('#turn-select'), stepSelect = $('#step-select');
  const steps = turns.get(state.turn);
  updateChoices(turnSelect, Array.from(turns, ([turn, indices]) =>
    [turn ?? '', frames[indices[0]].label ?? (turn == null ? '未标回合' : `第 ${turn} 回合`)]),
    [...turns.keys()].indexOf(state.turn));
  turnSelect.onchange = () => show([...turns.values()][turnSelect.selectedIndex][0]);
  updateChoices(stepSelect, steps.map((index, i) => {
    const f = frames[index];
    const action = f.label || (f.previous ? `原操作 ${f.previous}` : f.decision.title);
    const label = [stages[f.state.phase], action].filter(Boolean).join(' · ');
    return [index, `${i + 1}/${steps.length}  ${label}`];
  }), steps.indexOf(current));
  stepSelect.title = stepSelect.selectedOptions[0].text;
}

function timeline() {
  const last = frames.length - 1;
  $('#position').textContent = `${current + 1} / ${frames.length}`;
  $('#prev').disabled = current <= 0;
  $('#next').disabled = current === last;
  $('#timeline').disabled = last <= 0;
  $('#timeline').max = Math.max(last, 0);
  $('#timeline').value = current;
  $('#follow').setAttribute('aria-pressed', following);
}

function show(index, follow = false) {
  viewVersion++;
  following = follow;
  current = index;
  timeline();
  if (!frame()) return;
  turnPicker();
  const { decision, options, state } = frame();
  stage(frame());
  inputs(state);
  const best = options.findIndex(o => o.action === decision.action &&
    ['slot','card','index','opponent_slot'].every(k => (o[k] ?? null) === (decision[k] ?? null)));
  $('#edit').disabled = !['offer', 'play', 'pick'].includes(state.phase) || state.drinks.length!==3;
  $('#edit').title = $('#edit').disabled ? '可在酒单、出牌或选杯阶段试算' : '根据当前帧修改局面';
  const heading = frame().observer ? '手动建议 · 不发送按键' : '引擎建议';
  render($('#advice'), `<div id="portrait"><h3>${icon('star')}${heading}</h3><h2>${esc(decision.title)}</h2></div>
    <p>${esc(decision.reason || '')}</p>${frame().previous?`<small>原决策 · ${esc(frame().previous)}</small>`:''}`);
  $('#count').textContent = options.length;
  $('#options').classList.toggle('dense', options.length > 6);
  render($('#options'), options.map((o, i) => {
    const hint = state.phase === 'discard' ? esc(o.reason || o.title) :
      Object.entries(outcomes).map(([k, label]) => label + ' ' + pct(o[k])).join(' · ');
    return `<button data-index="${i}" title="${hint}">
      <div class="row">${i === best ? icon('star') : ''}<span>${esc(o.title)}</span>
      ${o.executable === false ? '<small class="speculative">仅推演</small>' : ''}
      <b>${score(o.score)}</b></div>${chart(o)}</button>`;
  }).join('') || '<div class="empty">当前没有候选行动</div>');
  resetPane('#options', best);
  choose(Math.max(best, 0));
  details();
}

$('#options').onclick = e => {
  const btn = e.target.closest('button');
  if (btn) choose(Number(btn.dataset.index));
};
function wide(enabled) {
  document.body.classList.toggle('wide', enabled);
  $('#fit').innerHTML = icon(enabled ? 'close' : 'expand');
  $('#fit').title = enabled ? '收起图谱' : '展开图谱';
  $('#fit').setAttribute('aria-label', $('#fit').title);
}
$('#fit').onclick = () => wide(!document.body.classList.contains('wide'));
document.addEventListener('click', e => {
  const btn = e.target.closest('[data-tab], #hub');
  if (!btn || !frame()) return;
  tab = btn.dataset.tab || 'factors';
  wide(false);
  details();
  $('aside').scrollTop = 0;
  if (matchMedia('(max-width: 1090px)').matches) $('nav').scrollIntoView();
});
$('#prev').onclick = () => show(current - 1);
$('#next').onclick = () => show(current + 1);
$('#timeline').oninput = e => show(Number(e.target.value));
let viewVersion = 0, currentBattle = '', latestBattle = '';
const historySelect = $('#replay');
const results = {win:'胜利', loss:'失利', draw:'平局', paused:'已暂停'};
const archived = f => f?.battle_id && ['settlement','paused'].includes(f.stop);
function displayFrame(f) {
  if (f.observer) {
    const state = {...f.state, drinks:f.state.drinks ?? [], hand:f.state.hand ?? [], rules:f.state.rules ?? []};
    const waiting = state.phase === 'wait';
    const decision = f.decision ?? {
      title: waiting ? '等待局面更新' : '暂无操作建议',
      reason: f.observation_message || f.assumptions?.[0] || '等待可核对的公开局面。'
    };
    return {...f, state, decision, options: f.options ?? []};
  }
  if (f.stop === 'paused') {
    const reason = f.pause_reason || (f.decision?.action === 'pause' && '当前推演　' + f.decision.reason);
    return {...f, label:'暂停位置', decision:{title:'已暂停 · 第 ' + f.state.turn + ' 回合',
      reason:reason || '仅回放当前局面，未确认下一步操作。'}};
  }
  if (f.decision) return f;
  const settled = f.stop === 'settlement' || f.state.phase === 'settlement';
  const title = settled ? '对局结算' + (results[f.outcome] ? ' · ' + results[f.outcome] : '') :
    stages[f.state.phase] || '等待局面更新';
  return {...f, decision: {title, reason: f.assumptions?.[0]}};
}

async function updateHistory() {
  const {battles} = await request('battles');
  latestBattle = battles[0]?.id || '';
  const placeholder = new Option('对局回放', '');
  placeholder.disabled = true;
  historySelect.replaceChildren(...battles.map((b, i) => {
    const label = [i === 0 && '最近', b.label, results[b.outcome]].filter(Boolean).join(' · ');
    return new Option(label, b.id);
  }), new Option('布局演练', 'setups'), new Option('演示局面', 'demo'), placeholder);
  historySelect.value = currentBattle;
  historySelect.disabled = false;
  return battles;
}

async function openBattle(battle, follow, position = null) {
  const version = ++viewVersion;
  following = follow;
  timeline();
  try {
    const {id, timeline} = await request('replay', {battle, collect:true});
    if (version !== viewVersion) return;
    const focus = position === null ? timeline.findIndex(f => f.id === id) : position - 1;
    if (focus >= timeline.length) throw new Error('指定的帧超出了回放范围。');
    if (focus < 0) throw new Error('回放记录未完整加载，请重试。');
    frames = timeline.map(displayFrame);
    historySelect.value = currentBattle = battle;
    show(focus, follow);
  } catch (error) {
    if (version !== viewVersion) return;
    historySelect.value = currentBattle;
    notice(error.message);
    if (!frame()) openFeed(feed.length - 1);
  }
}
historySelect.onchange = () => {
  stopLive();
  following = false;
  timeline();
  openBattle(historySelect.value, false);
};

function openFeed(index) {
  frames = feed;
  historySelect.value = currentBattle = '';
  show(index, true);
}
$('#follow').onclick = () => {
  const index = latestIndex(), last = feed[index];
  if (following && !(last?.observer && (frames !== feed || current !== index))) return show(current);
  if (latestBattle && (!last || archived(last) || last.source === 'demo')) {
    return openBattle(latestBattle, true);
  }
  openFeed(index);
};
$('#step-select').onchange = e => show(Number(e.target.value));
document.addEventListener('keydown', e => {
  if ($('dialog[open]') || e.target.matches('input,select') || e.altKey || e.ctrlKey) return;
  if (e.key === 'ArrowLeft') $('#prev').click();
  if (e.key === 'ArrowRight') $('#next').click();
  if (e.key === 'Escape') wide(false);
});

async function request(path, payload) {
  const res = await fetch('/api/' + path, payload === undefined ? { cache: 'no-store' } :
    { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
  const data = await res.json();
  if (!res.ok || data.error) throw new Error(data.error || '读取失败');
  return data;
}
let noticeTimer;
function notice(message) {
  clearTimeout(noticeTimer);
  $('#notice').textContent = message;
  $('#notice').hidden = false;
  noticeTimer = setTimeout(() => $('#notice').hidden = true, 6000);
}

let pending, events, reading = false;
const live = $('#live');
const readButton = $('#read');
if (desktopFeed) {
  live.checked = false;
  live.closest('label').remove();
  readButton.remove();
}
const lastId = () => feed.at(-1)?.id ?? 0;
function latestIndex() {
  if (desktopFeed) {
    for (let i = feed.length - 1; i >= 0; --i) if (feed[i].source === 'live') return i;
  }
  return feed.length - 1;
}

async function receive(rows, initial = false) {
  // POST responses, reconnects and fallback polls may overlap the push stream.
  const fresh = rows.filter(f => f.id > lastId());
  if (!fresh.length && !initial) return;
  feed.push(...fresh.map(displayFrame));
  const drop = Math.max(0, feed.length - 500);
  if (drop) feed.splice(0, drop);
  if (initial || fresh.some(archived)) {
    if (!initial) stopLive();
    const version = viewVersion;
    const battles = await updateHistory();
    if (version !== viewVersion) return;
    if (initial) {
      const query = new URLSearchParams(location.search);
      const position = Number(query.get('frame'));
      const battle = battles.find(b => b.id === query.get('battle'));
      if (battle && Number.isSafeInteger(position) && position > 0) {
        return openBattle(battle.id, false, position);
      }
    }
    const index = latestIndex(), newest = feed[index];
    if (following && (newest?.observer || (newest?.source === 'live' && newest.battle_id && !newest.stop &&
        newest.battle_id !== latestBattle))) return openFeed(index);
    if (following && latestBattle) return openBattle(latestBattle, true);
  }
  if (following) return openFeed(feed.length - 1);
  if (frames !== feed) return;
  if (current < drop) return show(0);
  current -= drop;
  timeline();
  if (frame()) turnPicker();
}

function poll() {
  if (pending) return pending;
  const after = lastId();
  pending = request(after ? `frames?after=${after}` : 'frames')
    .then(data => receive(data.frames, !after))
    .catch(() => notice('暂时无法读取回放，正在重连。'))
    .finally(() => pending = null);
  return pending;
}

function subscribe() {
  events?.close();
  readButton.disabled = reading || live.checked;
  if (!window.EventSource) return;
  const source = new EventSource(`/api/events?after=${lastId()}${live.checked ? '&live=1' : ''}`);
  events = source;
  source.onmessage = event => {
    if (events !== source) return;
    const data = JSON.parse(event.data);
    if (data.error) {
      stopLive();
      notice(data.error);
      return;
    }
    receive(data.frames).catch(error => notice(error.message));
  };
}

function stopLive() {
  if (!live.checked) return;
  live.checked = false;
  subscribe();
}

async function refresh(result) {
  // Apply this response directly unless another writer published a frame in between.
  if (result.id > lastId() + 1) {
    if (pending) await pending;
    if (result.id > lastId() + 1) await poll();
  }
  await receive([result]);
  if (result.stop === 'settlement' && result.battle_id) {
    stopLive();
    if (!following) await openBattle(result.battle_id, true);
    return;
  }
  const index = feed.findIndex(f => f.id === result.id);
  if (index >= 0 && (frames !== feed || current !== index)) openFeed(index);
}

async function read() {
  if (desktopFeed || reading || $('dialog[open]')) return;
  reading = true;
  readButton.disabled = true;
  try {
    const { frame: result } = await request('live', {});
    await refresh(result);
    $('#notice').hidden = true;
  } catch (error) {
    stopLive();
    notice(error.message);
  } finally {
    reading = false;
    readButton.disabled = live.checked;
  }
}
readButton.onclick = read;
live.onchange = () => {
  if (live.checked) {
    following = true;
    timeline();
  }
  subscribe();
};

let draft;
$('#edit').onclick = () => {
  draft = frame().state;
  const fields = [
    ['我方 / 上限', ['player', 'player_max'], [draft.player, draft.player_max]],
    ['梵 / 上限', ['opponent', 'opponent_max'], [draft.opponent, draft.opponent_max]],
    ['候选度数', ['drink0', 'drink1', 'drink2'], draft.drinks],
    ['已知杯位', ['known0', 'known1', 'known2'], draft.known],
  ];
  $('#fields').innerHTML = fields.map(([label, keys, values]) =>
    `<label><span>${label}</span>${keys.map((key, i) =>
      `<input type="number" name="${key}" step="1" aria-label="${label} ${keys.length === 3 ? i + 1 : i ? '上限' : '当前值'}"
       value="${esc(values?.[i] ?? '')}" ${key.startsWith('known') ? `placeholder="${slots[i]}"` : 'required'}>`).join('')}</label>`).join('') +
       '<p>已知杯位从左到右填写，未知留空。</p>' +
       `<label class="cards">手牌 <small>用空格或逗号分隔</small><input name="cards" value="${esc(draft.hand.map(c=>c.name).join(' '))}"></label>
       <label><span>决策阶段</span><select name="phase">${['offer','play','pick'].map(p =>
         `<option value="${p}" ${p===draft.phase?'selected':''}>${stages[p]}</option>`).join('')}</select></label>
       <label><span>梵诡编号</span><input name="rules" placeholder="空格分隔，如 9 19" value="${esc(draft.rules.join(' '))}"></label>
       <label><span>布局权重 %</span><input type="number" name="control" min="0" max="100" required value="${Math.round(100*(draft.control??0.35))}"></label>
       <label><span>整场权重 %</span><input type="number" name="match_weight" min="0" max="100" step="any" required value="${100*(draft.match_weight??0)}"></label>
       <label><span>梵选低杯 %</span><input type="number" name="low_probability" min="0" max="100" step="any" required value="${100*(draft.low_probability??0.5)}"></label>
       <label><span>搜索牌数</span><input type="number" name="depth" min="0" max="4" placeholder="自动" value="${draft.depth>4?'':draft.depth??''}"></label>
       <label><span>额外前瞻回合</span><input type="number" name="horizon" min="0" max="4" required value="${draft.horizon??0}"></label>`;
  $('#invalid').textContent = '';
  $('dialog').showModal();
};
$('#close').onclick = () => $('dialog').close();
$('form').onsubmit = async e => {
  e.preventDefault();
  const data = new FormData(e.currentTarget);
  const value = k => data.get(k) === '' ? null : Number(data.get(k));
  const state = { ...draft, drinks: slots.map((_, i) => value(`drink${i}`)),
    known: slots.map((_, i) => value(`known${i}`)) };
  for (const key of ['player', 'player_max', 'opponent', 'opponent_max']) state[key] = value(key);
  const changed = data.get('cards').trim();
  if(changed !== draft.hand.map(c=>c.name).join(' ')){
    delete state.hand;
    state.cards=changed.match(/恶魔之肝 Lv\.1|[^\s,，、]+/g) || [];
  }
  state.phase=data.get('phase');
  if (state.phase!=='pick') state.forced=null;
  state.rules=data.get('rules').split(/[\s,，、]+/).filter(Boolean).map(Number);
  if (state.rules.some(n=>!Number.isSafeInteger(n)||n<1)) {
    $('#invalid').textContent='梵诡编号请填写正整数，留空表示没有梵诡。';
    return;
  }
  if (value('depth') === null) delete state.depth;
  else state.depth=value('depth');
  state.control=value('control')/100;
  state.match_weight=value('match_weight')/100;
  state.low_probability=value('low_probability')/100;
  state.horizon=value('horizon');
  $('.primary').disabled = true;
  try {
    const { frame: result } = await request('analyze', state);
    stopLive();
    await refresh(result);
    $('dialog').close();
  } catch (error) {
    $('#invalid').textContent = error.message;
  } finally {
    $('.primary').disabled = false;
  }
};

poll().then(subscribe);
setInterval(() => {
  if (events && events.readyState === EventSource.OPEN) return;
  poll();
  if ((!events || events.readyState === EventSource.CLOSED) && live.checked && following) read();
  if (events && events.readyState === EventSource.CLOSED) subscribe();
}, 1000);
window.addEventListener('pagehide', () => events?.close());

$('#model').onclick = () => {
  if (!frame()) return;
  const {state:s,options,key,previous,stop}=frame(), o=options[selected];
  $('#flow-context').textContent = [
    stages[s.phase],o?.title,previous && ('原决策 '+previous),key && ('导航指令 '+key),stop
  ].filter(Boolean).join('   ·   ');
  const nodes=[['offer','酒单与规则',16],['play','出牌',180],['target','目标与揭示',355],['pick','选杯',519],['settlement','结算 / 停止',683]];
  const step=({rules:'offer',discard:'offer',wait:'settlement'})[s.phase]||s.phase;
  $('#state-nodes').innerHTML=nodes.map(([id,label,x])=>`<g class="${step===id?'current':''}">
    <rect x="${x}" y="79" rx="9" width="124" height="43"/><text x="${x+62}" y="106">${label}</text></g>`).join('');
  const formula = $('#score-formula');
  formula.hidden = s.phase === 'discard';
  formula.dataset.regular ||= formula.textContent;
  formula.textContent = s.attack ? '强进攻的继续分支按 90 ×（2 × 续局估值 − 1）计分，比较双方余量和保留手牌。另计对手能避开的收益、双方增量差、诡计税和跨场上限代价。' : formula.dataset.regular;
  if (s.hold_setup) formula.textContent += ' 留牌版会给最后一张查验和碎杯加分。能保证梵增加至少 5 度、自己至多增加 2 度时，同样获得这项加分。梵距出局 18 度以内时关闭加分。';
  if (s.phase === 'discard') {
    $('#breakdown').innerHTML = `<h3>所选方案的留牌效用　${score(o?.score)}</h3>
      <p>${esc(o?.reason || frame().decision.reason)}</p>
      ${retention(o)}`;
  } else if(o && Number.isFinite(o.score)){
    const penalty = lossPenalty(s);
    const reply = o.response_adjustment ?? 0, pressure = o.pressure_adjustment ?? 0;
    const future = o.continuation_adjustment ?? 0;
    const carry=o.carry_cost ?? 0;
    const ruleCost=o.rule_cost ?? 0;
    const rest=o.score-100*o.win+penalty*o.loss+50*o.draw-reply-pressure-future+carry+ruleCost;
    $('#breakdown').innerHTML='<h3>所选行动的期望分构成</h3>'+[
        ['获胜 × 100',100*o.win],[`单独出局 × −${penalty}`,-penalty*o.loss],['平局 × −50',-50*o.draw],
        ['梵可避开的收益',reply],['双方增量差修正',pressure],['整场与速胜修正',future],
        ...(carry > 0 ? [[`跨场上限代价 · 预计剩 ${Number(o.cap_after).toFixed(1)}°`,-carry]] : []),
        ...(ruleCost > 0 ? [['梵的祝福 · 续局和重赛代价',-ruleCost]] : []),
        ['继续价值与用牌代价',rest],['策略分',o.score]
      ].map(([k,n])=>`<div class="row"><span>${k}</span><div class="term"><i class="${n<0?'negative':''}" style="width:${Math.min(100,Math.abs(n))}%"></i></div><b>${score(n)}</b></div>`).join('');
  }else $('#breakdown').textContent=frame().decision.reason || '本阶段不计算期望分';
  $('#flow').showModal();
};
$('#dismiss').onclick=()=>$('#flow').close();

// Send only a known node ID to the sandbox. Never forward the frame or navigate
// the reader away from a relationship when the background feed advances.
const knowledgeDialog = $('#knowledge-dialog');
const knowledgeGraph = $('#knowledge-graph');
function graphLink(node, label = node) {
  if (!graphCards.has(node) && !Object.values(ruleNodes).includes(node)) return esc(label);
  return `<button class="graph-link" data-node="${esc(node)}" aria-haspopup="dialog"
    title="查看${esc(label)}的知识图谱">${esc(label)}</button>`;
}
function knowledgeChoices(snapshot, option) {
  const entries = new Map();
  const add = (node, kind) => { if (node && !entries.has(node)) entries.set(node, kind); };
  const {state:s = {}, decision} = snapshot || {};
  const action = d => {
    if (!d) return;
    if (graphCards.has(d.card)) return d.card;
    if (d.slots?.length === 2) return '双杯双饮';
    if (d.action === 'pick' && graphCards.has(s.forced)) return s.forced;
    return {use:'使用卡牌', pick:'选杯', flip:'确认抛币', discard:'弃牌', discard_ok:'确认弃牌',
      target:'指定目标', accept:'接受', mulligan:s.phase === 'offer' ? '换酒' : '更换',
      pause:'保命暂停'}[d.action];
  };
  const chosen = action(option), recommended = action(decision);
  if (chosen !== recommended) add(chosen, '所选');
  add(recommended, '建议');
  for (const card of s.hand || []) if (graphCards.has(card.name)) add(card.name, '手牌');
  for (const id of s.rules || []) add(ruleNodes[id], '梵诡');
  for (const id of [s.suggestion, s.partner]) add(ruleNodes[id], '候选规则');
  if (!entries.size) add(s.phase === 'settlement' ? '出局判定' : '阶段约束', '局面');
  return entries;
}
function focusKnowledge(node) {
  knowledgeGraph.src = '/knowledge/index.html?node=' + encodeURIComponent(node);
}
function openKnowledge(node, fromMap = false) {
  const snapshot = frame(), s = snapshot?.state;
  const entries = knowledgeChoices(snapshot, snapshot?.options?.[selected]);
  if (fromMap && node && !entries.has(node)) entries.set(node, '关联');
  $('#knowledge-context').textContent = [
    snapshot?.observer ? '手动观察' : snapshot?.source === 'live' ? '实机快照' : sources[snapshot?.source],
    s?.turn && '第 ' + s.turn + ' 回合', stages[s?.phase]
  ].filter(Boolean).join(' · ');
  $('#knowledge-shortcuts').replaceChildren(...Array.from(entries, ([id, kind]) => {
    const button = document.createElement('button');
    const label = document.createElement('small');
    label.textContent = kind;
    button.append(label, id);
    button.onclick = () => focusKnowledge(id);
    return button;
  }));
  knowledgeDialog.showModal();
  focusKnowledge(entries.has(node) ? node : entries.keys().next().value);
}
$('#knowledge').onclick = () => openKnowledge();
window.addEventListener('message', e => {
  const mini = $('#mini-network'), button = $('#mini-open');
  if (!mini || !button || e.source !== mini.contentWindow || e.origin !== 'null'
      || e.data?.type !== 'pukey-graph-node' || typeof e.data.node !== 'string'
      || !e.data.node || e.data.node.length > 100) return;
  button.dataset.focus = e.data.node;
  button.textContent = '查看「' + e.data.node + '」依据';
});
document.addEventListener('click', e => {
  const mini = e.target.closest('#mini-open');
  if (mini) return openKnowledge(mini.dataset.focus, true);
  const link = e.target.closest('.graph-link');
  if (link) openKnowledge(link.dataset.node);
});
$('#knowledge-close').onclick = () => knowledgeDialog.close();
knowledgeDialog.onclose = () => {
  if (!knowledgeDialog.open) knowledgeGraph.removeAttribute('src');
};
