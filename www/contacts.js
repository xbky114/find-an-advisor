import {actions, api, badge, button, edit, empty, facts, fields, heading, html, label, modal, onReset, split, state, today, write} from './ui.js'
import {preference} from './profile.js'

const stages = {contacted:'已联系',following:'跟进中',scheduled:'已约面试',interviewed:'已面试',closed:'已结束'}
const kinds = {fact:'事实',intention:'意向',promise:'承诺',inference:'推断'}
const sentiments = {unclear:'尚不明确',positive:'正向回复',negative:'婉拒'}
const identity = c => [c.school,c.department,c.email].filter(Boolean).join(' · ')
const contactFields = [
  ['name','导师姓名','text','',true],['email','邮箱'],['school','学校'],['department','院系'],
  ['status','联系进度',stages],['interview_at','面试时间','datetime-local'],
  ['next_step','下一步','area'],['remarks','备注','area','地点、会议链接或其他安排']
]
function note(n, editable) {
  return html`<div class="note">
    <div class="row">${editable ? html`<b>${n.dimension}</b>` : ''}${badge(label(kinds,n.kind),'neutral')}
      ${editable && n.conflict ? badge('已知冲突','warn') : ''}</div>
    <div class="prose">${n.text}</div>
    <small>${n.source} · ${n.date}</small>
    ${n.remarks ? html`<p>${n.remarks}</p>` : ''}
    ${editable ? button('编辑记录','note',n.id,'plain','edit') : ''}
  </div>`
}
export function contacts() {
  return html`${heading('面试跟进','从收到回信到面试复盘，留好每一次交流的时间和出处。',
    button('添加联系人','contact','','primary','plus'))}
    ${state.contacts.length ? [...state.contacts].reverse().map(c => {
      const notes = state.notes.filter(n => n.contact_id === c.id)
      return html`<section>
        <div class="split"><div><h2>${c.name} ${badge(label(stages,c.status) || '已联系')}</h2><p>${identity(c)}</p></div>
          ${button('编辑安排','contact',c.id,'plain','edit')}</div>
        ${facts({...c,interview_at:c.interview_at?.replace('T',' ')},{interview_at:'面试时间',next_step:'下一步',remarks:'备注'})}
        <article class="row">${button('录入回信','reply',c.id,'','mail')}${button('待了解事项','items',c.id)}
          ${button('记录交流','newNote',c.id,'primary','plus')}</article>
        ${c.replies?.map(r => html`<details>
          <summary>${label(sentiments,r.sentiment)} · ${r.source} · ${r.date} · 查看回信</summary>
          <div class="prose">${r.text}</div></details>`)}
        ${notes.map(n => note(n,true))}
      </section>`
    }) : html`<section>${empty('记录第一位已联系的导师','可以直接添加此前联系过的导师，或从导师名单中选择。录入正向回复后，进度会自动变为「跟进中」。')}</section>`}`
}
function localTime(text) {
  if (!text) return ''
  const dt = new Date(text)
  if (!Number.isFinite(dt.getTime())) return ''
  return new Date(dt.getTime()-dt.getTimezoneOffset()*60000).toISOString().slice(0,16)
}
function schedule(c) {
  const initial = localTime(c.interview_at)
  edit(c.id ? '编辑安排' : '添加联系人','contact.update',{...c,interview_at:initial},contactFields,{
    before:c.interview_at ? html`<p>原安排 · ${c.interview_at}，时间选择器使用本地时区。</p>` : '',
    prepare:data => ({...data,teacher_id:c.teacher_id,
      interview_at:data.interview_at === initial ? c.interview_at : data.interview_at})
  })
}
actions.contact = id => schedule(state.contacts.find(c => c.id === id) || {})
actions.fromTeacher = id => {
  const c = state.contacts.find(c => c.teacher_id === id)
  if (c) return schedule(c)
  const {name,email,school,department} = state.teachers.find(t => t.id === id)
  schedule({name,email,school,department,teacher_id:id})
}
actions.reply = id => edit('录入回信','contact.reply',{date:today(),source:'邮件'},[
  ['sentiment','回复含义',sentiments],['source','来源'],['date','回信日期','date'],
  ['text','回信原文','area','',true]
],{before:html`<p>正向回复会自动开始跟进。含义不明确时可先保留原文。</p>`,prepare:data => ({...data,contact_id:id})})
function noteForm(item) {
  edit(item.id ? '编辑记录' : '记录交流','note.update',item,[
    ['dimension','关注事项','text','与偏好或对比维度同名即可关联',true],
    ['kind','信息类型',kinds],['source','来源','text','如导师或在读组员',true],
    ['date','交流日期','date','',true],['text','交流内容','area','每条记录保留一个来源',true],
    ['remarks','备注','area'],['conflict','标记为已知冲突','check']
  ],{before:html`<p>已用维度 · ${dimensions().join('、') || '可以自定义'}</p>`,
    prepare:data => ({...data,contact_id:item.contact_id})})
}
actions.note = id => noteForm(state.notes.find(n => n.id === id))
actions.newNote = id => noteForm({contact_id:id,date:today()})
actions.items = async id => {
  const {contact,items} = await api('interview.prepare',{contact_id:id})
  modal(contact.name+' · 待了解事项',items.length ? items.map(x => html`<article>
    <h3>${x.dimension} ${badge(x.reason,'warn')}</h3>${x.preferences.map(preference)}${x.notes.map(n => note(n,false))}
  </article>`) : empty('暂无待了解事项','这里会结合已确认的偏好与交流记录，列出尚未了解或需要核实的内容。'))
}
const dimensions = () => [...new Set([...state.preferences.filter(p => p.confirmed),...state.notes].map(x => x.dimension))]
let selected = []
onReset(() => { selected = [] })
actions.setup = () => {
  const current = state.profile.compare_dimensions?.length ? state.profile.compare_dimensions : dimensions()
  modal('设置对比',html`<p>选择要放在一起看的课题组。留空默认显示全部。</p>
    <article class="stack">${state.contacts.map(c => html`<label class="check"><input type="checkbox" name="group" value="${c.id}"
      ${!selected.length || selected.includes(c.id) ? 'checked' : ''}>${c.name} · ${identity(c)}</label>`)}</article>
    <article>${fields({dims:current},[['dims','比较维度','lines','每行一项，留空自动沿用偏好与交流记录']])}
    <p>维度会保存到档案。可以使用 · ${dimensions().join('、') || '自定义事项'}</p></article>`,form => {
      selected = new FormData(form).getAll('group')
      return write('profile.update',{compare_dimensions:split(form.elements.dims.value)})
    })
}
export async function compare() {
  const {contacts,rows} = await api('compare',selected.length ? {contact_ids:selected} : {})
  return html`${heading('课题组对比','并列查看已确认的偏好和各方说法。未知项可以留到下次交流时核实。',
    button('设置对比','setup','','primary','compare'))}
    ${!contacts.length ? html`<section>${empty('先记录想比较的课题组','添加已联系的导师后，就可以按自己的维度进行比较。',
      html`<a class="button" href="#contacts">去面试跟进</a>`)}</section>` :
    !rows.length ? html`<section>${empty('从一件在意的事开始','点击「设置对比」添加维度，或在个人档案里确认偏好。')}</section>` :
    html`<section class="table-wrap"><table class="compare">
      <thead><tr><th>维度与我的偏好</th>${contacts.map(c => html`<th>${c.name}<p>${identity(c)}</p></th>`)}</tr></thead>
      <tbody>${rows.map(row => html`<tr><th scope="row">${row.dimension}${row.preferences.map(preference)}</th>
        ${row.cells.map(cell => html`<td>${cell.unknown ? badge('未知','neutral') : ''}
          ${cell.conflict ? badge('已知冲突','warn') : cell.needs_review ? badge('说法不一，待核实','warn') : ''}
          ${cell.notes.map(n => note(n,false))}</td>`)}</tr>`)}</tbody></table></section>`}`
}
