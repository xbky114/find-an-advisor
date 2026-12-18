// Only template literals are markup. Every interpolation from a record is text.
class Markup {
  constructor(value) { this.value = value }
}
function escape(value) {
  if (value instanceof Markup) return value.value
  if (Array.isArray(value)) return value.map(escape).join('')
  return String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}
export function html(parts, ...args) {
  return new Markup(parts.reduce((s, p, i) => s + p + escape(args[i]), ''))
}
export function show(node, markup) { node.innerHTML = markup.value }

export let state = {}
export function replaceState(snapshot) { state = snapshot }
const resetters = []
export function onReset(fn) { resetters.push(fn) }
export function resetTransient() { resetters.forEach(fn => fn()) }
export const actions = {}
export const main = document.querySelector('main')
export const dialog = document.querySelector('dialog')
export const today = () => new Date().toLocaleDateString('sv-SE')
export const date = value => value ? new Date(value).toLocaleDateString('zh-CN') : ''
// Objects require a deliberate display format. Never concatenate all stored fields.
export const repr = value => Array.isArray(value) ? value.map(repr).filter(Boolean).join('、')
  : typeof value === 'object' ? '' : String(value ?? '')
export const split = text => text.split(/[，,、\n]/).map(s => s.trim()).filter(Boolean)
export const label = (dict, key) => Object.hasOwn(dict, key) ? dict[key] : key
const paths = {
  home: 'M5 3.5h3.5A1.5 1.5 0 0 1 10 5v3.5A1.5 1.5 0 0 1 8.5 10H5a1.5 1.5 0 0 1-1.5-1.5V5A1.5 1.5 0 0 1 5 3.5ZM15.5 3.5H19A1.5 1.5 0 0 1 20.5 5v3.5A1.5 1.5 0 0 1 19 10h-3.5A1.5 1.5 0 0 1 14 8.5V5a1.5 1.5 0 0 1 1.5-1.5ZM5 14h3.5a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19v-3.5A1.5 1.5 0 0 1 5 14ZM15.5 14H19a1.5 1.5 0 0 1 1.5 1.5V19a1.5 1.5 0 0 1-1.5 1.5h-3.5A1.5 1.5 0 0 1 14 19v-3.5a1.5 1.5 0 0 1 1.5-1.5Z',
  profile: 'M15.75 8a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 0 1 7.5 0ZM4.5 20.25v-.5a5.25 5.25 0 0 1 5.25-5.25h4.5a5.25 5.25 0 0 1 5.25 5.25v.5',
  explore: 'M20.75 12a8.75 8.75 0 1 1-17.5 0 8.75 8.75 0 0 1 17.5 0ZM15.8 8.2l-2.1 5.5-5.5 2.1 2.1-5.5Z',
  faculty: 'M21.5 9.5 12 4.75 2.5 9.5 12 14.25l9.5-4.75Zm0 0v5.25M6.25 11.38v4.87c0 1.66 2.57 3 5.75 3s5.75-1.34 5.75-3v-4.87',
  mail: 'M5 5h14a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2Zm15.5 1.5-7.4 5.2a1.9 1.9 0 0 1-2.2 0L3.5 6.5',
  contacts: 'M5.5 4.75h13a2 2 0 0 1 2 2v11.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V6.75a2 2 0 0 1 2-2ZM3.5 9.75h17M8 3v3.25M16 3v3.25M8 13.75h2.5m3 0H16M8 16.75h4.5',
  compare: 'M5.5 4.25h13a2 2 0 0 1 2 2v11.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V6.25a2 2 0 0 1 2-2ZM12 4.25v15.5M3.5 9.25h17',
  refresh: 'M20 11A8.1 8.1 0 0 0 4.5 9M4.5 4.5V9H9M4 13a8.1 8.1 0 0 0 15.5 2m0 4.5V15H15',
  plus: 'M12 5.25v13.5M5.25 12h13.5',
  close: 'M18 6 6 18M6 6l12 12',
  right: 'm9.5 6.5 5.5 5.5-5.5 5.5',
  edit: 'M12 19.5h8.5M16.25 4.25a2.12 2.12 0 0 1 3 3L7.5 19l-4 1 1-4ZM14.5 6l3 3',
  arrow: 'M4.75 12h14.5m-6-6 6 6-6 6',
  star: 'M12 3.55l2.41 5.48 5.96.6-4.47 3.99 1.27 5.85L12 16.45l-5.17 3.02 1.27-5.85-4.47-3.99 5.96-.6Z',
  external: 'M14.5 3.75h5.75V9.5m0-5.75-8.5 8.5M10.5 5.25H6.25a2 2 0 0 0-2 2v10.5a2 2 0 0 0 2 2h10.5a2 2 0 0 0 2-2V13.5',
  search: 'M17.25 10.75a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0ZM15.35 15.35 20 20',
  trash: 'M4 6.5h16M9.5 6.5V4.75A1.25 1.25 0 0 1 10.75 3.5h2.5a1.25 1.25 0 0 1 1.25 1.25V6.5m3.5 0-.8 12.1a2 2 0 0 1-2 1.9H8.8a2 2 0 0 1-2-1.9L6 6.5M10 10.75v5.5M14 10.75v5.5',
  folder: 'M3.5 5.5h6l2 2H20.5v11h-17Z',
  swap: 'M7 8h13m0 0-3-3m3 3-3 3M17 16H4m0 0 3-3m-3 3 3 3',
}
export function icon(key) {
  return html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]}"/></svg>`
}
export function link(url, text = url) {
  if (!url || !/^https?:\/\//i.test(url)) return html`${url || '—'}`
  return html`<a href="${url}" title="${url}" target="_blank" rel="noopener noreferrer">${text} ${icon('external')}</a>`
}
export function button(title, action, key = '', style = '', glyph = '') {
  return html`<button type="button" data-action="${action}" data-key="${key}" class="${style}">${glyph ? icon(glyph) : ''}${title}</button>`
}
export function heading(title, subtitle, controls) {
  return html`<header class="split"><div><h1>${title}</h1><p>${subtitle}</p></div><div class="row">${controls}</div></header>`
}
export function badge(title, style = '') { return html`<span class="badge ${style}">${title}</span>` }
export function empty(title, description, controls) {
  return html`<div class="empty"><h3>${title}</h3><p>${description}</p>${controls}</div>`
}
export function facts(obj, labels) {
  return html`<dl>${Object.entries(labels).map(([key, title]) =>
    repr(obj[key]) ? html`<div><dt>${title}</dt><dd>${repr(obj[key])}</dd></div>` : '')}</dl>`
}
export function options(items, selected) {
  return Object.entries(items).map(([key, text]) =>
    html`<option value="${key}" ${key === selected ? 'selected' : ''}>${text}</option>`)
}
export function fields(obj, definitions) {
  return definitions.map(([key, title, type, placeholder = '', required = false]) => {
    const value = obj[key] ?? ''
    const text = Array.isArray(value) ? value.map(repr).join('\n') : repr(value)
    const req = required ? 'required' : ''
    if (type === 'check') return html`<label class="check wide"><input type="checkbox" aria-label="${title}" name="${key}" ${value ? 'checked' : ''}>${title}</label>`
    const large = type === 'area' || type === 'lines'
    const input = large ?
      html`<textarea rows="${type === 'lines' ? 2 : 3}" aria-label="${title}" name="${key}" placeholder="${placeholder}" ${req}>${text}</textarea>` :
      typeof type === 'object' ?
        html`<select aria-label="${title}" name="${key}" ${req}>${options(type, value)}</select>` :
        html`<input type="${type || 'text'}" aria-label="${title}" name="${key}" value="${text}" placeholder="${placeholder}" ${req}>`
    return html`<label class="${large ? 'wide' : ''}">${title}${input}</label>`
  })
}
export function values(form, definitions) {
  const data = {}
  for (const [key, , type] of definitions) {
    const input = form.elements.namedItem(key)
    const text = input.value.trim()
    data[key] = type === 'lines' ? text.split('\n').map(s => s.trim()).filter(Boolean)
      : type === 'check' ? input.checked : text
  }
  return data
}
export class ConnectionError extends Error {}
export async function api(action, data = {}) {
  const response = await fetch(action ? '/api' : '/api/state', action ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({action, data})
  } : {}).catch(() => { throw new ConnectionError('无法连接本地服务，请检查服务是否正在运行。') })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '本地服务暂时不可用')
  return result
}
let timer
export function notice(message, error = false) {
  const box = document.querySelector('#notice')
  box.textContent = message
  box.className = error ? 'error' : ''
  clearTimeout(timer)
  timer = setTimeout(() => { box.textContent = '' }, error ? 8500 : 2700)
}
function report(e) {
  const message = e.message === 'Failed to fetch' ? '无法连接本地服务，请检查服务是否正在运行。' : e.message
  if (dialog.open) dialog.querySelector('[role=alert]').textContent = message
  else notice(message, true)
}
actions.close = () => dialog.close()
export function modal(title, contents, save, submit = '保存') {
  show(dialog, html`<form>
    <div class="split modal-head"><h2 id="modal-title">${title}</h2><button type="button" class="plain" data-action="close" aria-label="关闭">${icon('close')}</button></div>
    <div class="modal-body">${contents}</div>
    <footer><div role="alert"></div><div class="row">${button(save ? '取消' : '关闭', 'close')}
    ${save ? html`<button type="submit" class="primary">${submit}</button>` : ''}</div></footer>
  </form>`)
  const form = dialog.querySelector('form')
  form.onsubmit = async e => {
    e.preventDefault()
    if (!save || form.inert) return
    try {
      form.inert = true
      await save(form)
      if (form.isConnected) dialog.close()
    } catch (err) { report(err) }
    finally { form.inert = false }
  }
  if (!dialog.open) dialog.showModal()
}
export async function write(action, data, message = '已保存到本机') {
  const result = await api(action, data)
  await actions.refresh()
  notice(message)
  return result
}
export function edit(title, action, obj, definitions, {before, after, prepare, submit} = {}) {
  modal(title, html`${before}<div class="fields">${fields(obj, definitions)}</div>${after}`, form => {
    const data = values(form, definitions)
    if (obj.id) data.id = obj.id
    return write(action, prepare ? prepare(data, form) : data)
  }, submit)
}
document.addEventListener('click', async e => {
  const control = e.target.closest('[data-action]')
  if (!control) return
  try {
    control.disabled = true
    await actions[control.dataset.action](control.dataset.key, control)
  } catch (err) { report(err) }
  finally { control.disabled = false }
})
