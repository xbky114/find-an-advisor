import {actions, badge, button, date, edit, empty, facts, heading, html, label, state} from './ui.js'

const status = {planned:'计划中', active:'进行中', paused:'已暂停', completed:'已完成'}
const route = [['direction','研究方向','text','',true],['route','研究路线']]
const interests = [...route, ['familiarity','了解程度'],['attitude','当前态度'],['reason','感兴趣的原因','area']]
const experiences = [
  ...route, ['status','进度',status], ['duration','预计耗时'],
  ['reflection','自己的感受','area','先写下最想说的，不必马上决定要不要继续。'],
]
export function explore() {
  return html`${heading('研究探索','记录你对方向的兴趣和真实体验。单次复盘不会自动改变个人偏好。',
    [button('新建体验','experience','','','plus'),button('添加兴趣','interest','','primary','plus')])}
    <section><h2>感兴趣的方向</h2>
      ${state.interests.length ? state.interests.map(i => html`<article>
        <div class="split"><h3>${i.direction} ${i.route ? badge(i.route) : ''}</h3><div class="row">
          ${button('编辑兴趣','interest',i.id,'plain','edit')}${button('记录体验','fromInterest',i.id)}</div></div>
        ${facts(i,Object.fromEntries(interests.slice(2)))}
      </article>`) : empty('想深入了解什么？','可以只记下一个方向，稍后再补上路线和原因。')}</section>
    <section><h2>体验笔记</h2>
      ${state.experiences.length ? state.experiences.map(x => html`<article>
        <div class="split"><h3>${[x.direction,x.route].filter(Boolean).join(' · ')} ${badge(label(status,x.status) || '已记录')}</h3>
          ${button('编辑体验','experience',x.id,'plain','edit')}</div>
        <small>${date(x.updated_at)} ${x.duration}</small>
        ${x.reflection ? html`<p class="prose">${x.reflection}</p>` : ''}
      </article>`) : html`<p>在对话里开始体验，也可以在这里记下自己的进度和感受。</p>`}</section>`
}
actions.interest = id => edit(id ? '编辑兴趣' : '添加兴趣','interest.update',state.interests.find(x => x.id === id) || {},interests)
actions.fromInterest = id => {
  const {direction,route} = state.interests.find(i => i.id === id)
  actions.experience('',{direction,route,interest_id:id})
}
actions.experience = (id, initial) => {
  const obj = id ? state.experiences.find(x => x.id === id) : initial?.interest_id ? initial : {}
  edit(id ? '编辑体验' : '记录体验','experience.update',obj,experiences,{
    prepare:data => id ? data : {...data, interest_id:obj.interest_id}
  })
}
