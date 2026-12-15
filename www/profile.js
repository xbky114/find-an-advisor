import {actions, html, button, heading, state, facts, edit, empty, badge, date, label} from './ui.js'

const basics = [
  ['name','姓名'], ['school','学校'], ['major','专业'], ['grade','年级'],
  ['email','邮箱'], ['phone','电话'], ['gpa','成绩'], ['rank','排名'],
  ['language','语言'], ['source','材料来源与日期'],
  ['courses','课程','lines','每行一项'], ['skills','技能','lines','每行一项'],
  ['honors','荣誉','lines','每行一项'], ['goals','当前目标','area'],
  ['schedule','时间安排','area'], ['target_schools','目标学校','lines','每行一项'],
]

const project = [
  ['name','经历名称','text','',true], ['type','类型','text','科研、竞赛、实习或论文等'],
  ['period','时间'], ['source','材料来源'], ['contribution','本人贡献','area'],
  ['methods','方法','area'], ['difficulty','困难','area'], ['solution','解决过程','area'],
  ['result','成果','area'], ['reflection','感受','area'],
]
const strengths = {undecided:'尚未明确', must:'硬性约束', avoid:'不可接受', prefer:'可以权衡'}
const origins = {direct:'直接陈述', scenario:'情境选择', experience:'真实经历', simulation:'模拟反馈', inference:'推断'}
const pref = [
  ['dimension','关注事项','text','如出勤、指导频率',true], ['stage','适用阶段'],
  ['strength','重要程度',strengths], ['origin','依据类型',origins], ['condition','具体条件','area'],
  ['exceptions','例外','area'], ['source','理由或原话','area'], ['confirmed','我确认这是我的想法','check'],
]
export function preference(p) {
  return html`<div class="stack">
    <div class="row">${badge(label(strengths,p.strength))} ${p.confirmed ? '' : badge('待确认','warn')}<b>${p.condition}</b></div>
    ${facts(p,{exceptions:'例外',stage:'阶段',source:'依据'})}
    <small>${label(origins,p.origin)} · ${date(p.updated_at)}</small>
  </div>`
}
export function profile() {
  const p = state.profile
  return html`${heading('个人档案','只填写你确定的内容，其他信息可以留空。', button('编辑资料','profile','','primary','edit'))}
    <section><h2>基本资料</h2>${basics.some(([k]) => p[k]) ? facts(p, Object.fromEntries(basics)) :
      empty('先写一点自己的情况','点击「编辑资料」填写专业、年级或当前目标。已有简历也可以在对话里交给助手整理。')}</section>
    <section><div class="split"><h2>项目与经历</h2>${button('添加经历','project','','','plus')}</div>
      ${p.projects?.length ? p.projects.map((item,i) => html`<article>
        <div class="split"><h3>${item.name || item.title || '经历'}</h3>${button('编辑经历','project',i,'plain','edit')}</div>
        ${facts(item, Object.fromEntries(project.slice(1)))}</article>`) :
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
        ${item.history?.length ? html`<details><summary>历史记录 · ${item.history.length}</summary>${item.history.map(preference)}</details>` : ''}
      </article>`)}
    </section>`
}
actions.profile = () => edit('编辑资料','profile.update',state.profile,basics,{
  prepare: (data,form) => {
    // Preserve existing facts stored in a richer format by the assistant.
    for (const [key] of basics) {
      const control = form.elements.namedItem(key)
      if (control.value === control.defaultValue) delete data[key]
    }
    return data
  }
})
actions.project = key => {
  const projects = [...(state.profile.projects || [])]
  const index = key === '' ? projects.length : Number(key)
  edit(key === '' ? '添加经历' : '编辑经历','profile.update',projects[index] || {},project,{
    prepare:data => {
      projects[index] = {...projects[index],...data}
      return {projects}
    }
  })
}
actions.preference = key => edit(key ? '编辑偏好' : '添加偏好','preference.update',
  state.preferences.find(p => p.id === key) || {},pref)


