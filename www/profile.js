import {actions, html, button, heading, state, facts, edit, empty, badge, label, write, repr} from './ui.js'

const basics = [
  ['name','姓名'], ['school','学校'], ['major','专业'], ['grade','年级'],
  ['email','邮箱'], ['phone','电话'], ['gpa','成绩'], ['rank','排名'],
  ['language','语言'],
  ['courses','课程','lines','每行一项'], ['skills','技能','lines','每行一项'],
  ['honors','荣誉','lines','每行一项'], ['goals','当前目标','area'],
  ['schedule','时间安排','area'], ['target_schools','目标学校','lines','每行一项'],
]

const project = [
  ['name','经历名称','text','',true], ['type','类型','text','科研、竞赛、实习或论文等'],
  ['period','时间'], ['contribution','本人贡献','area'],
  ['methods','方法','area'], ['difficulty','困难','area'], ['solution','解决过程','area'],
  ['result','成果','area'], ['reflection','感受','area'],
]
const projectLabels = {
  ...Object.fromEntries(project.slice(3)), role:'角色', method:'方法', results:'成果',
  institution:'所在机构', lab:'团队', advisor:'指导者', research:'研究方向',
  outcome:'结果', date:'日期', start:'开始时间', end:'结束时间',
}
// Match the material filter. Older entries can be usable without explicit confirmation.
const pending = item => item.confirmed === false || item.inferred
export function projectReminder(onProfile = false) {
  const count = state.profile.projects?.filter(pending).length
  if (!count) return ''
  return html`<div class="split project-reminder">
    <div><strong>${count} 段经历待确认</strong>
    <p>制作简历、套磁信或科研汇报前，助手会请你核对。你也可以选择本次跳过。</p></div>
    ${onProfile ? button('查看待确认经历','showPendingProject') : html`<a href="#profile" class="button">查看经历</a>`}
  </div>`
}
function projectCard(item, index) {
  const waiting = pending(item)
  const status = waiting ? '待确认' : item.confirmed ? '已确认' : '可用于材料'
  const reason = item.confirmation_reason || (item.inferred ? '这段经历含有推断，请核对内容。' : '请核对内容，有误可先编辑再确认。')
  const details = Object.keys(projectLabels).some(key => repr(item[key]))
  return html`<article>
    <div class="split">
      <div class="row"><h3>${item.name || item.title || '经历'}</h3>${badge(status, waiting ? 'warn' : '')}</div>
      <div class="row">${button('编辑经历','project',index,'plain','edit')}
        ${waiting ? button('确认经历','confirmProject',index,'primary')
          : button(item.confirmed ? '撤销确认' : '设为待确认','unconfirmProject',index,'plain')}</div>
    </div>
    <small>${[item.type,item.period].filter(Boolean).join(' · ')}</small>
    ${waiting ? html`<p>${reason}</p>` : ''}
    ${details ? html`<details ${waiting ? 'open' : ''}><summary>经历详情</summary>
      ${facts(item, projectLabels)}
    </details>` : ''}
  </article>`
}
const strengths = {undecided:'尚未明确', must:'硬性约束', avoid:'不可接受', prefer:'可以权衡'}
const pref = [
  ['dimension','关注事项','text','如出勤、指导频率',true], ['stage','适用阶段'],
  ['strength','重要程度',strengths], ['condition','具体条件','area'],
  ['exceptions','例外','area'], ['confirmed','我确认这是我的想法','check'],
]
export function preference(p) {
  return html`<div class="stack">
    <div class="row">${badge(label(strengths,p.strength))} ${p.confirmed ? '' : badge('待确认','warn')}<b>${p.condition}</b></div>
    ${facts(p,{exceptions:'例外',stage:'阶段'})}
  </div>`
}
export function profile() {
  const p = state.profile
  return html`${heading('个人档案','只填写你确定的内容，其他信息可以留空。', button('编辑资料','profile','','primary','edit'))}
    ${projectReminder(true)}
    <section><h2>基本资料</h2>${basics.some(([k]) => p[k]) ? facts(p, Object.fromEntries(basics)) :
      empty('先写一点自己的情况','点击「编辑资料」填写专业、年级或当前目标。已有简历也可以在对话里交给助手整理。')}</section>
    <section><div class="split"><h2>项目与经历</h2>${button('添加经历','project','','','plus')}</div>
      ${p.projects?.length ? p.projects.map(projectCard) :
        html`<p>写下科研、竞赛、实习或论文中你亲手完成的部分。</p>`}</section>
    <section><div class="split"><h2>个人偏好</h2>${button('添加偏好','preference','','','plus')}</div>
      <p>只有你确认的偏好会用于面试准备和课题组对比。偏好不影响导师初筛。</p>
      <details><summary>可以从哪些方面考虑？</summary>
      <dl>${Object.entries({
        目标与发展:'技能、论文、推荐信、升学、就业、交流与实习', 工作内容:'推导、编程、实验、读写、入组任务与独立选题',
        指导与相处:'谁实际指导、沟通与反馈频率、处理分歧和私人边界', 自主权与管理:'谁定计划、组会和周报、截止日期与考核',
        时间与出勤:'每周投入、周末与假期、考试周、打卡、远程与通勤', 工作体验:'反复试错、失败成本、等待周期与不确定性',
        成果与规范:'署名、贡献认定、专利、数据真实性、伦理与权益', 资源与经济:'设备、数据、算力、劳务、报销、住宿与支出',
        团队与其他事务:'氛围、协作、竞争、行政、教学与横向项目', 调整与退出:'参与时长、换题、退出条件和成果处理'
      }).map(([title,text]) => html`<div><dt>${title}</dt><dd>${text}</dd></div>`)}</dl></details>
      ${state.preferences.map(item => html`<article>
        <div class="split"><h3>${item.dimension}</h3>${button('编辑偏好','preference',item.id,'plain','edit')}</div>
        ${preference(item)}
      </article>`)}
    </section>`
}
// A displayed fact may have a richer representation in the local record.
function changedFields(data,form) {
  for (const key of Object.keys(data)) {
    const control = form.elements.namedItem(key)
    if (!control || control.value === control.defaultValue) delete data[key]
  }
  return data
}
actions.profile = () => edit('编辑资料','profile.update',state.profile,basics,{prepare:changedFields})
actions.showPendingProject = () => {
  const control = document.querySelector('[data-action="confirmProject"]')
  control?.closest('article').scrollIntoView({block:'start'})
  control?.focus({preventScroll:true})
}
function setConfirmation(key, confirmed) {
  return write('project.update', {index:Number(key), confirmed, expected_updated_at:state.profile.updated_at},
    confirmed ? '经历已确认，可用于制作材料' : '已设为待确认，制作材料前会提醒你核对')
}
actions.confirmProject = key => setConfirmation(key, true)
actions.unconfirmProject = key => setConfirmation(key, false)
actions.project = key => {
  const projects = state.profile.projects || []
  const expected_updated_at = state.profile.updated_at ?? null
  const index = key === '' ? projects.length : Number(key)
  const item = projects[index] || {}
  edit(key === '' ? '添加经历' : '编辑经历','project.update',{...item,name:item.name || item.title},project,{
    before: projects[index] && pending(projects[index]) ? html`<p>保存后仍为待确认。核对无误后，请点击「确认经历」。</p>` : '',
    prepare:(data,form) => ({...changedFields(data,form),index,expected_updated_at})
  })
}
actions.preference = key => edit(key ? '编辑偏好' : '添加偏好','preference.update',
  state.preferences.find(p => p.id === key) || {},pref)
