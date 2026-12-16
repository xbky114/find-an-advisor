import {actions, badge, button, edit, empty, facts, heading, html, icon, label, link as webLink, main, modal, options, repr, show, split, state, write} from './ui.js'

const matches = {hit:'命中',miss:'未命中',unknown:'信息不足'}
const labels = {name:'姓名',title:'职称',research:'研究方向',email:'邮箱',homepage:'个人主页',url:'院系介绍页',
  match:'方向判断',directions:'匹配方向',evidence:'判断依据',note:'备注'}
const initial = {match:'hit', q:'', unit:'', direction:'', fav:false}
let filter = {...initial}
const unit = t => [t.school,t.department].filter(Boolean).join(' · ') || '未填院系'
const get = id => state.teachers.find(t => t.id === id)
const status = t => badge(label(matches,t.match),t.match === 'hit' ? '' : t.match === 'miss' ? 'neutral' : 'warn')
const research = t => t.source === 'manual' || t.curated || Object.hasOwn(t.manual || {},'research')
  || Object.hasOwn(t.legacy_manual || {},'research') ? t.research : ''
const summary = t => research(t) || (t.curated?.research === '' ? '信息不足' : '—')
const judgment = t => t.manual?.evidence ?? t.legacy_manual?.evidence ?? []
const hasEdits = changes => Object.keys(changes || {}).length > 0
const provenance = (t,...keys) => html`
  ${keys.some(k => Object.hasOwn(t.manual || {},k)) ? html`<small>人工修改</small>` : ''}
  ${keys.some(k => Object.hasOwn(t.legacy_manual || {},k)) ? html`<small>历史修改 · 来源不明</small>` : ''}`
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
const directoryOnly = t => t.directory_only ?? (t.source === 'manual' && t.url && !t.homepage)
function homepageLabel(t) {
  if (t.homepage === t.curated?.homepage) return '独立主页'
  if (!directoryOnly(t) && t.homepage === t.original?.url) return '院系详情页'
  return '个人主页'
}
function homepage(t) {
  if (!t.homepage && directoryOnly(t)) return link(t.url,'目录来源')
  return link(t.homepage,homepageLabel(t))
}

function tableRow(t) {
  return html`<tr><td><div class="person">
    <button type="button" data-action="star" data-key="${t.id}" class="plain star" aria-label="收藏${t.name}" aria-pressed="${!!t.favorite}">${icon('star')}</button>
    ${button(t.name || '未命名','teacher',t.id,'plain teacher')}</div>${provenance(t,'name','school','department','note')}</td>
    <td>${t.title || '—'}${provenance(t,'title')}</td><td>${summary(t)}${provenance(t,'research')}</td>
    <td>${t.match === 'hit' && t.directions.length ? t.directions.map(d => badge(d)) : status(t)}
      ${provenance(t,'match','directions','evidence')}${t.source==='manual' ? badge('手动录入','neutral') : ''}</td>
    <td>${t.email || '—'}${provenance(t,'email')}</td><td>${homepage(t)}${provenance(t,'homepage','url')}</td></tr>`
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
  return html`${heading('导师名单','按院系浏览，点击姓名查看匹配依据和访问记录。',[
      button('添加导师','editTeacher','','primary','plus'), reports.length ? button('覆盖报告','reports') : '', reports.length ? button('重新匹配','rematch','','','refresh') : '',
    ])}
    ${reports.length ? html`<div class="row">
      ${badge(complete ? '目录人数已核对' : '未完成或总数待核实',complete ? '' : 'warn')}
      <small>${reports.length} 个院系 · ${failures} 项访问失败 · ${pending} 人待语义复核</small></div>` : ''}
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
],{before:html`<p>对全部已采集院系追加方向，使用已保存的网页预筛，保留人工判断。请让助手继续逐人复核语义、补查新院系。</p>`,
  prepare:data => ({directions:split(data.directions)})})

const visitKinds = {directory:'目录',profile:'院系详情页',homepage:'候选主页'}
const visits = items => items?.map(v => html`<p>${label(visitKinds,v.kind)} ${badge(v.ok ? '访问成功' : v.error || '访问失败',v.ok ? '' : 'warn')}
  ${link(v.url)} · ${v.date}</p>`)
actions.reports = () => modal('覆盖报告',state.coverage.map(r => html`<article>
  <h3>${unit(r)} ${badge(r.status,r.complete ? '' : 'warn')}</h3>
  <p>目录识别 ${r.total ?? '—'} / ${r.expected ?? '总数未知'} 人 · 院系详情页成功 ${r.profiles_ok ?? '—'}</p>
  <p>候选主页发现 ${r.homepages ?? '—'} · 访问成功 ${r.homepages_ok ?? '—'} · 独立主页已确认 ${r.homepages_confirmed ?? '—'}</p>
  <p>命中 ${r.hit} · 未命中 ${r.miss} · 信息不足 ${r.unknown} · 待语义复核 ${r.pending} · 历史保留 ${r.retained}</p>
  <p>目标方向 · ${repr(r.targets)}</p>
  <p>缺失字段 · ${Object.entries(r.missing||{}).map(([k,v]) => label(labels,k)+' '+v).join(' · ')}</p>
  ${r.gaps?.map(g => html`<p>${g}</p>`)}${visits(r.failures)}
  <details><summary>目录入口与已遍历页面</summary>
    ${[...new Set([...(r.entries||[]),...(r.pages||[])])].map(u => html`<p>${link(u)}</p>`)}
  </details></article>`))
function citation(quote, url) {
  return quote ? html`<p>“${quote}” · ${link(url,'查看原文')}</p>` : ''
}
function reviews(t) {
  return Object.entries(t.reviews || {}).map(([direction, review]) => html`<article aria-label="${direction}">
    <h3>${direction} ${status(review)}</h3>
    <p>${review.match==='unknown' ? '资料缺口 · ' : ''}${review.reason}</p>
    ${citation(review.quote,review.source)}
  </article>`)
}
function edits(t) {
  if (!hasEdits(t.manual) && !hasEdits(t.legacy_manual)) return ''
  const fields = (data,title) => hasEdits(data) ? html`<h3>${title}</h3>
    ${facts({...data,match:label(matches,data.match)},labels)}` : ''
  return html`<article>${fields(t.manual,'人工修改')}${fields(t.legacy_manual,'历史修改 · 来源不明')}
    <details><summary>原始资料</summary>${facts(t.original,{name:'姓名',title:'职称',email:'邮箱',url:'来源网址'})}</details>
    ${button('撤销修改','undoTeacher',t.id,'plain')}</article>`
}
actions.teacher = id => {
  const t = get(id)
  modal(t.name,html`<div class="split"><p>${unit(t)} · ${t.title}</p>
      <div class="row">${button('记录联系','fromTeacher',id)}${button('编辑导师','editTeacher',id,'primary','edit')}</div></div>
    ${facts({...t,research:summary(t)},{email:'邮箱',research:'研究方向',note:'备注'})}
    ${t.curated?.research ? html`<article><h3>研究方向 · 助手整理</h3>
      ${t.curated.research !== research(t) ? html`<p>${t.curated.research}</p>` : ''}
      ${citation(t.curated.research_quote,t.curated.research_source)}</article>` : ''}
    <article><h3>匹配方向</h3>${status(t)} ${repr(t.directions)}
      ${t.pending?.length ? html`<p>待语义复核 · ${repr(t.pending)}</p>` : ''}
      ${judgment(t).map(text => html`<p>${text}</p>`)}
    </article>
    ${Object.keys(t.reviews || {}).length ? html`<article><h3>匹配依据 · 助手复核</h3>${reviews(t)}</article>` : ''}
    ${edits(t)}
    <article><h3>来源与访问情况</h3>
      <p>${directoryOnly(t) ? '目录来源' : '院系详情页'} · ${link(t.original?.url || t.url)}</p>
      ${t.homepage && t.homepage !== t.original?.url ? html`<p>${homepageLabel(t)} · ${link(t.homepage)}</p>` : ''}
      <p>采集时间 · ${t.collected_at || '—'}</p>${visits(t.visits)}
      ${t.papers?.length ? html`<details><summary>论文标题</summary>${t.papers.map(p => html`<p>${p}</p>`)}</details>` : ''}
    </article>`)
}
actions.undoTeacher = id => modal('撤销修改',html`<p>将撤销所有修改，包括来源不明的历史修改。恢复最新资料和方向判断，保留收藏。</p>`,
  () => write('discovery.update',{id,reset:true}),'恢复最新资料')
actions.editTeacher = id => edit(id ? '编辑导师' : '添加导师',id ? 'discovery.update' : 'discovery.add',
  id ? {...get(id),research:research(get(id)),evidence:judgment(get(id))} : {match:'unknown'},[
  ...(!id || get(id).source === 'manual' ? [['school','学校'],['department','院系']] : []),
  ['name','姓名','text','',true],['title','职称'],['email','邮箱'],['match','方向判断',matches],
  ['research','研究方向','area'],['directions','匹配方向','lines','每行一项'],...(id ? [['evidence','判断依据','lines','每行一项']] : []),
  ['homepage','个人主页网址'],['url','院系介绍页'],['note','备注','area']
],{prepare:data => {
  if (!id) filter = {...initial,match:'all'}
  else {
    const t = get(id)
    const before = {...t,research:research(t),evidence:judgment(t)}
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
