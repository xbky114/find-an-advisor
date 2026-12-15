import {actions, api, badge, button, dialog, edit, empty, heading, html, label, main, modal, notice, state, write} from './ui.js'

const kinds = {cv:'简历',ppt:'科研汇报',letter:'套磁信'}
const stages = {draft:'草稿',sent:'已发送',failed:'发送失败',sending:'发送中',uncertain:'投递结果待核实'}
const name = d => state.teachers.find(t => t.id === d.teacher_id)?.name || '未知导师'
const path = id => state.materials.find(m => m.id === id)?.path || '材料缺失'
const editable = d => d.status === 'draft' || d.status === 'failed'
const draft = id => state.drafts.find(d => d.id === id)
const checked = (node,key) => [...node.querySelectorAll('input[name="'+key+'"]:checked')].map(c => c.value)
let selected = null

function selection(m, attached) {
  return html`<label class="check"><input type="checkbox" name="attachments" value="${m.id}" ${attached.includes(m.id) ? 'checked' : ''}>
    ${label(kinds,m.kind)} ${m.path}</label>`
}
function attachments(attached = []) {
  const files = state.materials.filter(m => ['cv','ppt'].includes(m.kind))
  return html`<article class="stack"><h3>附件</h3>${files.length ? files.map(m => selection(m,attached)) :
    html`<p>暂无简历或汇报文件。请在对话中让助手制作材料。</p>`}</article>`
}
function troubles(d) {
  return html`${d.issues?.map(issue => html`<p class="issue">${issue}</p>`)}
    ${d.error ? html`<p class="issue">${d.error}</p>` : ''}`
}
function status(d) {
  return badge(label(stages,d.status),d.status === 'sent' ? '' : d.status === 'draft' ? 'neutral' : 'warn')
}
function body(d, teacher, attachmentPath) {
  return html`<p>${[teacher?.school,teacher?.department].filter(Boolean).join(' · ')}</p>
    ${teacher?.email !== d.to ? html`<p>名单邮箱 · ${teacher?.email || '待核实'}</p>` : ''}
    <p>收件人 · ${d.to || '邮箱待补充'}</p>
    <p>称谓 · ${d.salutation}</p><p>主题 · ${d.subject}</p>
    <div class="letter prose">${d.body}</div>
    <p>附件 · ${d.attachments.length ? d.attachments.map(attachmentPath).join('、') : '无'}</p>`
}
function card(d) {
  return html`<article>
    <div class="split"><div class="row">
      ${editable(d) ? html`<input type="checkbox" name="drafts" aria-label="选中${name(d)}的草稿" value="${d.id}"
        ${!selected || selected.has(d.id) ? 'checked' : ''}>` : ''}
      <h3>${name(d)}</h3>${status(d)}
    </div>${editable(d) ? html`<button type="button" data-key="${d.id}" data-action="editDraft" aria-label="编辑${name(d)}的草稿">编辑草稿</button>` : ''}</div>
    <p>${d.to || '邮箱待补充'} · ${d.subject} · ${d.attachments.length} 个附件</p>
    ${troubles(d)}
    ${d.export_path ? html`<p>已导出 · ${d.export_path} ${button('复制路径','copy',d.export_path,'plain')}</p>` : ''}
    <details><summary>查看正文与附件</summary>${body(d,state.teachers.find(t => t.id === d.teacher_id),path)}</details>
  </article>`
}
export function mail() {
  const materials = state.materials
  return html`${heading('材料与邮件','先选择导师，再逐封检查。新建或修改草稿均不会发信。',
      button('新建草稿','prepare','','primary','plus'))}
    <section><div class="split"><h2>申请材料</h2>${badge(materials.length+' 份','neutral')}</div>
      ${materials.length ? materials.map(m => html`<article>
        <div class="split"><h3>${label(kinds,m.kind)} ${m.teacher_id ? ' · '+name(m) : ''} ${m.language}</h3>
          ${button('复制路径','copy',m.path)}</div><p>${m.path}</p>
        ${m.body ? html`<details><summary>${m.subject}</summary><div class="letter prose">${m.body}</div></details>` : ''}
      </article>`) : html`<p>在对话中请助手制作简历、套磁信或汇报 PPT。完成后可在这里查看文件路径。</p>`}</section>
    <section><div class="split"><h2>联系邮件</h2>
      ${state.drafts.some(editable) ? html`<div class="row">
        ${button('全选待审','pickDrafts','all','plain')}${button('清空选择','pickDrafts','','plain')}
        ${button('统一审核','review','','primary','mail')}</div>` : ''}</div>
      ${state.drafts.length ? [...state.drafts].reverse().map(card) :
        empty('还没有草稿','可以先用通用正文建一批草稿，再逐封编辑或套用已制作的套磁信。',
          html`<a class="button" href="#faculty">查看导师名单</a>`)}</section>`
}
actions.copy = async text => { await navigator.clipboard.writeText(text); notice('已复制文件路径') }
actions.pickDrafts = mode => {
  const boxes = main.querySelectorAll('[name=drafts]')
  boxes.forEach(box => { box.checked = mode === 'all' })
  selected = new Set(checked(main,'drafts'))
}
main.addEventListener('change',e => {
  if (e.target.name === 'drafts') selected = new Set(checked(main,'drafts'))
})
function scopeCount() {
  dialog.querySelector('#count').textContent = '已选 '+checked(dialog,'teachers').length+' 人'
}
actions.pickTeachers = key => {
  for (const box of dialog.querySelectorAll('[name=teachers]')) {
    if (key === 'hits') box.checked = box.dataset.hit === 'true'
    else if (key === 'clear') box.checked = false
    else if (!box.closest('label').hidden) box.checked = true
  }
  scopeCount()
}
actions.prepare = () => {
  const teachers = state.teachers.filter(t => !t.archived)
  if (!teachers.length) return modal('新建草稿',empty('请先添加导师','在导师名单里手动录入，或请助手搜索目标学校和方向。',
    html`<a class="button" href="#faculty">去添加导师</a>`))
  modal('选择联系范围',html`<p>默认选择全部命中者。搜索会保留已勾选的人，可清空后只选搜索结果。</p>
    <div class="row picker">
      <input type="search" aria-label="搜索联系对象" placeholder="搜索学校、院系、方向或姓名">
      ${button('选中搜索结果','pickTeachers','visible')}${button('全部命中','pickTeachers','hits')}
      ${button('清空选择','pickTeachers','clear','plain')}<b id="count"></b>
    </div>
    <div class="recipients">${teachers.map(t => html`<label class="check">
      <input type="checkbox" value="${t.id}" name="teachers" data-hit="${t.match==='hit'}" ${t.match==='hit'?'checked':''}>
      <span><b>${t.name}</b> ${t.school} ${t.department} ${t.directions.join('、')}<small>${t.email || '邮箱待补充'}</small></span>
      ${t.match==='hit'?badge('命中'):badge(t.match==='miss'?'未命中':'信息不足','neutral')}
    </label>`)}</div>
    ${attachments()}
    <p>附件会应用到本批次所有草稿。默认使用通用请求，稍后可逐封套用个性化内容。</p>`,
    async form => {
      const teacher_ids = checked(form,'teachers')
      if (!teacher_ids.length) throw new Error('请勾选至少一位导师')
      const result = await api('mail.prepare',{teacher_ids,attachments:checked(form,'attachments')})
      selected = new Set(result.drafts.map(d => d.id))
      await actions.refresh()
      notice('已生成 '+selected.size+' 封草稿，尚未发送')
    },'生成草稿')
  scopeCount()
  dialog.querySelector('form').oninput = e => {
    if (e.target.type === 'search') {
      for (const row of dialog.querySelectorAll('.recipients label'))
        row.hidden = !row.textContent.toLowerCase().includes(e.target.value.trim().toLowerCase())
    }
    scopeCount()
  }
}
actions.editDraft = id => {
  const d = draft(id)
  const letters = state.materials.filter(m => m.kind === 'letter' && m.teacher_id === d.teacher_id)
  edit('编辑草稿 · '+name(d),'mail.update',d,[
    ['to','收件邮箱'],['salutation','称谓'],['subject','主题'],['body','正文','area']
  ],{
    before:html`${troubles(d)}<p>正文首行应包含完整称谓。修改后需要重新审核。</p>
      ${letters.map(m => html`<p>${m.path} ${button('套用这封信','useLetter',m.id,'plain')}</p>`)}`,
    after:attachments(d.attachments),prepare:(data,form) => ({...data,attachments:checked(form,'attachments')})
  })
}
actions.useLetter = id => {
  const m = state.materials.find(item => item.id === id)
  for (const key of ['subject','salutation','body']) dialog.querySelector('form').elements[key].value = m[key]
}
actions.review = async () => {
  const draft_ids = checked(main,'drafts')
  if (!draft_ids.length) throw new Error('请先勾选要审核的草稿')
  const result = await api('mail.review',{draft_ids})
  const {drafts,eligible,configured,review_id,teachers,materials} = result
  const next = configured ? '确认发送 '+eligible.length+' 封' : '导出可编辑草稿'
  modal('统一审核',html`<p>本次选择 ${drafts.length} 封，可${configured?'发送':'导出'} ${eligible.length} 封。存在问题的邮件会跳过。</p>
    ${configured ? '' : html`<p>未配置邮件服务。仅导出到本地，邮件保持未发送状态。</p>`}
    ${drafts.map(d => html`<article>
      <div class="row"><h3>${teachers[d.teacher_id].name}</h3>${status(d)}${eligible.includes(d.id)?badge('可处理'):badge('跳过','warn')}</div>
      ${troubles(d)}${body(d,teachers[d.teacher_id],id => materials[id].path)}</article>`)}
    ${eligible.length && configured ? html`<article>
      <label class="check"><input name="approve" type="checkbox" required>我已逐封核对收件人、正文与附件，同意发送本批次内通过检查的邮件。</label></article>` : ''}
    ${configured && eligible.length ? button('仅导出草稿','export','','plain') : ''}`,
    eligible.length ? () => deliver(configured ? 'mail.send' : 'mail.export',
      configured ? {review_id,confirm:true} : {draft_ids}) : null,next)
  const approve = dialog.querySelector('[name=approve]')
  if (approve) {
    const send = dialog.querySelector('[type=submit]')
    send.disabled = true
    approve.onchange = () => { send.disabled = !approve.checked }
  }
}
actions.export = async () => {
  await deliver('mail.export',{draft_ids:checked(main,'drafts')})
  dialog.close()
}
async function deliver(action, payload) {
  const result = await api(action,payload)
  selected = new Set(result.drafts.filter(d => d.status==='failed').map(d => d.id))
  await actions.refresh()
  notice(action === 'mail.export' ? '已导出 '+result.exported+' 封，未发送' :
    '发送 '+result.sent+' 封 · 失败 '+result.failed+' 封 · 待核实 '+result.uncertain+' 封 · 导出 '+result.exported+' 封')
}
