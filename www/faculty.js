import {actions, badge, button, edit, empty, facts, heading, html, icon, label, link as webLink, main, modal, onReset, options, repr, show, split, state, write} from './ui.js'

const matches = {hit:'命中',miss:'未命中',unknown:'信息不足'}
const labels = {name:'姓名',school:'学校',department:'院系',title:'职称',research:'研究方向',email:'邮箱',homepage:'个人主页',url:'院系介绍页',
  match:'方向判断',directions:'匹配方向',evidence:'判断依据',note:'备注'}
const initial = {match:'hit', q:'', unit:'', direction:'', fav:false}
let filter = {...initial}
onReset(() => { filter = {...initial} })
const unit = t => [t.school,t.department].filter(Boolean).join(' · ') || '未填院系'
const get = id => state.teachers.find(t => t.id === id)
const status = t => badge(label(matches,t.match),t.match === 'hit' ? '' : t.match === 'miss' ? 'neutral' : 'warn')
const research = t => t.source === 'manual' || t.curated || Object.hasOwn(t.manual || {},'research')
  || Object.hasOwn(t.legacy_manual || {},'research') ? t.research : ''
const summary = t => research(t) || (t.curated?.research === '' ? '信息不足' : '—')
const judgment = t => t.manual?.evidence ?? t.legacy_manual?.evidence ?? []
const hasEdits = changes => Object.keys(changes || {}).length > 0
const counts = key => state.teachers.filter(t => key === 'archived' ? t.archived :
  !t.archived && (key === 'all' || key === t.match)).length
const choices = values => Object.fromEntries([...new Set(values.filter(Boolean))].map(k => [k,k]))

function link(url, text) {
  if (!url) return '—'
  try {
    const parsed = new URL(url)
    if (/^https?:\/\/[^/]/i.test(url) && !/[\s\\\x00-\x1F\x7F]/.test(url) &&
      !parsed.username && !parsed.password && !url.split(/[/?#]/)[2].includes('@')) return webLink(url,text)
  } catch { /* Invalid URLs remain editable but cannot be opened. */ }
  return '—'
}
function homepageLabel(t) {
  if (t.homepage === t.curated?.homepage) return '独立主页'
  if (!t.directory_only && t.homepage === t.original?.url) return '院系详情页'
  return '个人主页'
}
function homepage(t) {
  if (!t.homepage && t.directory_only) return link(t.url || t.directory_url,'目录来源')
  return link(t.homepage,homepageLabel(t))
}

function tableRow(t) {
  return html`<tr><td><div class="person">
    <button type="button" data-action="star" data-key="${t.id}" class="plain star" aria-label="收藏${t.name}" aria-pressed="${!!t.favorite}">${icon('star')}</button>
    ${button(t.name || '未命名','teacher',t.id,'plain teacher')}</div>
      ${hasEdits(t.manual) ? html`<small>人工修改</small>` : ''}
      ${hasEdits(t.legacy_manual) ? html`<small>历史修改 · 来源不明</small>` : ''}</td>
    <td>${t.title || '—'}</td><td>${summary(t)}</td>
    <td>${t.match === 'hit' && t.directions.length ? t.directions.map(d => badge(d)) : status(t)}
      ${t.source==='manual' ? badge('手动录入','neutral') : ''}</td>
    <td>${t.email || '—'}</td><td>${homepage(t)}</td></tr>`
}
function results() {
  const units = new Map()
  for (const t of state.teachers) {
    if (t.archived ? filter.match !== 'archived' : !['all',t.match].includes(filter.match)) continue
    if (filter.unit && unit(t) !== filter.unit) continue
    if (filter.direction && !t.directions.includes(filter.direction)) continue
    if (filter.fav && !t.favorite) continue
    const text = [t.name,t.email,unit(t),t.title,research(t),...t.directions,t.note].join(' ').toLowerCase()
    if (!text.includes(filter.q.trim().toLowerCase())) continue
    if (!units.has(unit(t))) units.set(unit(t),[])
    units.get(unit(t)).push(t)
  }
  if (!units.size) return html`<section>${empty('没有符合条件的导师','可以切换到全部名单，查看尚未命中或资料不足的导师。',button('查看全部','clearFilters'))}</section>`
  return [...units].map(([name,list]) => html`<section class="roster">
    <div class="split"><h2>${name}</h2>${badge(list.length+' 条记录','neutral')}</div>
    <div class="table-wrap"><table aria-label="${name}">
      <thead><tr>${['姓名','职称','研究方向','匹配方向','邮箱','个人主页网址'].map(col => html`<th>${col}</th>`)}</tr></thead>
      <tbody>${list.map(tableRow)}</tbody></table></div></section>`)
}
export function faculty() {
  const teachers = state.teachers
  const reports = state.coverage
  const {failure_count:failures,complete} = state.coverage_summary
  const pending = reports.reduce((total,r) => total+(r.pending || 0),0)
  const filters = {hit:'命中',all:'全部',miss:'未命中',unknown:'信息不足'}
  if (counts('archived')) filters.archived = '历史'
  return html`${heading('导师名单','按院系浏览，点击姓名查看匹配理由。',[
      button('添加导师','editTeacher','','primary','plus'), reports.length ? button('覆盖报告','reports') : '', reports.length ? button('重新匹配','rematch','','','refresh') : '',
    ])}
    ${reports.length ? html`<div class="row">
      ${badge(complete ? '目录人数已核对' : '未完成或总数待核实',complete ? '' : 'warn')}
      <small>${reports.length} 个院系 ${failures ? ' · '+failures+' 项访问失败' : ''} ${pending ? ' · '+pending+' 人待核实' : ''}</small></div>` : ''}
    ${teachers.length ? html`<section class="filters">
      <div class="row tabs">${Object.entries(filters).map(([key,text]) =>
        button(text+' '+counts(key),'filter',key,key === filter.match ? 'active' : 'plain'))}</div>
      <div class="row"><input aria-label="搜索导师" type="search" name="q" placeholder="搜索姓名、方向、邮箱…" value="${filter.q}">
        <select name="unit" aria-label="院系筛选"><option value="">全部院系</option>${options(choices(teachers.map(unit)),filter.unit)}</select>
        <select name="direction" aria-label="匹配方向筛选"><option value="">全部方向</option>${options(choices(teachers.flatMap(t => t.directions)),filter.direction)}</select>
        <label class="check"><input type="checkbox" name="fav" ${filter.fav ? 'checked' : ''}>只看收藏</label>
      </div></section><div id="results">${results()}</div>` :
      html`<section>${empty('还没有导师名单','告诉对话助手目标学校和研究方向。助手查阅院系目录后，名单和覆盖情况会显示在这里。')}</section>`}`
}
main.addEventListener('input', e => {
  const input = e.target
  if (!input.closest('.filters')) return
  filter[input.name] = input.type === 'checkbox' ? input.checked : input.value
  show(document.querySelector('#results'),html`${results()}`)
})
actions.filter = match => { filter.match = match; show(main,faculty()) }
actions.clearFilters = () => { filter = {...initial}; actions.filter('all') }
actions.star = id => write('discovery.update',{id,favorite:!get(id).favorite},get(id).favorite ? '已取消收藏' : '已收藏')
actions.rematch = () => edit('重新匹配','discovery.rematch',{},[
  ['directions','新增方向','area','每行一个方向',true]
],{before:html`<p>在现有名单中初筛，保留你的修改。请在对话中让助手核实结果、补查新院系。</p>`,
  prepare:data => ({directions:split(data.directions)})})

actions.reports = () => modal('覆盖报告',state.coverage.map(r => html`<article>
  <h3>${unit(r)} ${badge(r.status,r.complete ? '' : 'warn')}</h3>
  <p>目录识别 ${r.total ?? '—'} / ${r.expected ?? '总数未知'} 人 · 命中 ${r.hit} · 未命中 ${r.miss} · 信息不足 ${r.unknown}</p>
  ${r.pending ? html`<p>${r.pending} 人待核实</p>` : ''}
  ${r.failure_count ? html`<p>${r.failure_count} 项访问失败</p>` : ''}
  ${r.gaps?.map(g => html`<p>${g}</p>`)}
  <details><summary>查看统计</summary>
    <p>目标方向 · ${repr(r.targets)}</p>
    <p>院系详情页成功 ${r.profiles_ok ?? '—'} / ${r.profiles ?? '—'} · 独立主页已确认 ${r.homepages_confirmed ?? '—'} · 历史保留 ${r.retained}</p>
    <p>缺失字段 · ${Object.entries(r.missing||{}).filter(([,v]) => v).map(([k,v]) => label(labels,k)+' '+v).join(' · ') || '无'}</p>
  </details></article>`))
function sources(t) {
  const links = new Map()
  const profile = t.original?.url || t.url
  if (profile) links.set(profile,t.directory_only ? '目录来源' : '院系详情页')
  if (t.homepage && !links.has(t.homepage)) links.set(t.homepage,homepageLabel(t))
  for (const url of Object.keys(t.citations || {})) {
    if (!links.has(url)) links.set(url,'查看原文')
  }
  return links.size ? html`<details><summary>查看原文</summary>
    ${[...links].map(([url,title]) => html`<article>${link(url,title)}
      ${t.citations?.[url]?.map(quote => html`<p>“${quote}”</p>`)}</article>`)}
  </details>` : ''
}
function reviews(t) {
  return Object.entries(t.reviews || {}).map(([direction, review]) => html`<article aria-label="${direction}">
    <h3>${direction} ${status(review)}</h3>
    <p>${review.match==='unknown' ? '资料缺口 · ' : ''}${review.reason}</p>
  </article>`)
}
function edits(t) {
  if (!hasEdits(t.manual) && !hasEdits(t.legacy_manual)) return ''
  const fields = (data,title) => hasEdits(data) ? html`<p>${title} · ${Object.keys(data).map(k => labels[k]).filter(Boolean).join('、')}</p>` : ''
  return html`<article>${fields(t.manual,'人工修改')}${fields(t.legacy_manual,'历史修改 · 来源不明')}
    ${button('撤销修改','undoTeacher',t.id,'plain')}</article>`
}
actions.teacher = id => {
  const t = get(id)
  const reviewed = Object.keys(t.reviews || {}).length > 0
  const override = [t.manual,t.legacy_manual].some(m => m?.match || m?.directions || m?.evidence)
  modal(t.name,html`<div class="split"><p>${unit(t)} · ${t.title}</p>
      <div class="row">${button('记录联系','fromTeacher',id)}${button('编辑导师','editTeacher',id,'primary','edit')}</div></div>
    ${facts({...t,research:summary(t)},{email:'邮箱',research:'研究方向',note:'备注'})}
    ${!reviewed || t.pending?.length || override ? html`<article><h3>匹配方向</h3>${status(t)} ${repr(t.directions)}
      ${t.pending?.length ? html`<p>待核实 · ${repr(t.pending)}</p>` : ''}
      ${judgment(t).map(text => html`<p>${text}</p>`)}
    </article>` : ''}
    ${reviewed && override ? html`<details><summary>查看原判断</summary>${reviews(t)}</details>` : reviews(t)}
    ${edits(t)}
    ${sources(t)}`)
}
actions.undoTeacher = id => modal('撤销修改',html`<p>将撤销所有修改，包括来源不明的历史修改。恢复最新资料和方向判断，保留收藏。</p>`,
  () => write('discovery.update',{id,reset:true}),'恢复最新资料')
const editValues = t => ({...t,research:research(t),evidence:judgment(t)})
actions.editTeacher = id => edit(id ? '编辑导师' : '添加导师',id ? 'discovery.update' : 'discovery.add',
  id ? editValues(get(id)) : {match:'unknown'},[
  ...(!id || get(id).source === 'manual' ? [['school','学校'],['department','院系']] : []),
  ['name','姓名','text','',true],['title','职称'],['email','邮箱'],['match','方向判断',matches],
  ['research','研究方向','area'],['directions','匹配方向','lines','每行一项'],...(id ? [['evidence','判断依据','lines','每行一项']] : []),
  ['homepage','个人主页网址'],['url','院系介绍页'],['note','备注','area']
],{prepare:data => {
  if (!id) filter = {...initial,match:'all'}
  else {
    const before = editValues(get(id))
    for (const key of Object.keys(data)) {
      if (key !== 'id' && JSON.stringify(before[key] ?? '') === JSON.stringify(data[key])) delete data[key]
    }
  }
  return data
}})
main.addEventListener('click', e => {
  const view = e.target.closest('[data-view]')?.dataset.view
  if (view === 'star') filter = {...initial,match:'all',fav:true}
  else if (view === 'faculty') filter = {...initial}
})
