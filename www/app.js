import {mail} from './mail.js'
import {faculty} from './faculty.js'
import {contacts,compare} from './contacts.js'
import {explore} from './explore.js'
import {actions, api, badge, button, ConnectionError, date, dialog, html, icon, main, modal, notice, replaceState, resetTransient, show, state} from './ui.js'
import {profile, projectReminder} from './profile.js'

const pages = {home:['概览', overview], profile:['个人档案', profile], explore:["研究探索", explore], faculty:['导师名单',faculty], mail:['材料与邮件',mail], contacts:["面试跟进", contacts], compare:["课题组对比", compare]}

function workspaceList(recent, currentPath) {
  if (!recent.length) {
    return html`<p class="muted">还没有最近使用过的工作区。请在下方输入本机文件夹路径打开或新建。</p>`
  }
  return html`<div class="workspace-list">${recent.map(item => {
    const active = Boolean(currentPath && item.path === currentPath)
    return html`<div class="workspace-item ${active ? 'current' : ''} ${item.exists ? '' : 'missing'}">
      <div class="workspace-info">
        <div class="row">
          <b>${item.name}</b>
          ${active ? badge('当前') : ''}
          ${!item.exists ? badge('目录已移动或删除', 'warn') : (!item.has_db ? badge('尚无档案', 'neutral') : '')}
        </div>
        <small class="workspace-path" title="${item.path}">${item.path}</small>
        ${item.last_opened ? html`<small class="muted">最近打开：${date(item.last_opened)}</small>` : ''}
      </div>
      <div class="row workspace-actions">
        ${item.exists && !active ? button('打开', 'switchWorkspace', item.path) : ''}
        ${!active ? button('移除', 'removeWorkspace', item.path, 'plain danger') : ''}
      </div>
    </div>`
  })}</div>`
}

function workspaceDirFields(createChecked = false) {
  return html`<div class="fields">
    <div class="wide">
      <label>本机文件夹路径
        <div class="path-input-row">
          <input type="text" name="path" placeholder="例如：D:\\Applications\\2026暑研 或 ~/advisor-2026" autocomplete="off" required>
          ${button('浏览文件夹', 'toggleFsBrowser', '', '', 'folder')}
        </div>
      </label>
      <div class="fs-browser" data-fs-browser hidden></div>
    </div>
    <label class="check wide">
      <input type="checkbox" name="create" ${createChecked ? 'checked' : ''}>目录不存在时自动新建
    </label>
  </div>`
}

function renderFsBrowser(container, data) {
  const crumbs = data.breadcrumbs || []
  const shortcuts = data.shortcuts || []
  const entries = data.entries || []
  show(container, html`
    <div class="fs-head">
      <div class="row fs-shortcuts">
        ${shortcuts.map(s => html`<button type="button" class="plain fs-chip ${data.path === s.path || (s.path === '__roots__' && !data.path) ? 'active' : ''}" data-action="fsNavigate" data-key="${s.path}">${s.label}</button>`)}
      </div>
      <div class="row">
        ${data.parent ? html`<button type="button" class="plain" data-action="fsNavigate" data-key="${data.parent}">上一级</button>` : ''}
        <button type="button" class="plain" data-action="closeFsBrowser" aria-label="收起目录浏览">${icon('close')}</button>
      </div>
    </div>
    <div class="fs-crumbs" aria-label="当前路径">
      ${crumbs.map((c, idx) => html`${idx > 0 ? html`<span class="fs-sep">/</span>` : ''}<button type="button" class="plain fs-crumb" data-action="fsNavigate" data-key="${c.path}">${c.label}</button>`)}
    </div>
    <div class="fs-list" role="list">
      ${entries.length ? entries.map(item => item.restricted
        ? html`<div class="fs-entry restricted" role="listitem">
            <span class="fs-name">${icon('folder')}${item.name}</span>
            ${badge('技能目录不可选', 'neutral')}
          </div>`
        : html`<button type="button" class="fs-entry" role="listitem" data-action="fsNavigate" data-key="${item.path}">
            <span class="fs-name">${icon('folder')}${item.name}</span>
            <span class="row">${item.has_db ? badge('已有档案') : ''}${icon('right')}</span>
          </button>`)
        : html`<div class="fs-empty muted">此目录下没有子文件夹</div>`}
      ${data.truncated ? html`<div class="fs-note muted">仅显示前 300 个子文件夹，可在上方输入完整路径。</div>` : ''}
    </div>
    <div class="fs-foot">
      <div class="fs-current" title="${data.path || '请选择磁盘'}">
        <small>${data.path || '请先选择一个磁盘进入'}</small>
        ${data.has_db ? badge('已有档案') : ''}
      </div>
      <div class="row">
        <button type="button" data-action="fsPick" data-key="${data.path}" ${!data.can_select || !data.path ? 'disabled' : ''}>填入路径</button>
        <button type="button" class="primary" data-action="fsOpen" data-key="${data.path}" ${!data.can_select || !data.path ? 'disabled' : ''}>直接打开此目录</button>
      </div>
    </div>`)
}

async function loadFsBrowser(container, path = '') {
  container.hidden = false
  show(container, html`<div class="fs-empty muted">正在读取本机文件夹…</div>`)
  const data = await api('workspace.browse', path ? {path} : {})
  renderFsBrowser(container, data)
}

function onboarding() {
  const ws = state.workspace || {recent: []}
  const recent = ws.recent || []
  return html`<header class="split">
      <div><h1>选择申请工作区</h1><p>所有档案、导师名单与套磁草稿均保存在你指定的本机文件夹内。</p></div>
      <div class="row">${button('刷新列表', 'refresh', '', '', 'refresh')}</div>
    </header>
    <div class="hero onboarding-hero">
      <div class="intro">
        <div class="eyebrow">WORKSPACE SETUP</div>
        <h2>先选定一个本机文件夹</h2>
        <p>为避免在桌面或技能目录悄悄生成空数据库，面板在选定工作区前不会写入任何文件。</p>
      </div>
    </div>
    <div class="columns onboarding-grid">
      <section>
        <div class="split"><h2>打开或新建本地文件夹</h2></div>
        <form class="stack onboarding-form" data-workspace-form>
          ${workspaceDirFields(true)}
          <div role="alert"></div>
          <div class="row">
            <button type="submit" class="primary">${icon('folder')}打开工作区</button>
          </div>
        </form>
      </section>
      <section>
        <div class="split"><h2>或者先在对话中建档</h2></div>
        <div class="brief">
          <span class="symbol">${icon('explore')}</span>
          <div>
            <h3>和助手一起整理申请资料</h3>
            <p>在你准备存放申请资料的文件夹里让助手建立档案或查找导师后，该目录会自动出现在这里，点击「刷新列表」即可一键进入。</p>
          </div>
        </div>
      </section>
    </div>
    ${recent.length ? html`<section>
      <div class="split"><h2>最近工作区</h2><small class="muted">移除记录不会删除磁盘文件</small></div>
      ${workspaceList(recent, null)}
    </section>` : ''}`
}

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
  const p = state.profile || {}
  const ws = state.workspace
  show(menu,html`<a class="brand" href="#home"><img src="logo.svg" alt="" width="38" height="38">
      <div><b>寻师手册</b><small>Find an Advisor</small></div></a>
    ${ws ? html`<div class="workspace-bar ${ws.ready ? '' : 'empty-ws'}" title="${ws.path || '尚未选择工作区目录'}">
      <div class="workspace-meta">
        <span class="workspace-label">${icon('folder')}工作区</span>
        <b>${ws.ready ? (ws.name || ws.path) : '未选择工作区'}</b>
      </div>
      <button type="button" class="plain workspace-trigger" data-action="workspaceModal">切换</button>
    </div>` : ''}
    <nav>${Object.entries(pages).map(([key,[name]]) =>
      html`${key==='profile' || key==='faculty' ? html`<span class="group">${key==='profile' ? '自我探索' : '联系与选择'}</span>` : ''}
      <a href="#${key}" aria-current="${key === route ? 'page' : 'false'}">${icon(key)}${name}</a>`)}</nav>
    <div class="local"><button class="plain" data-action="refresh">${icon('refresh')}刷新数据</button>
      <small>本机存储</small></div>
    <a class="account" href="#profile"><span>${p.name?.slice?.(0,1) || icon('profile')}</span>
      <div><b>${p.name || '我的档案'}</b><small>${[p.school,p.grade].filter(Boolean).join(' · ') || '编辑个人资料'}</small></div>${icon('right')}</a>`)
  const nav = menu.querySelector('nav')
  const current = nav.querySelector('[aria-current=page]')
  if (current) nav.scrollLeft = current.offsetLeft + current.offsetWidth/2 - nav.offsetWidth/2
}

async function renderCurrent(hash) {
  const route = Object.hasOwn(pages, hash) ? hash : 'home'
  const [title, render] = pages[route]
  renderMenu(route)
  if (state.workspace && !state.workspace.ready) {
    document.title = '选择工作区 · 寻师手册'
    show(main, onboarding())
    return
  }
  document.title = title + ' · 寻师手册'
  const content = await render()
  if (content && location.hash.slice(1) === hash) show(main, content)
}

async function switchToWorkspace(path, create = false) {
  const snapshot = await api('workspace.switch', {path, create})
  if (dialog.open) dialog.close()
  resetTransient()
  window.scrollTo(0, 0)
  replaceState(snapshot)
  await renderCurrent(location.hash.slice(1))
  notice('已切换至「' + (snapshot.workspace?.name || path) + '」')
}

async function submitWorkspaceForm(form) {
  const path = form.elements.path.value.trim()
  const create = form.elements.create.checked
  await switchToWorkspace(path, create)
}

function applyWorkspaceUpdate(workspace) {
  if (workspace) state.workspace = workspace
  const hash = location.hash.slice(1)
  const route = Object.hasOwn(pages, hash) ? hash : 'home'
  renderMenu(route)
  if (state.workspace && !state.workspace.ready) show(main, onboarding())
}

function renderWorkspaceModal() {
  const ws = state.workspace || {ready: false, path: null, recent: []}
  modal('切换工作区', html`
    <article class="stack">
      <div class="split">
        <h3>最近工作区</h3>
        <div class="row">
          <small class="muted">移除仅清理列表，不删除磁盘文件</small>
          ${button('刷新列表', 'refreshWorkspaces', '', 'plain', 'refresh')}
        </div>
      </div>
      ${workspaceList(ws.recent || [], ws.ready ? ws.path : null)}
    </article>
    <article class="stack">
      <h3>打开或新建其他目录</h3>
      ${workspaceDirFields(false)}
    </article>`, submitWorkspaceForm, '打开目录')
}

actions.workspaceModal = async () => {
  const result = await api('workspace.refresh', {})
  applyWorkspaceUpdate(result.workspace)
  renderWorkspaceModal()
}

actions.refreshWorkspaces = async () => {
  const result = await api('workspace.refresh', {})
  applyWorkspaceUpdate(result.workspace)
  if (dialog.open) renderWorkspaceModal()
  notice('已刷新工作区列表')
}

actions.switchWorkspace = async path => {
  await switchToWorkspace(path, false)
}

actions.removeWorkspace = async path => {
  const result = await api('workspace.remove', {path})
  applyWorkspaceUpdate(result.workspace)
  if (dialog.open) renderWorkspaceModal()
  notice('已从最近列表移除（未删除磁盘文件）')
}

actions.toggleFsBrowser = async (_key, control) => {
  const form = control.closest('form')
  const box = form?.querySelector('[data-fs-browser]')
  if (!box) return
  if (!box.hidden) {
    box.hidden = true
    return
  }
  const typed = form.elements.path?.value?.trim() || ''
  try {
    await loadFsBrowser(box, typed)
  } catch {
    await loadFsBrowser(box, '')
  }
}

actions.closeFsBrowser = (_key, control) => {
  const box = control.closest('[data-fs-browser]')
  if (box) box.hidden = true
}

actions.fsNavigate = async (path, control) => {
  const box = control.closest('[data-fs-browser]')
  if (!box) return
  await loadFsBrowser(box, path)
}

actions.fsPick = (path, control) => {
  const form = control.closest('form')
  const box = control.closest('[data-fs-browser]')
  if (form?.elements?.path && path) {
    form.elements.path.value = path
    form.elements.path.focus()
  }
  if (box) box.hidden = true
}

actions.fsOpen = async path => {
  if (!path) return
  await switchToWorkspace(path, false)
}

document.addEventListener('submit', async e => {
  const form = e.target.closest('form[data-workspace-form]')
  if (!form || form.inert) return
  e.preventDefault()
  const alertBox = form.querySelector('[role=alert]')
  if (alertBox) alertBox.textContent = ''
  try {
    form.inert = true
    await submitWorkspaceForm(form)
  } catch (err) {
    if (alertBox) alertBox.textContent = err.message
    else notice(err.message, true)
  } finally {
    form.inert = false
  }
})

actions.reload = () => location.reload()
actions.refresh = async () => {
  const hash = location.hash.slice(1)
  const route = Object.hasOwn(pages, hash) ? hash : 'home'
  const [title] = pages[route]
  try {
    const snapshot = await api()
    if (location.hash.slice(1) !== hash) return
    replaceState(snapshot)
    await renderCurrent(hash)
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
