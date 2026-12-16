import {mail} from './mail.js'
import {faculty} from './faculty.js'
import {contacts,compare} from './contacts.js'
import {explore} from './explore.js'
import {actions, api, ConnectionError, html, icon, show, main, state, replaceState, dialog} from './ui.js'
import {profile, projectReminder} from './profile.js'

const pages = {home:['概览', overview], profile:['个人档案', profile], explore:["研究探索", explore], faculty:['导师名单',faculty], mail:['材料与邮件',mail], contacts:["面试跟进", contacts], compare:["课题组对比", compare]}

function overview() {
  const {profile:p,contacts,teachers,drafts,interests} = state
  const active = teachers.filter(t => !t.archived)
  const agenda = contacts.filter(c => c.status !== 'closed' && (c.interview_at || c.next_step || c.status === 'following'))
    .sort((a,b) => (a.interview_at || '~').localeCompare(b.interview_at || '~'))
  const stats = [
    ['faculty','方向命中',active.filter(t => t.match === 'hit').length],
    ['star','我的收藏',active.filter(t => t.favorite).length],
    ['mail','待审草稿',drafts.filter(d => ['draft','failed'].includes(d.status)).length],
    ['contacts','正在跟进',contacts.filter(c => ['following','scheduled','interviewed'].includes(c.status)).length]
  ]
  const started = p.name || p.major || p.grade || p.goals
  return html`<header class="split"><h1>工作概览</h1>
    <span class="today">${icon('contacts')} ${new Date().toLocaleDateString('zh-CN',{year:'numeric',month:'long',day:'numeric',weekday:'long'})}</span>
    </header>
    ${projectReminder()}
    <div class="hero">
      <div class="intro"><div class="eyebrow">FIND AN ADVISOR</div>
      <h2>${started ? '你好'+(p.name ? '，'+p.name : '') : '从一份档案开始'}</h2>
      <p>${started ? (p.goals || '继续了解感兴趣的方向，跟进你的下一次交流。') :
        '记下你的经历和想法，探索方向，寻找导师。'}</p>
      <a class="button primary" href="${started ? '#faculty' : '#profile'}">${started ? '浏览导师' : '建立档案'} ${icon('arrow')}</a></div>
    </div>
    <section class="stats">${stats.map(([key,name,value]) => html`<a class="metric ${key}" href="#${key==='star'?'faculty':key}"
      data-view="${key}"><span class="symbol">${icon(key)}</span><div><small>${name}</small><strong>${value}</strong></div>${icon('right')}</a>`)}</section>
    <div class="columns">
      <section><div class="split"><h2>近期安排</h2><a href="#contacts">查看安排 ${icon('right')}</a></div>
      ${agenda.length ? agenda.slice(0,4).map(c => {
        const dt = Date.parse(c.interview_at)
        const day = Number.isFinite(dt) ? new Date(dt) : null
        return html`<a href="#contacts" class="entry">
          <div class="calendar">${day ? html`<small>${day.getMonth()+1} 月</small><b>${day.getDate()}</b>` : icon('contacts')}</div>
          <div><h3>${c.name} <small>${day ? day.toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'}) : c.interview_at || '时间待定'}</small></h3>
            <p>${c.next_step || c.remarks || '待跟进'}</p></div>${icon('right')}</a>`
      }) : html`<div class="brief"><span class="symbol">${icon('contacts')}</span>
        <div><h3>还没有安排</h3><p>收到回信后，可以直接记录面试时间和下一步。</p>
        <button class="plain" data-action="contact">${icon('plus')}添加联系人</button></div></div>`}
      </section>
      <section><div class="split"><h2>研究兴趣</h2><a href="#explore">去探索 ${icon('right')}</a></div>
      ${interests.length ? [...interests].reverse().slice(0,4).map(i => html`<a href="#explore" class="entry">
        <span class="symbol">${icon('explore')}</span><div><h3>${i.direction}</h3>
        <p>${[i.route,i.attitude || i.reason].filter(Boolean).join(' · ')}</p></div>${icon('right')}</a>`) :
        html`<div class="brief"><span class="symbol">${icon('explore')}</span>
        <div><h3>从好奇的方向出发</h3><p>随手记下一个想进一步了解的问题。</p>
        <button class="plain" data-action="interest">${icon('plus')}添加兴趣</button></div></div>`}
      </section>
    </div>`
}
function renderMenu(route) {
  const menu = document.querySelector('aside')
  const p = state.profile
  show(menu,html`<a class="brand" href="#home"><img src="logo.svg" alt="" width="38" height="38">
      <div><b>寻师手册</b><small>Find an Advisor</small></div></a>
    <nav>${Object.entries(pages).map(([key,[name]]) =>
      html`${key==='profile' || key==='faculty' ? html`<span class="group">${key==='profile' ? '自我探索' : '联系与选择'}</span>` : ''}
      <a href="#${key}" aria-current="${key === route ? 'page' : 'false'}">${icon(key)}${name}</a>`)}</nav>
    <div class="local"><button class="plain" data-action="refresh">${icon('refresh')}刷新数据</button>
      <small>本机存储</small></div>
    <a class="account" href="#profile"><span>${p.name?.slice?.(0,1) || icon('profile')}</span>
      <div><b>${p.name || '我的档案'}</b><small>${[p.school,p.grade].filter(Boolean).join(' · ') || '编辑个人资料'}</small></div>${icon('right')}</a>`)
  const nav = menu.querySelector('nav')
  const current = nav.querySelector('[aria-current=page]')
  nav.scrollLeft = current.offsetLeft + current.offsetWidth/2 - nav.offsetWidth/2
}
actions.reload = () => location.reload()
actions.refresh = async () => {
  const hash = location.hash.slice(1)
  const route = Object.hasOwn(pages, hash) ? hash : 'home'
  const [title, render] = pages[route]
  try {
    const snapshot = await api()
    if (location.hash.slice(1) !== hash) return
    replaceState(snapshot)
    renderMenu(route)
    document.title = title + ' · 寻师手册'
    const content = await render()
    if (content && location.hash.slice(1) === hash) show(main, content)
  } catch (err) {
    if (location.hash.slice(1) !== hash) return
    if (err instanceof ConnectionError) {
      show(main, html`<h2>无法连接本地服务</h2><p>请确认本地服务仍在运行。</p><button data-action="refresh">重新连接</button>`)
    } else {
      show(main, html`<h2>暂时无法显示「${title}」</h2><p>请重新加载页面。若仍无法显示，请重启面板。</p><button data-action="reload">重新加载</button>`)
    }
  }
}
window.onhashchange = () => {
  dialog.close()
  window.scrollTo(0, 0)
  actions.refresh()
}
actions.refresh()
