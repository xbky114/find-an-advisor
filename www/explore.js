import {actions, badge, button, date, dialog, edit, empty, facts, heading, html, label, link, state} from './ui.js'

const status = {planned:'计划中', active:'进行中', paused:'已暂停', completed:'已完成'}
const route = [['direction','研究方向','text','',true],['route','研究路线']]
const interests = [...route, ['familiarity','了解程度'],['attitude','当前态度'],['reason','感兴趣的原因','area']]
const experiences = [
  ...route, ['status','进度',status], ['duration','预计耗时'],
  ['reflection','自己的感受','area','先写下最想说的，不必马上决定要不要继续。'],
  ['plan','体验方案','area','研究目标、完整过程、本科生能参与的工作及可选任务'],
  ['sources','参考材料','lines','每行一条来源或网址'], ['cycle','一个月或一学期的工作节奏','area'],
  ['delegated','助手代劳','area'], ['omitted','压缩或省略的环节','area'], ['unknown','暂未体验','area'],
]
function step(s = {}) {
  return html`<article class="fields">
    <label>我的操作<textarea name="choice">${s.choice}</textarea></label>
    <label>观察到的反馈<textarea name="feedback">${s.feedback}</textarea></label>
  </article>`
}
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
        ${facts(x,{reflection:'自己的感受',plan:'体验方案',cycle:'长期节奏',delegated:'助手代劳',omitted:'压缩或省略',unknown:'暂未体验'})}
        ${x.steps?.length ? html`<ol>${x.steps.map(s => html`<li>${s.choice} → <b>${s.feedback}</b></li>`)}</ol>` : ''}
        ${x.sources?.map?.(s => html`<p>${link(s)}</p>`)}
      </article>`) : html`<p>在对话中请助手按选定路线设计体验。也可以在这里记录自己的操作、反馈和感受。</p>`}</section>`
}
actions.interest = id => edit(id ? '编辑兴趣' : '添加兴趣','interest.update',state.interests.find(x => x.id === id) || {},interests)
actions.fromInterest = id => {
  const {direction,route} = state.interests.find(i => i.id === id)
  actions.experience('',{direction,route,interest_id:id})
}
actions.experience = (id, initial) => {
  const obj = id ? state.experiences.find(x => x.id === id) : initial?.interest_id ? initial : {}
  const steps = obj.steps || []
  edit(id ? '编辑体验' : '记录体验','experience.update',obj,experiences,{
    after: html`<article class="split"><h3>过程记录</h3>${button('添加步骤','addStep','','','plus')}</article>
      <div id="steps">${steps.map(step)}</div>`,
    prepare:(data,form) => ({
      ...data, interest_id:obj.interest_id,
      steps:[...form.querySelectorAll('[name=choice]')].map((node,i) => ({
        ...steps[i], choice:node.value, feedback:node.closest('article').querySelector('[name=feedback]').value
      })).filter(s => s.choice || s.feedback)
    })
  })
}
actions.addStep = () => {
  const steps = dialog.querySelector('#steps')
  steps.insertAdjacentHTML('beforeend', step().value)
  steps.lastElementChild.querySelector('textarea').focus()
}

