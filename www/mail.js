import {actions, api, badge, button, dialog, edit, empty, fields, heading, html, label, main, modal, notice, onReset, options, show, state, values, write} from './ui.js'

const fileKinds = {cv:'简历',transcript:'成绩单',ppt:'科研汇报',other:'其他材料'}
const kinds = {...fileKinds,letter:'套磁信'}
const formats = {cv:'.pdf,.docx',transcript:'.pdf,.docx,.xlsx,.jpg,.jpeg,.png',ppt:'.pptx,.pdf',
  other:'.pdf,.docx,.pptx,.xlsx,.jpg,.jpeg,.png'}
const filename = path => path.split(/[\\/]/).pop()
const languages = {zh:'中文',en:'英文'}
const stages = {draft:'草稿',sent:'已发送',failed:'发送失败',sending:'发送中',uncertain:'投递结果待核实'}
const name = d => state.teachers.find(t => t.id === d.teacher_id)?.name || '未知导师'
const path = id => state.materials.find(m => m.id === id)?.path || '材料缺失'
// A server started before templates were introduced can still serve the latest JS.
// It has neither the template workflow nor the registered-file download route.
const supportsTemplates = () => Array.isArray(state.mail_templates)
const editable = d => supportsTemplates() && (d.status === 'draft' || d.status === 'failed')
const draft = id => state.drafts.find(d => d.id === id)
const checked = (node,key) => [...node.querySelectorAll('input[name="'+key+'"]:checked')].map(c => c.value)
let selected = null
onReset(() => { selected = null })

function uploadFields() {
  return html`<div class="row upload">
    <label>附件类型<select name="kind">${options(fileKinds,'cv')}</select></label>
    <label>本地文件<input type="file" name="file" accept="${formats.cv}"></label>
  </div><small>单个文件最多 25 MiB。保存独立副本到本机，取消草稿时仍保留副本。</small>`
}
async function upload(form) {
  const {kind,file} = form.elements
  const source = file.files[0]
  if (!source) throw new Error('请选择要保存的文件')
  if (!source.size || source.size > 25*1024*1024) throw new Error('文件不能为空或超过 25 MiB')
  const response = await fetch('/api/attachments',{method:'POST',body:source,headers:{
    'Content-Type':'application/octet-stream','X-Attachment-Name':encodeURIComponent(source.name),
    'X-Attachment-Kind':kind.value
  }})
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '保存附件失败')
  file.value = ''
  await actions.refresh()
  return result.id
}
actions.upload = () => modal('上传通用附件',uploadFields(),async form => {
  await upload(form)
  notice('已保存到本机，可在准备草稿时勾选')
},'保存到本机')
function choices(attached) {
  const files = state.materials.filter(m => Object.hasOwn(fileKinds,m.kind))
  return files.length ? files.map(m => html`<label class="check" title="${m.path}">
    <input type="checkbox" name="attachments" value="${m.id}" data-owner="${m.teacher_id}"
      ${attached.includes(m.id) ? 'checked' : ''}>
    <span>${fileKinds[m.kind]} ${filename(m.path)} ${m.teacher_id ? ' · 仅限'+name(m) : ''}
      ${m.created ? html`<small>${new Date(m.created).toLocaleString('zh-CN')}</small>` : ''}</span></label>`)
    : html`<p>还没有附件。可以添加本地文件，也可直接生成无附件草稿。</p>`
}
function attachments(attached = [], owner = '') {
  return html`<article class="stack" data-owner="${owner}">
    <div class="split"><h3>随信附件</h3>${button('不附文件','clearAttachments','','plain')}</div>
    <div class="stack file-choices">${choices(attached)}</div>
    <details><summary>添加本地附件</summary>${uploadFields()}
      <div>${button('保存并勾选','attachUpload')}</div>
    </details></article>`
}
function restrictFiles() {
  const box = dialog.querySelector('.file-choices')
  if (box.closest('[data-template-editor]')) return
  const owner = box.parentElement.dataset.owner
  for (const input of box.querySelectorAll('input')) {
    input.disabled = !!input.dataset.owner && input.dataset.owner !== owner
    if (input.disabled) input.checked = false
  }
}
function selectedFiles(form) {
  if (form.elements.file.files.length) throw new Error('请先点「保存并勾选」或取消选择本地文件')
  return checked(form,'attachments')
}
actions.clearAttachments = () => {
  for (const box of dialog.querySelectorAll('[name=attachments]')) box.checked = false
  dialog.querySelector('[name=file]').value = ''
}
actions.attachUpload = async (_,control) => {
  const form = control.form
  form.inert = true
  try {
    const id = await upload(form)
    if (!form.isConnected) return
    show(form.querySelector('.file-choices'),html`${choices([...checked(form,'attachments'),id])}`)
    restrictFiles()
    form.querySelector('[role=alert]').textContent = ''
  } finally { form.inert = false }
}
dialog.addEventListener('change',e => {
  if (e.target.name === 'kind' && e.target.form.elements.file)
    e.target.form.elements.file.accept = formats[e.target.value]
})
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
    <p>附件 · ${d.attachments.length ? d.attachments.map(id => fileLink(id,attachmentPath(id))) : '无'}</p>`
}
function fileLink(id, path) {
  if (!supportsTemplates()) return html`<span>${filename(path)}</span> `
  return html`<a href="/api/materials/${encodeURIComponent(id)}" download="${filename(path)}" title="${path}">${filename(path)}</a> `
}
function card(d, latest) {
  return html`<article>
    <div class="split"><div class="row">
      ${editable(d) ? html`<input type="checkbox" name="drafts" aria-label="选中${name(d)}的草稿" value="${d.id}"
        ${(selected ? selected.has(d.id) : d.batch_id === latest) ? 'checked' : ''}>` : ''}
      <h3>${name(d)}</h3>${status(d)}
    </div>${editable(d) ? html`<button type="button" data-key="${d.id}" data-action="editDraft" aria-label="编辑${name(d)}的草稿">编辑草稿</button>` : ''}</div>
    <p>${d.to || '邮箱待补充'} · ${d.subject} · ${d.attachments.map(id => filename(path(id))).join('、') || '无附件'}</p>
    ${troubles(d)}
    ${d.export_path ? html`<p>已导出 · ${filename(d.export_path)} ${button('复制路径','copy',d.export_path,'plain')}</p>` : ''}
    <details><summary>查看正文与附件</summary>${body(d,state.teachers.find(t => t.id === d.teacher_id),path)}</details>
  </article>`
}
const templateRef = t => ({template_id:t.id,revision:t.revision})
const templateOwner = t => t.teacher_id || state.materials.find(m => m.teacher_id && t.attachments.includes(m.id))?.teacher_id
function templateCard(t) {
  const final = t.status === 'finalized'
  const owner = templateOwner(t)
  return html`<article>
    <div class="split"><h3>${t.subject}</h3>${badge((final ? "已定稿" : "待定稿")+" · 第 "+t.revision+" 版",final ? "" : "warn")}</div>
    <div class="letter prose">${t.body}</div>
    <p>附件 · ${t.attachments.map(id => filename(path(id))).join("、") || "无"}</p>
    ${owner ? html`<p>仅限 ${name({teacher_id:owner})}</p>` : ""}
    <div class="split"><div class="row">${button("继续修改","editTemplate",t.id)}
      ${final ? button("选择收件人","prepare",t.id,"primary") : button("确认定稿","finalizeTemplate",t.id,"primary")}
    </div>${button("删除","deleteTemplate",t.id,"plain danger","trash")}</div></article>`
}
actions.editTemplate = id => {
  const current = state.mail_templates.find(t => t.id === id)
  const initial = current || {
    subject:'咨询本科生参与科研的机会',
    body:'您好！\n\n想请教您，组里近期是否有适合本科生参与的科研工作？如果方便，也想了解入门需要做哪些准备。感谢您的时间！\n\n'+(state.profile.name || '')
  }
  const definitions = [['subject','主题','text','',true],['body','通用正文','area','',true]]
  modal(current ? '修改邮件模板' : '新建邮件模板',html`<div data-template-editor>
    <p>先写一封通用邮件。收件人称谓会自动添加，正文里请省去称谓。保存后可以继续修改。</p>
    <div class="fields">${fields(initial,definitions)}</div>
    ${attachments(current?.attachments)}
    <p>同批共用一组附件。选择导师专属文件后，只能给该导师生成草稿。</p></div>`,
    form => write('mail.template',{...(current ? templateRef(current) : {}),...values(form,definitions),
      attachments:selectedFiles(form)},'模板已保存，尚未生成群发数据'),'保存模板')
}
actions.finalizeTemplate = async id => {
  const t = state.mail_templates.find(item => item.id === id)
  await write('mail.finalize',{...templateRef(t),confirm:true},'模板已定稿，可以选择收件人')
}
actions.deleteTemplate = id => {
  const t = state.mail_templates.find(item => item.id === id)
  if (!t) return
  modal('删除邮件模板',html`<p>确定删除模板「${t.subject}」吗？</p>
    <p>将一并清理该模板在 email_drafts 中对应的本地批次目录，已登记的通用附件仍会保留。</p>`,
    () => write('mail.delete_template',templateRef(t),'邮件模板已删除'),'确认删除')
}
export function mail() {
  const current = supportsTemplates()
  const materials = [...state.materials].reverse()
  const drafts = [...state.drafts].reverse()
  const latest = drafts.find(editable)?.batch_id
  const subtitle = current ? '先定稿模板，再选收件人生成草稿。生成草稿不会发信。'
    : '当前服务版本较旧，可查看材料和草稿。请重启面板后下载文件或编辑邮件。'
  return html`${heading('材料与邮件',subtitle,
      current ? button('新建邮件模板','editTemplate','','primary','plus') : '')}
    ${current ? html`<section><h2>邮件模板</h2>
      ${state.mail_templates.length ? [...state.mail_templates].reverse().map(templateCard) : html`<p>请助手起草一封模板并在对话里讨论，或在这里新建模板。无需提前选择导师。</p>`}</section>` : ''}
    <section><div class="split"><div class="row"><h2>申请材料</h2>${badge(materials.length+' 份','neutral')}</div>
      ${current ? button('上传附件','upload','','','plus') : ''}</div>
      ${materials.length ? materials.map(m => html`<article>
        <div class="split"><div class="row">
          <b>${[label(kinds,m.kind),languages[m.language],m.teacher_id && name(m),m.subject].filter(Boolean).join(' · ')}</b>
          ${fileLink(m.id,m.path)}
          ${m.created ? html`<small>${new Date(m.created).toLocaleString('zh-CN')}</small>` : ''}
        </div>${button('复制路径','copy',m.path,'plain')}</div>
      </article>`) : html`<p>还没有申请材料。</p>`}</section>
    <section><div class="split"><h2>联系邮件</h2>
      ${drafts.some(editable) ? html`<div class="row">
        ${button('全选待审','pickDrafts','all','plain')}${button('清空选择','pickDrafts','','plain')}
        ${button('统一设置附件','setAttachments')}
        ${button('统一审核','review','','primary','mail')}</div>` : ''}</div>
      ${!selected && latest && drafts.some(d => editable(d) && d.batch_id !== latest) ?
        html`<p>重新打开时默认勾选最近一批待审草稿。可手动调整联系范围。</p>` : ''}
      ${drafts.length ? drafts.map(d => card(d,latest)) : !current ? html`<p>还没有草稿。</p>` :
        empty('还没有草稿','模板定稿后选择收件人，每位导师会有一封独立的待审草稿。',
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
actions.prepare = id => {
  const template = state.mail_templates.find(t => t.id === id)
  const owner = templateOwner(template)
  const teachers = state.teachers.filter(t => !t.archived && (!owner || t.id === owner))
  if (!teachers.length) return modal('选择收件人',empty('还没有可选导师','模板已保留。请先在导师名单里添加或恢复收件人。',
    html`<a class="button" href="#faculty">去添加导师</a>`))
  modal('选择收件人',html`<h3>${template.subject}</h3>
    <p>已定稿 · 第 ${template.revision} 版 · 附件 ${template.attachments.map(id => filename(path(id))).join("、") || "无"}</p>
    <p>默认选择全部命中者。搜索会保留已勾选的人，可清空后只选搜索结果。</p>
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
    <p>仅生成逐人待审草稿，检查重复地址和缺失邮箱。此步骤不会发信。</p>`,
    async form => {
      const teacher_ids = checked(form,'teachers')
      if (!teacher_ids.length) throw new Error('请勾选至少一位导师')
      const result = await api('mail.prepare',{...templateRef(template),teacher_ids})
      selected = new Set(result.drafts.map(d => d.id))
      await actions.refresh()
      notice('已生成 '+selected.size+' 封草稿，尚未发送')
    },'生成群发数据')
  scopeCount()
  dialog.querySelector('form').oninput = e => {
    if (e.target.type === 'search') {
      for (const row of dialog.querySelectorAll('.recipients label'))
        row.hidden = !row.textContent.toLowerCase().includes(e.target.value.trim().toLowerCase())
    }
    if (e.target.name === 'teachers') scopeCount()
  }
}
actions.setAttachments = () => {
  const draft_ids = checked(main,'drafts')
  if (!draft_ids.length) throw new Error('请先勾选要设置附件的草稿')
  const drafts = draft_ids.map(draft)
  const current = drafts[0].attachments
  const same = drafts.every(d => d.attachments.length === current.length && d.attachments.every(id => current.includes(id)))
  modal('统一设置附件',html`<p>替换选中 ${draft_ids.length} 封草稿的全部附件。其他草稿保持不变。</p>
    ${same ? '' : html`<p class="issue">当前附件不同，请重新选择。留空将清除所有选中草稿的附件。</p>`}
    ${attachments(same ? current : [],drafts.length === 1 ? drafts[0].teacher_id : '')}
    <p>请核对正文中提到的附件，修改后需要重新审核。</p>`,
    form => write('mail.attachments',{draft_ids,attachments:selectedFiles(form)},'已统一更新附件，请重新审核'),
    '应用到所选草稿')
  restrictFiles()
}
actions.editDraft = id => {
  const d = draft(id)
  edit('编辑草稿 · '+name(d),'mail.update',d,[
    ['to','收件邮箱'],['salutation','称谓'],['subject','主题'],['body','正文','area']
  ],{
    before:html`${troubles(d)}<p>正文首行应包含完整称谓。修改后需要重新审核。</p>`,
    after:attachments(d.attachments,d.teacher_id),prepare:(data,form) => {
      const files = selectedFiles(form)
      if (files.length !== d.attachments.length || files.some(id => !d.attachments.includes(id))) data.attachments = files
      return data
    }
  })
  restrictFiles()
}
actions.review = async () => {
  const draft_ids = checked(main,'drafts')
  if (!draft_ids.length) throw new Error('请先勾选要审核的草稿')
  const result = await api('mail.review',{draft_ids})
  const {drafts,eligible,configured,review_id,teachers,materials} = result
  const next = configured ? '确认发送 '+eligible.length+' 封' : '导出可编辑草稿'
  modal('统一审核',html`<p>本次选择 ${drafts.length} 封，可${configured?'发送':'导出'} ${eligible.length} 封。存在问题的邮件会跳过。</p>
    ${eligible.length ? html`<p>本批次随信附件 · ${drafts.find(d => d.id === eligible[0]).attachments
      .map(id => filename(materials[id].path)).join('、') || '无'}</p>` : ''}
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
